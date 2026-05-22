from __future__ import annotations

from dataclasses import dataclass, field
import time


@dataclass(slots=True)
class ScriptQuotaStat:
    success: int = 0
    failure: int = 0
    recent_errors: list[str] = field(default_factory=list)

    def state(self) -> str:
        if any("quota" in e.lower() for e in self.recent_errors[-5:]):
            return "WARN"
        if self.failure > (self.success * 2 + 3):
            return "DEAD"
        return "GOOD"


class QuotaMonitor:
    def __init__(self):
        self._stats: dict[str, ScriptQuotaStat] = {}
        self._events: dict[str, list[tuple[float, bool]]] = {}
        self._cooldown_until: dict[str, float] = {}

    def record(self, script_id: str, ok: bool, error: str | None = None) -> None:
        stat = self._stats.setdefault(script_id, ScriptQuotaStat())
        self._events.setdefault(script_id, []).append((time.time(), ok))
        if len(self._events[script_id]) > 2000:
            self._events[script_id] = self._events[script_id][-2000:]
        if ok:
            stat.success += 1
        else:
            stat.failure += 1
            if error:
                stat.recent_errors.append(error)
                if len(stat.recent_errors) > 50:
                    stat.recent_errors = stat.recent_errors[-50:]
                if "quota" in error.lower():
                    self._cooldown_until[script_id] = time.time() + 900.0

    def snapshot(self) -> dict[str, str]:
        return {sid: self.state(sid) for sid in self._stats.keys()}

    def state(self, script_id: str) -> str:
        stat = self._stats.get(script_id)
        if stat is None:
            return "UNKNOWN"
        now = time.time()
        if self._cooldown_until.get(script_id, 0.0) > now:
            return "COOLDOWN"
        return stat.state()

    def success_rate(self, script_id: str, window_s: float = 900.0) -> float:
        now = time.time()
        events = self._events.get(script_id, [])
        recent = [ok for ts, ok in events if ts >= now - max(1.0, window_s)]
        if not recent:
            return 0.0
        return sum(1 for ok in recent if ok) / len(recent)

    def predict_exhaustion_risk(self, script_id: str) -> str:
        sr = self.success_rate(script_id)
        if self.state(script_id) == "COOLDOWN":
            return "HIGH"
        if sr < 0.35:
            return "HIGH"
        if sr < 0.65:
            return "MEDIUM"
        return "LOW"
