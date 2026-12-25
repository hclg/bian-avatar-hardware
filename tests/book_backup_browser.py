"""Run at repo root. Synthetic identities, public old UI, disposable loopback only."""
import argparse
import asyncio
from contextlib import AsyncExitStack
import json
from pathlib import Path
import secrets
import subprocess
import tempfile

from playwright.async_api import expect
from chat_browser import provision, test
from relay_browser import Relay

OLD = "f0842e871e563334daad920d50556b78cd6ed84b"


class Backup(Relay):
    async def run(self, browser, base, code, cfg, root, calls):
        mobile = self.stream
        view = "mobile" if mobile else "desktop"
        ctx = await browser.new_context(ignore_https_errors=True, is_mobile=mobile, has_touch=mobile,
                                        viewport=dict(width=390, height=844) if mobile else dict(width=1360, height=900))
        old = {base + name: subprocess.check_output(
            ["git", "show", f"{OLD}:runtime/companion/{name or 'index.html'}"])
            for name in ("", "app.css", "app.js")}
        legacy = True
        marker, password = self.private, secrets.token_urlsafe(18)
        draft, chat = secrets.token_hex(7), secrets.token_hex(7)
        leaks, errors, posts = [], [], []
        ordinary = False

        async def audit(route):
            req = route.request
            if not req.url.startswith(base) or any(x in str(req.headers) + req.url + (req.post_data or "")
                                                   for x in (marker, password, draft, chat)):
                leaks.append(True)
                return await route.abort()
            if req.method == "POST":
                data = req.post_data_json
                posts.append(data)
                if not ordinary and data != {"op": "state"}:
                    leaks.append(True)
                    return await route.abort()
            if legacy and req.url in old:
                response = await route.fetch()
                return await route.fulfill(response=response, body=old[req.url])
            await route.continue_()

        await ctx.route("**/*", audit)
        p = await ctx.new_page()
        p.on("pageerror", lambda e: errors.append(type(e).__name__))
        p.set_default_timeout(5000)
        loc = p.locator

        async def tab(name):
            await p.click(f'[data-page="{name}"]')

        async def login(value):
            await p.fill("#token", value)
            await p.press("#token", "Enter")
            await expect(loc("#panel")).to_be_visible()
            await tab("memory")
            await expect(loc("#storageStatus")).to_contain_text("副本" if legacy is False and value == code else "保存")

        async def note(text):
            await p.fill("#memo", text)
            await p.click("#jot button")

        async def task(text, minutes=None):
            await p.fill("#todo", text)
            if minutes:
                await p.fill("#minutes", str(minutes))
            await p.click("#schedule button:not(#noTimer)" if minutes else "#noTimer")

        async def slots():
            return await p.evaluate("Object.fromEntries(Object.entries(localStorage))")

        async def snapshot():
            return await p.evaluate("[JSON.stringify(book), JSON.stringify(localStorage)]")

        async def quota(fail):
            await p.evaluate("""fail=>{
                window.normalWrite ??= Storage.prototype.setItem;
                Storage.prototype.setItem=fail?()=>{throw new DOMException("full","QuotaExceededError")}:normalWrite
            }""", fail)

        async def fill_password(value):
            await p.fill("#bookPassword", value)

        async def preview(payload, value=password, success=True):
            await p.click("#importBook")
            await p.set_input_files("#bookSource", dict(name="synthetic.bian",
                                    mimeType="application/octet-stream", buffer=payload))
            await fill_password(value)
            await p.click("#filePrepare")
            if success:
                await expect(loc("#fileDetails")).to_be_visible()
                await p.click("#fileDetails summary")
                assert await p.evaluate("""() => {
                    const d=document.getElementById('bookFile');
                    return d.scrollWidth<=d.clientWidth&&document.documentElement.scrollWidth<=innerWidth;
                }""")
                assert await p.input_value("#bookPassword") == await p.input_value("#bookSource") == ""

        async def cancel():
            await p.click("#fileCancel")
            assert await p.evaluate("!fileDialog.open&&!fileSession&&!el('fileRows').textContent&&!el('bookSource').value")

        # Create actual legacy ciphertext under the same origin, not a hand-built localStorage record.
        first, late, future, conflict, unsaved = [x + marker for x in ("便签", "到期", "以后", "冲突", "<b>临时</b>")]
        await p.goto(base)
        await login(code)
        assert not await loc("#exportBook").count()
        await note(first)
        await tab("tasks")
        await task(late, 1)
        await task(future, 60)
        await task(conflict)
        await tab("memory")
        await p.click("#saveLocal")
        await expect(loc("#storageStatus")).to_contain_text("已加密")
        old_slots = await slots()
        assert len(old_slots) == 1 and marker not in str(old_slots)
        legacy = False
        await p.reload()
        await login(code)
        await p.click("#restoreLocal")
        await expect(loc("#storageStatus")).to_contain_text("已恢复")
        assert first in await loc("#notes").text_content() and await loc("#queue li").count() == 3
        await quota(True)
        await note(unsaved)
        await expect(loc("#storageStatus")).to_contain_text("保存失败")
        await quota(False)
        await p.fill("#memo", draft)
        await p.evaluate("x=>bubble(x)", chat)
        before = await snapshot()
        await p.click("#exportBook")
        await expect(loc("#fileCurrent")).to_contain_text("未提交")
        await expect(loc("#fileCurrent")).to_contain_text("1 项未保存")
        for a, b in ((password, password+"x"), ("short", "short"), (code, code)):
            await fill_password(a)
            await p.fill("#bookRepeat", b)
            await p.click("#filePrepare")
            await expect(loc("#fileHint")).to_contain_text("检查口令")
        await fill_password(password)
        await p.fill("#bookRepeat", password)
        async with p.expect_download() as downloaded:
            await p.click("#filePrepare")
        download = await downloaded.value
        assert download.suggested_filename.endswith(".bian")
        raw = (await download.path()).read_bytes()
        await download.delete()
        assert raw.startswith(b"BIANBOOK1") and all(x.encode() not in raw for x in (code, marker, password, draft, chat))
        assert await snapshot() == before and await slots() == old_slots
        # Inspect the complete authenticated plaintext independently of the app's decoder.
        assert await p.evaluate("""async ([data,pass])=>{
            const b=new Uint8Array(data), te=new TextEncoder(), api=crypto.subtle;
            const k=await api.importKey('raw',te.encode(pass),'PBKDF2',false,['deriveKey']);
            const dk=await api.deriveKey({name:'PBKDF2',hash:'SHA-256',iterations:600000,salt:b.slice(9,25)},
                k,{name:'AES-GCM',length:256},false,['decrypt']);
            const clear=await api.decrypt({name:'AES-GCM',iv:b.slice(25,37),additionalData:b.slice(0,9)},dk,b.slice(37));
            return new TextDecoder().decode(clear)===JSON.stringify(book.map(({kind,text,due})=>({kind,text,due})));
        }""", [list(raw), password])
        await preview(raw)
        assert unsaved in await loc("#fileRows").text_content()
        assert not await loc("#fileRows b").count()
        await cancel()
        assert await snapshot() == before and await p.input_value("#memo") == draft
        # A code-shaped string typed into an ordinary note cannot enter a backup.
        await note("访问码 "+secrets.token_urlsafe(32))
        await p.click("#exportBook")
        await fill_password(password)
        await p.fill("#bookRepeat", password)
        await p.click("#filePrepare")
        await expect(loc("#fileHint")).to_contain_text("未导出")
        await cancel()
        await loc("#notes button").last.click()
        assert await snapshot() == before

        new = root / "new"
        provision(cfg, output=new, software=True, online=True)
        new_code = new.read_text().strip()
        await p.reload()
        await p.fill("#token", code)
        async with p.expect_response(lambda r: r.status == 401):
            await p.press("#token", "Enter")
        await login(new_code)
        await expect(loc("#restoreLocal")).to_be_disabled()
        assert await slots() == old_slots and await loc("#notes li,#queue li").count() == 0
        assert await loc("#onlineMode").input_value() == ""
        # Advance the page clock only. One deadline is past, another remains in the future.
        clock = "const now=Date.now; Date.now=()=>now()+360000;"
        await p.add_init_script("(()=>{"+clock+"})()")
        await p.evaluate("() => {"+clock+"}")
        # Clean transfer to the new grant, including the old page-only change.
        await preview(raw)
        await p.click("#fileCommit")
        await expect(loc("#fileStatus")).to_contain_text("已追加 5")
        await p.reload()
        await login(new_code)
        await p.click("#restoreLocal")
        await expect(loc("#storageStatus")).to_contain_text("已恢复")
        assert await p.evaluate("book") == json.loads(before[0])
        assert await p.evaluate("el('alarm').hidden&&timers.size===1")
        assert old_slots.items() <= (await slots()).items()
        # Reset only this disposable destination for the conflict cases.
        p.once("dialog", lambda dialog: dialog.accept())
        await p.click("#eraseLocal")
        await expect(loc("#storageStatus")).to_contain_text("已删除")
        assert await slots() == old_slots
        await p.reload()
        await login(new_code)
        # The destination can change in a second tab while the preview is open.
        await preview(raw)
        peer = await ctx.new_page()
        await peer.goto(base)
        await peer.fill("#token", new_code)
        await peer.press("#token", "Enter")
        await peer.click('[data-page="memory"]')
        await peer.fill("#memo", first)
        await peer.click("#jot button")
        await peer.click("#saveLocal")
        await expect(peer.locator("#storageStatus")).to_contain_text("已加密")
        await peer.close()
        before = await snapshot()
        await p.click("#fileCommit")
        await expect(loc("#fileHint")).to_contain_text("未导入")
        await cancel()
        assert await snapshot() == before
        await p.reload()
        await login(new_code)
        await preview(raw)
        assert await loc("#fileCommit").is_hidden()
        await cancel()
        await p.click("#restoreLocal")
        await expect(loc("#storageStatus")).to_contain_text("已恢复")
        assert first in await loc("#notes").text_content()
        await tab("tasks")
        await task(conflict, 20)
        await tab("memory")
        await expect(loc("#storageStatus")).to_contain_text("已加密")
        await quota(True)
        await note("保留"+marker)
        await expect(loc("#storageStatus")).to_contain_text("保存失败")
        await quota(False)
        before = await snapshot()
        await preview(raw)
        assert await loc("#fileCommit").is_hidden() and "重试保存" in await loc("#fileHint").text_content()
        await cancel()
        assert await snapshot() == before
        await p.click("#saveLocal")
        await expect(loc("#storageStatus")).to_contain_text("已加密")
        before = await snapshot()

        # File bounds, authenticated corruption, cancellation and retry. No data changes until commit.
        broken = raw[:-1] + bytes([raw[-1] ^ 1])
        async def fixture(n, **fields):
            # Syntactically authenticated test files with a forbidden schema or row count.
            return bytes(await p.evaluate("""async ([n,fields,password])=>{
                const salt=crypto.getRandomValues(new Uint8Array(16)),iv=crypto.getRandomValues(new Uint8Array(12));
                const rows=Array.from({length:n},(_,i)=>({text:String(i),kind:'notes',due:null,...fields}));
                const k=await fileKey(password,salt,"encrypt");
                const sealed=await crypto.subtle.encrypt({name:'AES-GCM',iv,additionalData:bookHeader},
                    k,encode(JSON.stringify(rows)));
                return [...bookHeader,...salt,...iv,...new Uint8Array(sealed)];
            }""", [n, fields, password]))
        for payload, key in ((raw, password+"x"), (broken, password), (raw[:20], password),
                             (b"X"+raw[1:], password), (b"X"*102401, password),
                             (await fixture(101), password), (await fixture(1, action="untrusted"), password),
                             (await fixture(1, kind="queue", due=-1), password)):
            await preview(payload, key, False)
            await expect(loc("#fileHint")).to_contain_text("100 KiB" if len(payload)>102400 else "无法验证")
            assert await loc("#fileCommit").is_hidden()
            await cancel()
            assert await snapshot() == before
        await preview(await fixture(100))
        await expect(loc("#fileHint")).to_contain_text("合计超过")
        assert await loc("#fileCommit").is_hidden()
        await cancel()
        assert await snapshot() == before
        await preview(raw)
        hint = await loc("#fileHint").text_content()
        assert all(x in hint for x in ("可追加 3", "重复 1", "时间冲突 1"))
        assert "已到期" in await loc("#fileRows").text_content()
        await p.keyboard.press("Escape")
        assert await snapshot() == before
        # Cancel after confirmation but before the real authorization response is consumed.
        await preview(raw)
        await p.evaluate("""()=>new Promise(held=>{
            const real=window.fetch;
            window.fetch=async (...args)=>{
                window.fetch=real;
                const response=await real(...args);
                await new Promise(resolve=>{window.resumeAuth=resolve;held();});
                return response;
            };
            el('fileCommit').click();
        })""")
        await cancel()
        await p.evaluate("window.resumeAuth()")
        await preview(raw)
        assert await snapshot() == before
        await quota(True)
        await p.click("#fileCommit")
        await expect(loc("#fileHint")).to_contain_text("未导入")
        await quota(False)
        await cancel()
        assert await snapshot() == before

        # An ignored write must not result in a success receipt or mutate the active list.
        await preview(raw)
        await p.evaluate("Storage.prototype.setItem=()=>undefined")
        await p.click("#fileCommit")
        await expect(loc("#fileHint")).to_contain_text("未导入")
        await quota(False)
        await cancel()
        assert await snapshot() == before

        await preview(raw)
        await p.evaluate("() => {el('fileCommit').click();el('fileCommit').click()}")
        await expect(loc("#fileStatus")).to_contain_text("已追加 3")
        assert not await loc("#notes b").count()
        assert await loc("#notes li").count() == await loc("#queue li").count() == 3
        assert await p.evaluate("el('alarm').hidden&&timers.size===2")
        assert await p.evaluate("x=>book.some(r=>r.text===x&&r.due!==null)", conflict)
        migrated = await slots()
        assert len(migrated) == 2 and old_slots.items() <= migrated.items()
        assert all(x not in str(migrated) for x in (password, marker, code, new_code, draft, chat))
        await p.reload()
        await login(new_code)
        await p.click("#restoreLocal")
        await expect(loc("#storageStatus")).to_contain_text("已恢复")
        assert await loc("#notes li").count() == await loc("#queue li").count() == 3
        assert unsaved in await loc("#notes").text_content() and "已到期" in await loc("#queue").text_content()
        assert await p.evaluate("el('alarm').hidden&&timers.size===2")
        await preview(raw)
        assert "没有可追加" in await loc("#fileHint").text_content() and await loc("#fileCommit").is_hidden()
        await cancel()
        assert await slots() == migrated and not calls and not self.remote and not leaks and not errors
        assert posts and all(row == {"op":"state"} for row in posts)
        # Verify no carryover to either model after import.
        ordinary = True
        await tab("home")
        for mode, question in (("", "小雨天适合散步吗"), ("once", "如何整理桌面空间？")):
            await p.select_option("#onlineMode", mode)
            await p.fill("#text", question)
            await p.click("#ask")
            await expect(loc("#ask")).to_be_enabled(timeout=38000)
        assert len(self.local) == len(self.remote) == 1
        assert await loc("#onlineMode").input_value() == ""
        assert all(x not in str(self.local)+str(self.remote) for x in (marker,password,code,new_code,chat,draft))
        ordinary = False
        # Revoke between preview and confirmation on a fresh identity with no existing book.
        temporary = root/"temporary"
        provision(cfg, output=temporary, software=True)
        await p.reload()
        await login(temporary.read_text().strip())
        await preview(raw)
        await expect(loc("#fileCommit")).to_be_visible()
        provision(cfg, software=True)
        await p.evaluate("el('fileCommit').click()")
        await expect(loc("#login")).to_be_visible()
        assert await p.evaluate("!fileDialog.open&&!fileSession&&!el('fileRows').textContent&&!book.length")
        assert await slots() == migrated and not errors and not leaks
        print(json.dumps(dict(view=view, source=OLD[:7], legacy_rows=4, backup_rows=5, unsaved=1,
                              old_http=401, new_auto_restore=False, clean_restored=5, code_note_blocked=True,
                              appended=3, duplicate=1, conflict=1,
                              restored=6, overdue=1, replays=0, rejected_files=8, quota_preserved=True,
                              stale_tab_blocked=True, cancel_late_blocked=True, combined_limit_blocked=True,
                              silent_write_blocked=True,
                              revoked=True, backup_payloads=0, model_leaks=0, errors=0)), flush=True)
        await ctx.close()


async def main():
    args = argparse.Namespace(before=False, native=False, long=False)
    for mobile in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            args.output = root
            async with AsyncExitStack() as stack:
                await test(stack, root, args, Backup(root, mobile))


if __name__ == "__main__":
    asyncio.run(main())
