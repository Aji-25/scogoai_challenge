import argparse
import asyncio
from time import perf_counter_ns
from bridge import Helper
from flux import Flux
from gemini import Gemini
from benchmark import Trial


def check_app(meta, app):
    if app and meta["app"] != app:
        raise RuntimeError("unexpected_foreground_app")


def dispatch(helper, log, meta, action, **guard):
    log["action"] = action
    log["stage"] = "validation"
    fields = {k:v for k,v in action.items() if k != "action"}
    result = helper.call(action["action"], frame=meta["frame"], **fields, **guard)
    log["completed_ns"] = perf_counter_ns()
    log["validation_ms"] = result.get("validation_ms")
    log["click_ms"] = result.get("dispatch_ms")
    log["native"] = result
    if "error" in result:
        raise RuntimeError(result["error"])
    log["stage"] = "dispatched"


async def sequential(helper, voice, model, log, clip, app):
    text = await voice.listen(log, clip)
    log["transcript"] = text
    with log.time("capture"):
        response = helper.call("capture")
        if isinstance(response, dict):
            raise RuntimeError(response["error"])
        meta, jpeg = response
        log["capture"] = meta
        check_app(meta, app)
    with log.time("model"):
        action = await model.plan(text, log, jpeg=jpeg)
    dispatch(helper, log, meta, action)


async def run(args, strategy=sequential):
    model, voice, helper = Gemini(), Flux(), Helper()
    agent = "a" if strategy is sequential else "b"
    try:
        warmup = await model.warm()
        await voice.open()
        helper.call("ping")
        for i, clip in enumerate(args.replay or [None] * args.turns):
            with Trial(agent=agent, source=clip or "mic", stage="voice", turn_id=i*1000+1) as log:
                log["session_warmup"] = warmup
                await strategy(helper, voice, model, log, clip, args.app)
    finally:
        helper.close()
        await model.client.aclose()
        if hasattr(voice, "ws"):
            await voice.ws.close()


def options():
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", help="restrict to foreground bundle ID")
    parser.add_argument("--turns", type=int, default=1)
    parser.add_argument("--replay", nargs="+", help="16 kHz PCM clips with adjacent end_ms JSON")
    return parser.parse_args()


if __name__ == "__main__":
    asyncio.run(run(options()))
