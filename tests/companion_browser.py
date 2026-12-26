"""Optional headless component of companion_offline.py. Only the synthetic local proxy."""
from pathlib import Path
import re
import sys

from playwright.sync_api import expect, sync_playwright


def check(origin, credential, chromium, target, mode):
    if not re.fullmatch(r"https://localhost:[0-9]{1,5}", origin):
        raise ValueError("loopback origin required")
    out = Path(target)
    out.mkdir(parents=True, exist_ok=False)
    base = origin + "/companion/"
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=chromium, headless=True, args=[
            "--disable-background-networking", "--disable-sync", "--disable-component-update",
            "--no-first-run", "--no-default-browser-check", "--no-proxy-server",
            "--host-resolver-rules=MAP localhost 127.0.0.1, MAP * ~NOTFOUND"])
        try:
            for name, width, height in [("desktop", 1360, 900), ("mobile", 390, 844)]:
                context = browser.new_context(viewport={"width":width, "height":height},
                    ignore_https_errors=True, is_mobile=name=="mobile", has_touch=name=="mobile")
                context.route("**/*", lambda route: route.continue_()
                              if route.request.url.startswith(base) else route.abort())
                page = context.new_page()
                page.set_default_timeout(5000)
                errors = []
                page.on("pageerror", lambda error: errors.append(type(error).__name__))
                loc = page.locator
                if mode=="cold":
                    page.add_init_script("Object.defineProperty(window,'documentPictureInPicture',{value:null})")
                page.goto(base)
                def tab(key):
                    loc(f'nav [data-page="{key}"]').click()
                    expect(loc("#"+key)).to_be_visible()

                def capture(suffix=""):
                    if not page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"):
                        raise ValueError("layout overflow")
                    page.screenshot(path=out/(name+suffix+".png"), full_page=True)
                expect(loc("#login")).to_be_visible()
                page.screenshot(path=out/(name+"-login.png"), full_page=True)
                loc("#token").fill(Path(credential).read_text().strip())
                loc("#loginForm button").click()
                expect(loc("#panel")).to_be_visible()
                expect(loc("#token")).to_have_value("")
                expect(loc("#cloud")).to_have_text("在线")
                expect(loc("#robot")).to_have_text("在线")
                capture("-home")
                loc("#human").click()
                expect(loc("#human")).to_have_attribute("aria-pressed","true")
                page.evaluate("""async () => {
                    const img=new Image();
                    img.src='pair.png'; await img.decode();
                    if(document.querySelector('.sky .portrait').clientWidth<140)throw Error('portrait missing');
                }""")
                capture("-portrait")
                if mode=="cold":
                    loc("#float").click()
                    expect(loc("#windowNote")).to_contain_text("页内")
                    old=loc("#companion").bounding_box()
                    loc("#larger").click()
                    assert loc("#companion").bounding_box()["width"]>old["width"]
                    loc("#swap").click()
                    capture("-float")
                    loc("#fold").click()
                    expect(loc("#companion")).to_be_hidden()
                elif name=="desktop":
                    loc("#float").click()
                    expect(loc("#float")).to_contain_text("收起")
                    active=page.evaluate("!!window.documentPictureInPicture?.window")
                    if active:
                        assert page.evaluate("""() => {
                            const w=documentPictureInPicture.window;
                            const image=w.document.querySelector('.portrait');
                            return image.offsetWidth>40&&w.getComputedStyle(image).backgroundImage.includes('pair.png')
                        }""")
                        for _ in range(50):
                            if page.evaluate("documentPictureInPicture.window.document.querySelector('#companion .portrait').offsetHeight>40"):
                                break
                            page.wait_for_timeout(50)
                        else:
                            raise ValueError("empty document picture-in-picture")
                        page.evaluate("documentPictureInPicture.window.document.querySelector('#swap').click()")
                        expect(loc("#miniature")).to_have_attribute("aria-pressed","true")
                    print("Document PiP active:",active,flush=True)
                    loc("#float").click()
                    expect(loc("#companion")).to_be_hidden()
                loc("#miniature").click()
                # Synthetic local-only browser speech. Never acquire a microphone.
                page.evaluate("""() => {
                    class LocalSpeech {
                        get processLocally(){return this.local}
                        set processLocally(value){this.local=value}
                        static async available(opts){return opts.processLocally?'available':'unavailable'}
                        start(){
                            if(!this.local)throw Error();
                            queueMicrotask(()=>{this.onresult({results:[[{transcript:'听写样本'}]]});this.onend()})
                        }
                        abort(){}
                    }
                    Object.defineProperty(window,'SpeechRecognition',{value:LocalSpeech});
                }""")
                loc("#listen").click()
                expect(loc("#text")).to_have_value("听写样本")
                expect(loc("#messages .mine")).to_have_count(0)
                loc("#text").fill("")
                tab("memory")
                loc("#memo").fill("仅本页样本")
                loc("#jot button").click()
                expect(loc("#notes")).to_contain_text("仅本页样本")
                loc("#notes button").click()
                expect(loc("#notes")).to_be_empty()
                tab("tasks")
                loc("#todo").fill("休息")
                loc("#schedule button:not(#noTimer)").click()
                expect(loc("#queue")).to_contain_text("休息")
                loc("#queue button").click()
                expect(loc("#queue")).to_be_empty()
                loc("#tasks .handoff").click()
                expect(loc("#transfer p").first).to_be_visible()
                tab("settings")
                expect(loc("#cost")).to_contain_text("已知费用")
                tab("home")
                if mode=="paired":
                    expect(loc("#pc")).to_have_text("已配对")
                    expect(loc("#permission")).to_be_visible()
                    expect(loc("#usePc")).not_to_be_checked()
                    loc("#usePc").check()
                    loc("#text").fill("描述白云")
                    loc("#ask").click()
                    expect(loc("#messages")).to_contain_text("本机文字样本")
                    expect(loc("#messages")).to_contain_text("电脑 · 模型回答")
                    expect(loc("#usePc")).not_to_be_checked()
                    page.screenshot(path=out/(name+".png"), full_page=True)
                    tab("settings")
                    loc("#logout").click()
                    if errors:
                        raise ValueError("paired browser error")
                    context.close()
                    continue
                expect(loc("#pc")).to_have_text("离线")
                expect(loc("#permission")).to_be_hidden()
                tab("device")
                loc("#volume").click()
                expect(loc("#receipt")).to_contain_text("音量36")
                tab("home")
                loc("#text").fill("现在几点了")
                loc("#ask").click()
                expect(loc("#messages")).to_contain_text("北京时间")
                page.screenshot(path=out/(name+".png"), full_page=True)
                if not page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"):
                    raise ValueError("layout overflow")
                tab("device")
                loc("#words").fill("播报回环")
                loc("#speak").click()
                expect(loc("#speak")).to_be_disabled()
                # Wait for the gateway to report playback, not just a disabled form.
                for _ in range(16):
                    loc("#refresh").click()
                    if "正在发送播报" in loc("#route").text_content():
                        break
                    page.wait_for_timeout(50)
                expect(loc("#route")).to_contain_text("正在发送播报")
                loc("#silence").click()
                expect(loc("#receipt")).to_contain_text("已取消网关播报")
                loc("#stop").click()
                expect(loc("#brakeReceipt")).to_contain_text("新板已受理撤权")
                capture("-receipt")
                context.set_offline(True)
                expect(loc("#cloud")).to_have_text("失联")
                for action in ("stop","silence","volume","speak","ask"):
                    expect(loc("#"+action)).to_be_disabled()
                context.set_offline(False)
                loc("#refresh").click()
                expect(loc("#cloud")).to_have_text("在线")
                tab("settings")
                loc("#logout").click()
                expect(loc("#login")).to_be_visible()
                expect(loc("#messages")).to_be_empty()
                if errors or page.evaluate("localStorage.length+sessionStorage.length") or context.cookies():
                    raise ValueError("page errors or client persistence")
                context.close()
        finally:
            browser.close()


if __name__=="__main__":
    check(*sys.argv[1:])
