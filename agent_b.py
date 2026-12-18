import asyncio
from time import perf_counter_ns

from agent_a import check_app, dispatch, options, run


def normalized(text):
    return " ".join(text.strip().casefold().rstrip(".?!").split())


def ready(event):
    # Confidence is a scheduling hint only. Final confirmation is mandatory.
    words = event.get("words") or []
    if len(words) < 2 or event["event"] not in {"Update", "StartOfTurn", "EagerEndOfTurn"}:
        return False
    confidence = [w.get("confidence", 0) for w in words]
    return (event.get("end_of_turn_confidence", 0) >= 0.10
            and confidence[-1] >= 0.55
            and sum(confidence) / len(confidence) >= 0.80)


def targets(raw, meta):
    if "error" in raw:
        raise ValueError(raw["error"])
    if raw["window"] != meta["window"]:
        raise ValueError("map_window_changed")
    left, top, width, height = meta["window_points"]
    items = []
    for index, c in enumerate(raw["controls"]):
        if c["enabled"]:
            x, y, w, h = c["points"]
            items.append(dict(control=index, target=c["label"], x=round((x+w/2-left)*1000/width),
                              y=round((y+h/2-top)*1000/height)))
    if not items:
        raise ValueError("map_empty")
    return items


class Turn:
    def __init__(self, helper, model, log, app):
        self.helper, self.model, self.log, self.app = helper, model, log, app
        self.meta = None
        self.draft = None
        self.disabled = False
        self.version = log["turn_id"]

    def begin(self):
        self.meta = self.helper.call("begin", turn_id=self.version)
        if "error" in self.meta:
            raise RuntimeError(self.meta["error"])
        check_app(self.meta, self.app)
        self.log["capture"] = self.meta

    def cancel(self, reason):
        self.disabled = True
        if self.draft:
            self.draft.cancel()
        self.version += 1
        self.log["turn_id"] = self.version
        self.log.setdefault("cancellations", []).append(reason)
        self.log.setdefault("invalidations", []).append(dict(
            at_ns=perf_counter_ns(), version=self.version, reason=reason,
            draft_in_flight=bool(self.draft and not self.draft.done())))
        ack = self.helper.call("cancel", turn_id=self.version)
        if ack.get("turn_id") != self.version:
            raise RuntimeError("swift_cancel_failed")

    def event(self, event):
        kind = event["event"]
        text = event.get("transcript", "").strip()
        if self.meta is None and (kind == "StartOfTurn" or text):
            self.begin()
        if kind == "TurnResumed" and self.meta:
            self.cancel("TurnResumed")
            return
        if self.draft and not self.disabled and text and kind in {"Update", "EagerEndOfTurn"}:
            # Flux can revise a command without emitting TurnResumed.
            if normalized(text) != normalized(self.log["draft_text"]):
                self.cancel("partial_transcript_changed")
        if not text or self.disabled or self.draft or kind == "EndOfTurn":
            return
        if ready(event):
            self.log["trigger"] = "confidence"
            self.log["trigger_event"] = kind
            self.log["trigger_sequence"] = event.get("sequence_id")
            self.log["draft_text"] = text
            self.draft = asyncio.create_task(self.plan(text, early=True))

    async def image(self, text):
        t = perf_counter_ns()
        response = self.helper.call("latest")
        self.log["capture_ms"] = (perf_counter_ns()-t)/1e6
        if isinstance(response, dict):
            raise RuntimeError(response["error"])
        self.log["stream"] = response[0]
        return await self.model.plan(text, self.log, jpeg=response[1])

    async def plan(self, text, early=False):
        raw = self.helper.call("map")
        self.log["map_ms"] = raw.get("scan_ms")
        try:
            items = targets(raw, self.meta)
        except ValueError as exc:
            self.log["fallback"] = str(exc)
            return await self.image(text)
        self.log["map_size"] = len(items)
        try:
            return await self.model.plan(text, self.log, controls=items)
        except ValueError as exc:
            if str(exc) != "map_missing":
                raise
            self.log["fallback"] = "map_missing"
            # Never issue a second speculative request.
            return None if early else await self.image(text)

    async def resolve(self, text):
        if self.draft and not self.disabled:
            draft = self.log["draft_text"]
            if normalized(draft) != normalized(text):
                self.cancel("final_transcript_changed")
            else:
                action = await self.draft
                if action is None:
                    return await self.image(text)
                # Preserve literal case and spacing. Flux adds terminal punctuation.
                if action["action"] != "type" or draft.strip().rstrip(".?!") == text.strip().rstrip(".?!"):
                    return action
                self.cancel("literal_transcript_changed")
        return await self.plan(text)


async def concurrent(helper, voice, model, log, clip, app):
    with log.time("stream_setup"):
        status = helper.call("stream")
        if "error" in status:
            raise RuntimeError(status["error"])
    turn = Turn(helper, model, log, app)
    try:
        log["stage"] = "voice"
        text = await voice.listen(log, clip, turn.event)
        log["transcript"] = text
        log["stage"] = "model"
        action = await turn.resolve(text)
        dispatch(helper, log, turn.meta, action, turn_id=turn.version)
        if log["native"].get("pending"):
            log["observation"] = helper.call("observe", turn_id=turn.version)
    finally:
        if turn.draft:
            turn.draft.cancel()
            await asyncio.gather(turn.draft, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(run(options(), concurrent))
