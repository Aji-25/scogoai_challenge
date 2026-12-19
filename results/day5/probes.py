"""Separate diagnostics. No commands dispatched, no microphone audio."""
import asyncio, json, os, time
from pathlib import Path
from websockets.asyncio.client import connect
from flux import URL
from gemini import Gemini
from bridge import Helper
D=Path("results/day5")
async def ping(url):
    values=[]
    async with connect(url,additional_headers={"Authorization":"Token "+os.environ["DEEPGRAM_API_KEY"]}) as ws:
        assert json.loads(await ws.recv())["type"]=="Connected"
        for _ in range(6):
            result=await ws.ping()
            values.append(1000*await result)
            await asyncio.sleep(.15)
    return values
class Detail(Gemini):
    async def request(self,call,body=None):
        if body and self.detail=="default": body["generationConfig"].pop("mediaResolution")
        return await super().request(call,body)
async def main():
    results={}
    for region,url in [("EU",URL),("default",URL.replace("api.eu.","api."))]:
        try: results[region]=await ping(url)
        except Exception as exc: results[region]=type(exc).__name__
    (D/"ping.json").write_text(json.dumps(results))
    h=Helper()
    try:
        meta,jpg=h.call("capture")
        assert meta["app"]=="com.apple.calculator"
        (D/"probe.jpg").write_bytes(jpg)
    finally: h.close()
    m=Detail()
    try:
        await m.warm()
        with (D/"detail.jsonl").open("x") as out:
            for detail in ["default","low","low","default"]*2:
                m.detail=detail
                log=dict(detail=detail)
                try: log["result"]=await m.plan("Click the seven button.",log,jpeg=jpg)
                except Exception as exc: log["error"]=str(exc)
                print(json.dumps(log),file=out,flush=True)
    finally: await m.client.aclose()
asyncio.run(main())
