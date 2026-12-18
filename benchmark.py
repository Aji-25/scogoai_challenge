import json
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter_ns


class Trial(dict):
    def __enter__(self):
        self.update(utc=datetime.now(timezone.utc).isoformat(), voice_ms=None,
                    capture_ms=None, model_ms=None, validation_ms=None, click_ms=None,
                    usage=None, audio_seconds=0, error=None)
        return self

    @contextmanager
    def time(self, stage):
        self["stage"] = stage
        start = perf_counter_ns()
        try:
            yield
        finally:
            self[stage + "_ms"] = (perf_counter_ns() - start) / 1e6

    def __exit__(self, kind, error, traceback):
        calls = self.get("calls", [])
        self["usage"] = {key: sum(c.get("usage", {}).get(key, 0) for c in calls) for key in ("promptTokenCount","candidatesTokenCount","totalTokenCount")}
        self["unknown_usage_calls"] = sum("usage" not in c for c in calls)
        if calls:
            self["model_ms"] = sum(c["ms"] for c in calls)
        if error is not None:
            self["error"] = {"stage": self["stage"], "type": kind.__name__, "reason": str(error)}
        if "speech_end_ns" in self:
            for item in self.get("flux_events", []):
                item["relative_ms"] = (item["received_ns"] - self["speech_end_ns"]) / 1e6
            for call in calls:
                call["relative_ms"] = (call["start_ns"] - self["speech_end_ns"]) / 1e6
            self["total_ms"] = (self.get("completed_ns", perf_counter_ns()) - self["speech_end_ns"]) / 1e6
        folder = Path(__file__).resolve().parent / "results/day4"
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / ("agent_" + self["agent"] + ".jsonl")).open("a") as out:
            print(json.dumps(self), file=out)
        print({k: v for k, v in self.items() if k.endswith("_ms") or k in ("transcript","stage","error")})
