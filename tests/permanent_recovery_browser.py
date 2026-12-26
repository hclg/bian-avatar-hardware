"""End-to-end headless Chromium verification for expired-code offline recovery and permanent code migration.

Synthetic data and loopback HTTPS only. Zero external traffic.
"""
import asyncio
from contextlib import AsyncExitStack, closing
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import time

from aiohttp import web
from playwright.async_api import async_playwright, expect

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "server"))
import bian_owner
import bian_runtime


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def main():
    chrome = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    assert Path(chrome).is_file(), f"Chrome binary not found: {chrome}"
    async with AsyncExitStack() as stack:
        tmp = tempfile.TemporaryDirectory()
        stack.callback(tmp.cleanup)
        root = Path(tmp.name).resolve()

        # Self-signed localhost TLS cert.
        subprocess.run(
            [
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                "-subj", "/CN=localhost",
                "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
                "-keyout", str(root / "test.key"), "-out", str(root / "test.pem"),
            ],
            check=True,
            capture_output=True,
        )
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(root / "test.pem", root / "test.key")

        port = free_port()
        origin = f"https://localhost:{port}"
        base = origin + "/companion/"
        db_path = root / "owner.sqlite"
        cfg = dict(
            role="gateway",
            software_only=True,
            software_owner=True,
            owner_origin=origin,
            owner_database=str(db_path),
            journal=str(root / "usage"),
            gateway_inference="transition_ag",
            move=False,
            share_context=False,
            cloud_calls_per_day=0,
            budget_database=str(root / "ag.db"),
            llm=dict(url="http://127.0.0.1:9881/v1", model="local", display_name="loopback"),
            ag=dict(enabled=False),
        )
        # Seed initial valid timed software code using an ordinary software config (pre-transition).
        init_cfg = {k: v for k, v in cfg.items() if k not in ("gateway_inference", "ag", "cloud_calls_per_day", "budget_database")}
        old_file = root / "old-code.txt"
        bian_owner.provision(init_cfg, output=old_file, software=True, hours=24)
        old_code = old_file.read_text().strip()

        # Drop online_owner to match production schema (owner + empty personal_owner only).
        with closing(sqlite3.connect(db_path)) as db, db:
            db.execute("DROP TABLE IF EXISTS online_owner")
            db.execute("DROP TABLE IF EXISTS remote_pages")

        gw = bian_runtime.check(cfg)
        runner = web.AppRunner(gw.application("voice"), access_log=None)
        await runner.setup()
        stack.push_async_callback(runner.cleanup)
        await web.TCPSite(runner, "127.0.0.1", port, ssl_context=tls).start()

        pw = await stack.enter_async_context(async_playwright())
        browser = await pw.chromium.launch(
            executable_path=chrome,
            headless=True,
            args=[
                "--no-proxy-server",
                "--disable-background-networking",
                "--disable-component-update",
                "--host-resolver-rules=MAP localhost 127.0.0.1, MAP * ~NOTFOUND",
            ],
        )
        stack.push_async_callback(browser.close)
        ctx = await browser.new_context(ignore_https_errors=True, accept_downloads=True, viewport=dict(width=1360, height=900))
        page = await ctx.new_page()
        page.set_default_timeout(8000)

        page_errors = []
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        net_requests = []
        page.on("request", lambda r: net_requests.append((r.method, r.url)))

        # 1. Login with valid old code, create synthetic note + todo, enable encrypted local save.
        note_text = "合成旧便签：周三取快递"
        todo_text = "合成旧待办：整理书桌"
        await page.goto(base)
        await page.fill("#token", old_code)
        await page.press("#token", "Enter")
        await expect(page.locator("#panel")).to_be_visible()

        await page.click('[data-page="memory"]')
        await page.fill("#memo", note_text)
        await page.click("#jot button")
        await expect(page.locator("#notes")).to_contain_text(note_text)

        await page.click('[data-page="tasks"]')
        await page.fill("#todo", todo_text)
        await page.click("#noTimer")
        await expect(page.locator("#queue")).to_contain_text(todo_text)

        await page.click('[data-page="memory"]')
        await page.click("#saveLocal")
        await expect(page.locator("#storageStatus")).to_contain_text("已加密保存在此浏览器")

        old_storage = await page.evaluate("Object.fromEntries(Object.entries(localStorage))")
        assert len(old_storage) == 1, f"expected 1 encrypted slot, got {len(old_storage)}"
        old_slot, old_cipher = next(iter(old_storage.items()))
        assert old_slot.startswith("bian.book.")
        assert note_text not in old_cipher and todo_text not in old_cipher and old_code not in old_cipher

        # Logout back to login screen.
        await page.click('[data-page="settings"]')
        await page.click("#logout")
        await expect(page.locator("#login")).to_be_visible()

        # 2. Expire old code in DB (production scenario: expired, not revoked).
        with closing(sqlite3.connect(db_path)) as db, db:
            db.execute("UPDATE owner SET until=? WHERE id=?", (int(time.time()) - 3600, bian_owner.SOFTWARE))

        # Verify old code now gets 401 and stays on login screen.
        await page.fill("#token", old_code)
        await page.press("#token", "Enter")
        await expect(page.locator("#loginNote")).to_contain_text("已过期")
        await expect(page.locator("#panel")).to_be_hidden()

        # 3. Test offline local recovery entry with strict zero-network and lossless checks.
        net_requests.clear()
        await page.click("#recoverLocal summary")

        # 3a. Missing / invalid old code -> honest refusal, 0 network requests, storage intact.
        await page.fill("#recoverToken", "short-bad-code")
        await page.fill("#recoverPassword", "synthetic-backup-pass-2026")
        await page.fill("#recoverRepeat", "synthetic-backup-pass-2026")
        await page.click("#recoverExport")
        await expect(page.locator("#recoverNote")).to_contain_text("无法恢复")
        assert net_requests == [], f"unexpected network requests: {net_requests}"
        assert await page.evaluate("Object.fromEntries(Object.entries(localStorage))") == old_storage

        # 3b. Wrong 43-char old code (no slot in localStorage) -> honest refusal, 0 network requests.
        await page.fill("#recoverToken", secrets.token_urlsafe(32))
        await page.fill("#recoverPassword", "synthetic-backup-pass-2026")
        await page.fill("#recoverRepeat", "synthetic-backup-pass-2026")
        await page.click("#recoverExport")
        await expect(page.locator("#recoverNote")).to_contain_text("未找到该旧码对应的本机副本")
        assert net_requests == [], f"unexpected network requests: {net_requests}"
        assert await page.evaluate("Object.fromEntries(Object.entries(localStorage))") == old_storage

        # 3c. Cancel -> clears inputs, closes details, 0 network requests, storage intact.
        await page.fill("#recoverToken", old_code)
        await page.fill("#recoverPassword", "synthetic-backup-pass-2026")
        await page.click("#recoverCancel")
        assert await page.input_value("#recoverToken") == ""
        assert await page.input_value("#recoverPassword") == ""
        assert not await page.evaluate("document.getElementById('recoverLocal').open")
        assert net_requests == [], f"unexpected network requests: {net_requests}"
        assert await page.evaluate("Object.fromEntries(Object.entries(localStorage))") == old_storage

        # 3d. Valid old code + valid independent backup password -> local unlock & .bian download.
        backup_pass = "合成独立备份口令测试2026"
        await page.click("#recoverLocal summary")
        await page.fill("#recoverToken", old_code)
        await page.fill("#recoverPassword", backup_pass)
        await page.fill("#recoverRepeat", backup_pass)
        async with page.expect_download() as dl_info:
            await page.click("#recoverExport")
        download = await dl_info.value
        backup_file = root / download.suggested_filename
        await download.save_as(backup_file)
        await expect(page.locator("#recoverNote")).to_contain_text("已在本机导出加密备份")

        # Verify ZERO network requests, still logged out, old slot untouched, valid BIANBOOK1 ciphertext.
        assert net_requests == [], f"unexpected network requests during offline recovery: {net_requests}"
        await expect(page.locator("#panel")).to_be_hidden()
        assert await page.evaluate("Object.fromEntries(Object.entries(localStorage))") == old_storage
        raw_backup = backup_file.read_bytes()
        assert raw_backup.startswith(b"BIANBOOK1")
        assert note_text.encode() not in raw_backup
        assert todo_text.encode() not in raw_backup
        assert old_code.encode() not in raw_backup

        # 4. Issue new permanent ordinary software access code on transition_ag.
        perm_file = root / "permanent.txt"
        bian_owner.provision(cfg, output=perm_file, software=True, permanent=True)
        perm_code = perm_file.read_text().strip()

        # 5. Login with permanent code, import the offline-exported .bian backup, verify restoration.
        await page.fill("#token", perm_code)
        await page.press("#token", "Enter")
        await expect(page.locator("#panel")).to_be_visible()
        await page.click('[data-page="memory"]')
        await expect(page.locator("#fileTools")).to_be_visible()
        await page.click("#importBook")
        await page.set_input_files("#bookSource", str(backup_file))
        await page.fill("#bookPassword", backup_pass)
        await page.click("#filePrepare")
        await expect(page.locator("#fileRows")).to_contain_text(note_text)
        await expect(page.locator("#fileRows")).to_contain_text(todo_text)
        await page.click("#fileCommit")
        await expect(page.locator("#notes")).to_contain_text(note_text)
        await expect(page.locator("#storageStatus")).to_contain_text("已导入并加密保存")

        await page.click('[data-page="tasks"]')
        await expect(page.locator("#queue")).to_contain_text(todo_text)

        # Verify both old slot (untouched) and new slot exist in localStorage.
        new_storage = await page.evaluate("Object.fromEntries(Object.entries(localStorage))")
        assert len(new_storage) == 2
        assert new_storage[old_slot] == old_cipher

        # 6. Reload page, login again with permanent code, restore from new slot.
        await page.goto(base)
        await page.fill("#token", perm_code)
        await page.press("#token", "Enter")
        await expect(page.locator("#panel")).to_be_visible()
        await page.click('[data-page="memory"]')
        await page.click("#restoreLocal")
        await expect(page.locator("#notes")).to_contain_text(note_text)
        await page.click('[data-page="tasks"]')
        await expect(page.locator("#queue")).to_contain_text(todo_text)

        assert not page_errors, f"browser page errors: {page_errors}"
        print("OK: offline recovery (0 network requests, lossless) + permanent code import/restore verified")


if __name__ == "__main__":
    asyncio.run(main())
