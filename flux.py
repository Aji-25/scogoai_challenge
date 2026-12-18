import asyncio
import json
import os
from pathlib import Path
from time import perf_counter_ns

import sounddevice as sd
from websockets.asyncio.client import connect

URL = ("wss://api.eu.deepgram.com/v2/listen?model=flux-general-en"
       "&encoding=linear16&sample_rate=16000&eager_eot_threshold=0.4&eot_threshold=0.5")
BLOCK = 2560  # 80 ms of signed mono PCM


class Flux:
    def __init__(self):
        self.sent = 0

    async def open(self):
        self.ws = await connect(URL, additional_headers={
            "Authorization": "Token " + os.environ["DEEPGRAM_API_KEY"]})
        if json.loads(await asyncio.wait_for(self.ws.recv(), 8))["type"] != "Connected":
            raise RuntimeError("flux_handshake")

    async def listen(self, log, recording=None, on_event=None):
        # Only audio transport runs while waiting for a final transcript.
        offset = self.sent
        if recording:
            clip = Path(recording)
            data = clip.read_bytes()
            end_ms = json.loads(clip.with_suffix(".json").read_text())["end_ms"]
        else:
            data = None
            end_ms = None
        start = perf_counter_ns()
        log["listen_start_ns"] = start
        log["flux_events"] = []

        async def send():
            if data is not None:
                for j in range(0, len(data), BLOCK):
                    chunk = data[j:j+BLOCK]
                    due = start + (j + len(chunk)) * 31250
                    await asyncio.sleep(max(0, (due - perf_counter_ns()) / 1e9))
                    await self.ws.send(chunk)
                    self.sent += len(chunk)
            else:
                loop = asyncio.get_running_loop()
                queue = asyncio.Queue(maxsize=8)
                overflow = False

                def enqueue(chunk, lost):
                    nonlocal overflow
                    if lost or queue.full():
                        overflow = True
                    else:
                        queue.put_nowait(chunk)

                def on_audio(buf, frames, timing, status):
                    loop.call_soon_threadsafe(enqueue, bytes(buf), bool(status))

                with sd.RawInputStream(samplerate=16000, channels=1, dtype="int16",
                                       blocksize=BLOCK // 2, callback=on_audio):
                    print("Listening. Say one command.", flush=True)
                    while True:
                        chunk = await queue.get()
                        if overflow:
                            raise RuntimeError("microphone_overflow")
                        await self.ws.send(chunk)
                        self.sent += len(chunk)

        async def receive():
            async for msg in self.ws:
                stamp = perf_counter_ns()
                event = json.loads(msg)
                if event.get("event"):
                    log["flux_events"].append(dict(
                        received_ns=stamp, event=event["event"], sequence=event.get("sequence_id"),
                        transcript=event.get("transcript", ""), audio_end=event.get("audio_window_end"),
                        end_confidence=event.get("end_of_turn_confidence"),
                        word_confidence=[w.get("confidence") for w in event.get("words", [])]))
                if event.get("type") == "Error":
                    raise RuntimeError("flux_" + str(event.get("code", "error")))
                if event.get("audio_window_end", 0) <= offset / 32000:
                    continue
                if on_event and event.get("event"):
                    on_event(event)
                if event.get("event") != "EndOfTurn":
                    continue
                if not event.get("transcript", "").strip():
                    raise RuntimeError("empty_transcript")
                if end_ms is not None:
                    last = end_ms
                    log["voice_reference"] = "clip_amplitude"
                else:
                    words = event.get("words", [])
                    if not words:
                        raise RuntimeError("missing_word_time")
                    last = (words[-1]["end"] - offset / 32000) * 1000
                    log["voice_reference"] = "flux_word_end_estimate"
                log["speech_end_ns"] = start + round(last * 1e6)
                log["voice_ms"] = (stamp - log["speech_end_ns"]) / 1e6
                if log["voice_ms"] < 0:
                    raise RuntimeError("premature_final")
                return event["transcript"]
            raise RuntimeError("flux_closed")

        tx, rx = asyncio.create_task(send()), asyncio.create_task(receive())
        try:
            async with asyncio.timeout(max(12, len(data)/32000 + 1) if recording else 60):
                await asyncio.wait([tx, rx], return_when=asyncio.FIRST_COMPLETED)
                if tx.done():
                    tx.result()
                return await rx
        finally:
            tx.cancel()
            rx.cancel()
            await asyncio.gather(tx, rx, return_exceptions=True)
            log["audio_seconds"] = (self.sent - offset) / 32000
