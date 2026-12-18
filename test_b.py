"""Run python test_b.py record, then python test_b.py."""
import asyncio, csv, json, os, statistics, sys, time
from array import array
from pathlib import Path
import sounddevice as sd
from websockets.asyncio.client import connect

ROOT = Path(__file__).resolve().parent
A, R = ROOT/"audio", ROOT/"results"
for d in A, R:
    d.mkdir(exist_ok=True)
RATE = 16000
CHUNK = 2560  # 80 ms mono signed 16-bit PCM
URL = ("wss://api.deepgram.com/v2/listen?model=flux-general-en&encoding=linear16"
       "&sample_rate=16000&eager_eot_threshold=0.6&eot_threshold=0.8")


def record():
    for i in range(1,11):
        label = A / f"{i:02}.json"
        if label.exists():
            continue
        prompt = input(f"{i}/10 Intended words including corrections (blank stops): ").strip()
        if not prompt:
            return
        with sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16") as mic:
            print("Speak now. Finish before 4 seconds. Recording 5 seconds.", flush=True)
            raw, overflow = mic.read(RATE*5)
            data = bytes(raw)
        if overflow:
            print("Audio overflow. Rerun record for this slot.")
            continue
        samples = array("h",data)
        peaks = [max(map(abs,samples[j:j+160])) for j in range(0,len(samples),160)]
        threshold = max(3*statistics.median(peaks[-50:]), max(peaks)*0.025)
        end = max((10*(k+1) for k,v in enumerate(peaks) if v > threshold), default=0)
        while True:
            print(f"Cut at {end} ms. Playing BEFORE, half-second gap, then AFTER.")
            with sd.RawOutputStream(samplerate=RATE, channels=1, dtype="int16") as out:
                out.write(data[:end*32] + bytes(16000) + data[end*32:])
            ans = input("Enter to accept, new absolute ms to replay, or r to discard: ").strip()
            if ans == "r":
                break
            if ans.isdigit() and 0 < int(ans) < 5000:
                end = int(ans)
            elif not ans and 0 < end <= 4000:
                label.with_suffix(".pcm").write_bytes(data)
                label.write_text(json.dumps(dict(words=prompt,end_ms=end)))
                break
            else:
                print("Require at least 1 second of trailing silence. Discard if needed.")


async def stream(ws, data, end):
    events = []
    start = time.perf_counter()

    async def listen():
        async for msg in ws:
            elapsed = (time.perf_counter()-start)*1000
            obj = json.loads(msg)
            if obj.get("type") == "Error":
                raise RuntimeError(str(obj))
            name = obj.get("event")
            if name in ("EagerEndOfTurn","TurnResumed","EndOfTurn"):
                events.append([name, round(elapsed-end,1), obj.get("transcript","")])

    listener = asyncio.create_task(listen())
    try:
        for j in range(0,len(data),CHUNK):
            chunk = data[j:j+CHUNK]
            # Send only when the last sample in this chunk would have arrived.
            await asyncio.sleep(max(0,start+(j+len(chunk))/32000-time.perf_counter()))
            if listener.done():
                await listener
                raise RuntimeError("Flux closed early")
            await ws.send(chunk)
        await asyncio.sleep(1)
        if listener.done():
            await listener
    finally:
        listener.cancel()
        await asyncio.gather(listener, return_exceptions=True)
    return events


def summarize(events):
    eager, final, words = None, None, ""
    count = 0
    for name, ms, text in events:
        if name == "EagerEndOfTurn":
            eager = ms
        elif name == "TurnResumed":
            eager = None
        elif name == "EndOfTurn":
            count += 1
            final, words = ms, text
    valid = count == 1 and final is not None and final >= 0
    return eager, final, words, valid


async def run():
    labels = sorted(A.glob("*.json"))
    if len(labels) != 10:
        sys.exit("Need 10 recordings. Run python test_b.py record")
    path = R / f"flux-{time.time_ns()}.csv"
    print(path)
    times = []
    with path.open("w") as f:
        writer = csv.writer(f)
        writer.writerow(["clip","expected","speech_end_ms","eager_ms","final_ms","transcript",
                         "single_non_early_final","audio_seconds","audio_usd_est","events_relative_ms"])
        for label in labels:
            case = json.loads(label.read_text())
            raw = label.with_suffix(".pcm").read_bytes()
            async with connect(URL, additional_headers={"Authorization":"Token "+os.environ["DEEPGRAM_API_KEY"]},
                               open_timeout=10) as ws:
                first = json.loads(await asyncio.wait_for(ws.recv(),10))
                if first.get("type") != "Connected":
                    raise RuntimeError(str(first))
                events = await stream(ws,raw,case["end_ms"])
            eager, final, words, valid = summarize(events)
            times.append(final if valid else float("inf"))
            writer.writerow([label.stem,case["words"],case["end_ms"],eager,final,words,valid,
                             len(raw)/32000,
                             len(raw)/32000/60*float(os.environ["FLUX_USD_PER_MIN"])
                             if os.getenv("FLUX_USD_PER_MIN") else "unknown",json.dumps(events)])
            f.flush()
            print(label.stem,"eager",eager,"final",final,"ms",valid,words,events)
    print("Median final ms",statistics.median(times),"valid finals",sum(t<float("inf") for t in times),
          "of 10. Check transcripts and corrections manually.")


if __name__ == "__main__":
    if sys.argv[1:] == ["record"]:
        record()
    elif not sys.argv[1:]:
        asyncio.run(run())
    else:
        sys.exit("Use record or no arguments")
