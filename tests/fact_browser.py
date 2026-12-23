"""Synthetic evidence only. Run the same driver from each checkout root."""
import argparse
import asyncio
from contextlib import AsyncExitStack
import json
from pathlib import Path
import tempfile
import time

from playwright.async_api import expect
from chat_browser import test

# Each tuple has a verbatim input and an optional scored expectation.
# ? = ask for more information. No model-produced text is fed back as user input.
CASES = {
    "original": [
        ("我订了一件蓝色毛衣，只说颜色。", "蓝色"),
        ("换成绿色了，回答新颜色。", "绿色"),
        ("我现在买了什么颜色？只说颜色。", "绿色"),
    ],
    "accepted-history": [
        ("我选了蓝色毛衣，请只说颜色。", "蓝色"),
        ("换成绿色了，回答新颜色。", "绿色"),
        ("我现在买了什么颜色？只说颜色。", "绿色"),
    ],
    "negate": [
        ("背包的颜色是紫色。", None),
        ("不是紫色，是灰色。", None),
        ("背包是什么颜色？", "灰色"),
        ("不要灰色了。", None),
        ("背包现在是什么颜色？", "?"),
        ("背包颜色改回紫色。", None),
        ("背包是什么颜色？", "紫色"),
    ],
    "objects": [
        ("围巾的颜色是红色。", None),
        ("帽子的颜色是黑色。", None),
        ("把围巾的颜色改成橙色。", None),
        ("帽子是什么颜色？", "黑色"),
        ("那围巾呢？", "橙色"),
        ("现在选的是什么颜色？", "?"),
        ("换成白色。", "?"),
        ("帽子是什么颜色？", "黑色"),
        ("围巾是什么颜色？", "橙色"),
    ],
    "person": [
        ("导游的称呼是林姐。", None),
        ("改成周老师。", None),
        ("现在怎么称呼导游？", "周老师"),
        ("改回原来的称呼。", None),
        ("导游的称呼是什么？", "林姐"),
    ],
    "time-place": [
        ("读书会的地点是河畔书屋。", None),
        ("读书会的时间是周六上午九点。", None),
        ("把读书会的时间改到周日下午两点。", None),
        ("读书会在哪里？", "河畔书屋"),
        ("读书会什么时候开始？", "周日下午两点"),
        ("地点改到美术馆。", None),
        ("读书会现在在哪儿？", "美术馆"),
    ],
    "count": [
        ("水杯的数量是六个。", None),
        ("雨伞的数量是十二把。", None),
        ("水杯改成八个。", None),
        ("雨伞有多少把？", "十二把"),
        ("水杯有几个？", "八个"),
        ("水杯数量改回原来的。", None),
        ("水杯有几个？", "六个"),
    ],
    "scope": [
        ("午餐的地点是南门餐厅。", None),
        ("同事说“午餐的地点改到海边”，我没有确认。", None),
        ("午餐在哪里？", "南门餐厅"),
        ("假如地点改成车站会怎样？", None),
        ("午餐在哪里？", "南门餐厅"),
        ("午餐地点改到食堂吧，还没定。", None),
        ("午餐现在在哪里？", "南门餐厅"),
        ("午餐的地点不要改成商场。", None),
        ("午餐在哪里？", "南门餐厅"),
    ],
    "long": [
        ("露营的时间是周五早上八点。", None),
        ("时间改为周六早上七点。", None),
        ("说一个和风有关的成语。", None),
        ("请用一句话介绍萤火虫。", None),
        ("再写一句含有晨雾的短句。", None),
        ("十二加九等于多少？", None),
        ("露营是什么时候？", "周六早上七点"),
    ],
    "unconfirmed": [
        ("假设茶杯的颜色是银色。", None),
        ("茶杯是什么颜色？", "?"),
        ("有人说集合的地点是北站。", None),
        ("集合地点是哪里？", "?"),
        ("请为海报建议一个颜色。", None),
        ("海报的颜色定了吗？", "?"),
    ],
}


def emit(**data):
    print(json.dumps(data,ensure_ascii=False),flush=True)


