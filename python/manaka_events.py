"""Event rules for the third-party build: Can't Stop and failure punishment.

Pure logic, no Qt and no device code. The control center ticks this once per
telemetry packet and uses the returned state both for output overrides and for
the in-game HUD. See docs/RELEASE_v1.1.1-thirdparty-1.0.md.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

DEFAULTS = {
    "can_stop": False,
    "rp_rate": 0.1,          # RP per second below this counts as stalled
    "rp_seconds": 10.0,      # stalled time before the punishment fires
    "failure": False,
    "failure_count": 3,      # failures above this value fire the punishment
    "punish_seconds": 10.0,
    "wave": "official_pulsating",
    "strength": 60,
    "ovc_level": "high",
    "coyote": True,
    "ovc": True,
    "hud": True,
}

OVC_LEVELS = ("low", "medium", "high")
REASONS = {"can-stop": "can-stop", "failure": "failure"}

WINDOW_SECONDS = 1.0
# The game reports the maximum NPC "strangeness" as 0..1; treat a full gauge
# as a failure (the user cannot escape). 0.7 clears the edge latch.
ALERT_FULL = 0.98
ALERT_CLEAR = 0.7


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def sanitize(raw) -> dict:
    """Merge user settings over the defaults and clamp every number."""
    data = dict(DEFAULTS)
    if isinstance(raw, dict):
        for key in DEFAULTS:
            if key in raw:
                data[key] = raw[key]
    for key in ("can_stop", "failure", "coyote", "ovc", "hud"):
        data[key] = bool(data[key])
    try:
        data["rp_rate"] = round(_clamp(float(data["rp_rate"]), 0.0, 50.0), 1)
    except (TypeError, ValueError):
        data["rp_rate"] = DEFAULTS["rp_rate"]
    try:
        data["rp_seconds"] = int(_clamp(float(data["rp_seconds"]), 1.0, 600.0))
    except (TypeError, ValueError):
        data["rp_seconds"] = int(DEFAULTS["rp_seconds"])
    try:
        data["failure_count"] = int(_clamp(float(data["failure_count"]), 1.0, 99.0))
    except (TypeError, ValueError):
        data["failure_count"] = int(DEFAULTS["failure_count"])
    try:
        data["punish_seconds"] = int(_clamp(float(data["punish_seconds"]), 1.0, 300.0))
    except (TypeError, ValueError):
        data["punish_seconds"] = int(DEFAULTS["punish_seconds"])
    try:
        data["strength"] = int(_clamp(float(data["strength"]), 0.0, 200.0))
    except (TypeError, ValueError):
        data["strength"] = int(DEFAULTS["strength"])
    data["wave"] = str(data["wave"] or DEFAULTS["wave"])
    level = str(data["ovc_level"] or "").lower()
    data["ovc_level"] = level if level in OVC_LEVELS else DEFAULTS["ovc_level"]
    return data


@dataclass
class EventState:
    punishing: bool = False
    remaining: float = 0.0
    reason: str = ""
    rp_rate: float | None = None
    rp_stall: float = 0.0
    failures: int = 0


class EventEngine:
    """Stateful rule runner; cheap enough to call per telemetry packet."""

    def __init__(self, settings=None) -> None:
        self.settings = sanitize(settings)
        self.state = EventState()
        self._samples: deque = deque()
        self._until = 0.0
        self._last = None
        self._stall = 0.0
        self._failures = 0
        self._previous_game_over = False
        self._alert_full = False

    def configure(self, raw) -> None:
        self.settings = sanitize(raw)

    def reset(self) -> None:
        self._samples.clear()
        self._until = 0.0
        self._stall = 0.0
        self._failures = 0
        self._previous_game_over = False
        self._alert_full = False
        self.state = EventState()

    def _rate(self, now: float, rp: float) -> float | None:
        """RP per second over the last second; samples keep flowing while paused."""
        self._samples.append((now, float(rp)))
        while self._samples and now - self._samples[0][0] > WINDOW_SECONDS:
            self._samples.popleft()
        if len(self._samples) < 2:
            return None
        first_t, first_rp = self._samples[0]
        span = now - first_t
        if span < 0.4:
            return None
        return max(0.0, (float(rp) - first_rp) / span)

    def _start(self, now: float, reason: str) -> None:
        self._until = now + float(self.settings["punish_seconds"])
        self.state.reason = reason
        self.state.punishing = True

    def tick(self, now: float, rp: float, game_over: bool, *, active: bool = True,
             alert: float = 0.0, rate_hint: float | None = None) -> EventState:
        settings = self.settings
        dt = 0.0 if self._last is None else _clamp(now - self._last, 0.0, 0.5)
        self._last = now

        # A game-over edge or a full NPC alert gauge both count as one failure.
        alert_full = bool(alert >= ALERT_FULL)
        counted = bool(game_over and not self._previous_game_over)
        if alert_full and not self._alert_full:
            counted = True
        if not alert_full and alert < ALERT_CLEAR:
            self._alert_full = False
        elif alert_full:
            self._alert_full = True
        if counted:
            self._failures += 1
            if settings["failure"] and self._failures > int(settings["failure_count"]):
                self._failures = 0
                self._start(now, "failure")
        self._previous_game_over = bool(game_over)

        rate = self._rate(now, rp)
        if rate_hint is not None:
            # The game exposes its own RP/s counter; trust it over our delta.
            rate = max(0.0, float(rate_hint))
        punishing = now < self._until
        if active and not punishing and settings["can_stop"] and rate is not None:
            if rate < float(settings["rp_rate"]):
                self._stall += dt
                if self._stall >= float(settings["rp_seconds"]):
                    self._stall = 0.0
                    self._start(now, "can-stop")
            else:
                self._stall = 0.0
        elif not active:
            self._stall = 0.0

        self.state.punishing = now < self._until
        self.state.remaining = max(0.0, self._until - now)
        self.state.rp_rate = rate
        self.state.rp_stall = self._stall
        self.state.failures = self._failures
        return self.state
