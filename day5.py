"""Run from project root with Calculator available. Only test fixtures reset or move it."""
import asyncio, json, subprocess, sys, time, io, shutil
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager
from PIL import Image
from agent_a import sequential
from agent_b import concurrent
from benchmark import Trial
from bridge import Helper
from gemini import Gemini
from flux import Flux

D=Path("results/day5")
OLD=Path("results/day4/redo")
APP="com.apple.calculator"
SEVEN="results/diagnosis/08.pcm"
CLIPS={1:[SEVEN],2:[SEVEN,"results/day3/eight.pcm"],3:[SEVEN],4:[SEVEN],5:["results/day3/correct.pcm"]}
clock=time.perf_counter_ns

def save(path,data):
    path.write_text(json.dumps(data,indent=1)+"\n")

def activate():
    subprocess.run(["open","-a","Calculator"],check=True)
    time.sleep(.45)

@contextmanager
def video(enabled):
    proc=None
    if enabled:
        proc=subprocess.Popen(["bash","results/day4/video.sh"])
        time.sleep(1)
    try:
        activate()
        if proc and proc.poll() is not None: raise RuntimeError("video_failed")
        yield proc
    finally:
        if proc: proc.terminate(); proc.wait(timeout=5)

def grab(h,path=None):
    result=h.call("capture")
    if isinstance(result,dict): raise RuntimeError(result["error"])
    meta,jpg=result
    if meta["app"]!=APP: raise RuntimeError("wrong_app")
    if path:
        im=Image.open(io.BytesIO(jpg))
        im.thumbnail((560,420))
        im.save(path)
    return meta

async def move(log):
    while True:
        if log.get("calls") and "sent_ms" in log["calls"][0]:
            proc=await asyncio.create_subprocess_exec(str(OLD/"move"),"-100",stdout=asyncio.subprocess.PIPE)
            out,_=await proc.communicate()
            log["movement"]=out.decode()
            log["moved_ms"]=(clock()-log["calls"][0]["start_ns"])/1e6
            return
        await asyncio.sleep(.003)

async def task(folder,s,n,a,proc):
    key=f"s{s}-{n}-{a}"
    path=folder/(key+".json")
    if path.exists(): raise FileExistsError(path)
    row=dict(key=key,scenario=s,rep=n,agent=a,steps=[],utc=datetime.now(timezone.utc).isoformat())
    h,m,v=Helper(),Gemini(),Flux()
    try:
        meta=grab(h)
        assert meta["window_points"][0]>=100
        reset=h.call("shortcut",frame=meta["frame"],keyCode=53,modifiers=[])
        if "error" in reset: raise RuntimeError(reset["error"])
        await asyncio.sleep(.35)
        row["initial"]=grab(h,folder/(key+"-0.jpg"))
        row["warmup"],_=await asyncio.gather(m.warm(),v.open())
        for i,clip in enumerate(CLIPS[s],1):
            log=Trial(source=clip,stage="voice",turn_id=1+(i-1)*1000)
            row["steps"].append(log)
            mover=asyncio.create_task(move(log)) if s==4 else None
            try:
                async with asyncio.timeout(24):
                    await (sequential if a=="A" else concurrent)(h,v,m,log,clip,APP)
            except Exception as exc:
                log["error"]=str(exc) or type(exc).__name__
            finally:
                if mover:
                    if not mover.done() and not log.get("calls"): mover.cancel()
                    try: await asyncio.wait_for(mover,1)
                    except (asyncio.CancelledError,TimeoutError): pass
                    if "movement" in log:
                        log["restore"]=subprocess.check_output([OLD/"move","100"],text=True)
                if "speech_end_ns" in log and log.get("stage")=="dispatched":
                    log["latency_ms"]=(log["completed_ns"]-log["speech_end_ns"])/1e6
                if a=="B": log["stats"]=h.call("stats")
            if log.get("error")=="identity_unavailable": raise SystemExit("STOP identity_unavailable")
            await asyncio.sleep(.45)
            grab(h,folder/(key+f"-{i}.jpg"))
        if proc: row["video_alive"]=proc.poll() is None
    except Exception as exc:
        row["error"]=str(exc) or type(exc).__name__
    finally:
        save(path,row)
        print(key,row.get("error"),[(l.get("latency_ms"),l.get("error"),l.get("native",{}).get("label"),l.get("moved_ms")) for l in row["steps"]],flush=True)
        h.close()
        await m.client.aclose()
        if hasattr(v,"ws"): await v.ws.close()

async def idle(folder,a,motion,smoke):
    name="video_idle" if motion else "idle"
    path=folder/f"{name}-{a}.json"
    if path.exists(): raise FileExistsError(path)
    if not smoke and a=="B":
        shutil.copyfile(OLD/(name+".json"),path)
        return
    h,m,v=Helper(),Gemini(),Flux()
    log=Trial(stage="voice",turn_id=1)
    try:
        await v.open()
        start=clock()
        try:
            async with asyncio.timeout(2.5 if smoke else 66):
                await (sequential if a=="A" else concurrent)(h,v,m,log,str(OLD/"silence.pcm"),APP)
        except TimeoutError: log["status"]="no_turn_timeout"
        log.update(seconds=(clock()-start)/1e9,gemini_calls=len(log.get("calls",[])))
        print(name,a,log["seconds"],log["audio_seconds"],log["gemini_calls"],flush=True)
    finally:
        save(path,log)
        h.close()
        await m.client.aclose()
        if hasattr(v,"ws"): await v.ws.close()

async def main(mode):
    assert mode in ("smoke","full")
    smoke=mode=="smoke"
    folder=D/mode
    folder.mkdir(exist_ok=True)
    if not smoke:
        assert (D/"smoke/checked").exists()
        subprocess.run(["shasum","-a","256","-c",str(D/"locked.sha256")],check=True)
    for s in CLIPS:
        with video(s==3) as proc:
            for n in range(1,2 if smoke else 6):
                for a in ("AB" if (n+s)%2==0 else "BA"):
                    await task(folder,s,n,a,proc)
    for motion in (False,True):
        with video(motion) as proc:
            for a in "AB": await idle(folder,a,motion,smoke)
            if proc: assert proc.poll() is None

if __name__=="__main__": asyncio.run(main(sys.argv[1]))