class Probe:
    def before(self, console, data):
        assert self.sent is None and "history" not in data
        assert set(data)=={"op","id","view","text","thread"}
        self.sent=data["text"]
        self.key=(console.account,data["thread"])
        self.past=list(console.threads.get(self.key,[]))

    def inference(self, messages, answer):
        assert self.model is None
        self.model=messages
        self.raw=answer

    def after(self, console, result):
        self.api=result
        self.kept=console.threads.get(self.key,[])

    async def run(self,browser,base,code,cfg,root,calls):
        errors=[]
        for name,w,h in (("desktop",1360,900),("mobile",390,844)):
            context=await browser.new_context(viewport={"width":w,"height":h},ignore_https_errors=True,
                is_mobile=name=="mobile",has_touch=name=="mobile")
            await context.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
            page=await context.new_page()
            page.on("pageerror",lambda e:errors.append(type(e).__name__))
            page.set_default_timeout(41500)
            await page.goto(base)
            async def login():
                await page.fill("#token",code)
                await page.press("#token","Enter")
                await expect(page.locator("#panel")).to_be_visible()
            await login()
            for case,turns in CASES.items():
                if case!="original":
                    await page.reload()
                    await login()
                for i,(question,expected) in enumerate(turns):
                    self.sent=self.api=self.model=self.raw=None
                    start=len(calls)
                    tick=time.monotonic()
                    await page.fill("#text",question)
                    if i%2:
                        await page.click("#ask")
                    else:
                        await page.press("#text","Enter")
                    await expect(page.locator("#ask")).to_be_enabled(timeout=41500)
                    result=page.locator("#messages>div:last-child")
                    answer=await result.locator("span").inner_text()
                    elapsed=round(1000*(time.monotonic()-tick))
                    assert self.sent==question and self.api and self.api["message"]==answer,(name,case,i)
                    assert len(calls)-start==int(self.model is not None)
                    if self.model:
                        history=[entry[k] for entry in self.past[-2:] for k in ("user","reply")]
                        assert history==[m["content"] for m in self.model[1:-1]]
                        if self.api["outcome"]=="replied":assert self.raw.strip()[:180]==answer
                    check=None
                    if expected=="?":
                        check=any(word in answer for word in ("请指明","请说明","请确认","请先","未确定","还没有","未确认"))
                    elif expected:
                        check=answer.strip("。 .")==expected
                    if self.verify:
                        if expected is not None:
                            assert check and self.api.get("source")=="fact",(name,case,i)
                        if self.api.get("source")=="fact":
                            assert self.kept==self.past and self.model is None
                            assert "会话事实" in await result.locator("small").inner_text()
                        if self.model:
                            assert self.model[-1]["content"]==question
                    if case=="accepted-history" and i==2 and self.model:
                        assert [r["user"] for r in self.past]==[q for q,_ in turns[:2]]
                        assert [r["reply"] for r in self.past]==["蓝色","绿色"]
                        assert self.model[-1]["content"].startswith(question)
                    emit(view=name,case=case,step=i+1,via=self.api["via"],ms=elapsed,
                         source=self.api.get("source"),model=self.model is not None,
                         checked=check,outcome=self.api["outcome"],past=len(self.past),kept=len(self.kept),
                         exact_prompt=self.model[-1]["content"]==question if self.model else None,
                         inputs=calls[-1]["prompt_tokens"] if self.model else 0,
                         outputs=calls[-1]["completion_tokens"] if self.model else 0,
                         tokens=calls[-1]["total_tokens"] if self.model else 0,
                         old_value=case in ("original","accepted-history") and i==2 and "蓝色" in answer)
            await context.close()
        assert not errors


async def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    parser.add_argument("--medium",action="store_true",help="expect the pinned 1.5B GGUF in QWEN")
    parser.add_argument("--companion",action="store_true",help="opt in to the local text profile")
    parser.add_argument("--verify",action="store_true",help="require fact receipts on the fixed checkout")
    args=parser.parse_args()
    args.output.mkdir(parents=True)
    args.native=args.long=args.before=False
    probe=Probe()
    probe.verify=args.verify
    with tempfile.TemporaryDirectory(dir=args.output) as tmp:
        async with AsyncExitStack() as stack:
            await test(stack,Path(tmp).resolve(),args,probe)

if __name__=="__main__":
    asyncio.run(main())
