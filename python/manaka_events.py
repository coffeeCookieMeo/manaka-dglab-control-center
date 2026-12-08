"""Event rules for the third-party build: 不刷RP就会死 and 失败惩罚.

Pure logic, no Qt and no device code. The control center ticks this once per
telemetry packet and uses the returned state both for output overrides and for
the in-game HUD. See docs/RELEASE_v1.1.1-thirdparty-1.0.md.

Two independent modes:

* 不刷RP就会死 (``can_stop``) -- while the RP gain rate stays below the
  threshold for long enough, a punishment fires.
* 失败惩罚 (``failure``) -- game over, a full NPC alert gauge, or returning to
  the private home (``Apart``) without enough RP earned during the trip
  each count one failure; reaching ``failure_count`` fires it and clears the count.

At home (``Apart`` only -- ``Residence`` is the 住宅区 neighbourhood outside and
``Suburbs`` is an unused legacy enum) the RP-or-die countdown is hidden and
cleared, and every punishment is suppressed except the home-return one, which
fires the moment the player walks back in.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

DEFAULTS = {
    "can_stop": False,
    "rp_rate": 0.1,          # RP per second below this counts as stalled
    "rp_seconds": 10.0,      # stalled time before the punishment fires
    "failure": False,
    "failure_count": 3,      # reaching this many failures fires the punishment
    "home_rp_check": True,   # compare trip earnings when returning to Residence
    "target_rp": 100.0,      # RP required for one outside trip (100-5000)
    "punish_seconds": 10.0,
    "wave": "official_pulsating",
    "strength": 60,
    "ovc_level": "high",
    "coyote": True,
    "ovc": True,
    "hud": True,
}

OVC_LEVELS = ("low", "medium", "high")
REASONS = {"can-stop": "can-stop", "failure": "failure", "home": "home"}

WINDOW_SECONDS = 1.0
# The game reports the maximum NPC "strangeness" as 0..1; treat a full gauge
# as a failure (the user cannot escape). 0.7 clears the edge latch.
ALERT_FULL = 0.98
ALERT_CLEAR = 0.7
# Only the private home pauses the rules; everything else is the field.
HOME_STAGES = {"apart", "apartment", "home"}


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def sanitize(raw) -> dict:
    """Merge user settings over the defaults and clamp every number."""
    data = dict(DEFAULTS)
    if isinstance(raw, dict):
        for key in DEFAULTS:
            if key in raw:
                data[key] = raw[key]
    for key in ("can_stop", "failure", "home_rp_check", "coyote", "ovc", "hud"):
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
        data["target_rp"] = int(round(_clamp(float(data["target_rp"]), 100.0, 5000.0)))
    except (TypeError, ValueError):
        data["target_rp"] = DEFAULTS["target_rp"]
    try:
        data["punish_seconds"] = int(_clamp(float(data["punish_seconds"]), 1.0, 300.0))
    except (TypeError, ValueError):
        data["punish_seconds"] = int(DEFAULTS["punish_seconds"])
    try:
        data["strength"] = int(_clamp(float(data["strength"]), 0.0, 200.0))
    except (TypeError, ValueError):
        data["strength"] = DEFAULTS["strength"]
    data["wave"] = str(data["wave"] or DEFAULTS["wave"])
    level = str(data["ovc_level"] or "").lower()
    data["ovc_level"] = level if level in OVC_LEVELS else DEFAULTS["ovc_level"]
    return data


def is_home_stage(stage) -> bool:
    """True only for the private home.

    ``Apart`` (公寓) is the player's own flat: the game documentation lists the
    stages that are really used as None / Apart / Convenience / FashionShop /
    Residence / ShoppingMall / StationFront / Park / Mansion, and ``Residence``
    is the 住宅区 neighbourhood outside, so it must never count as home.
    ``Suburbs`` is an unused legacy enum whose label is 住宅街.
    """
    name = str(stage or "").strip().casefold()
    if not name:
        return False
    return name in HOME_STAGES or name.endswith(" apart") or name.endswith("/apart")


@dataclass
class EventState:
    punishing: bool = False
    remaining: float = 0.0
    reason: str = ""
    rp_rate: float | None = None
    rp_stall: float = 0.0
    failures: int = 0
    at_home: bool = False
    outside: bool = False
    outside_earned: float = 0.0
    target_rp: float = 0.0
    home_rp_failed: bool = False
    last_trip_earned: float = 0.0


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
        self._outside = False
        self._earn_baseline: float | None = None
        self._home_earned: float | None = None
        self._trip_from_home = False
        self._outside_earned = 0.0
        self._last_trip_earned = 0.0

    def configure(self, raw) -> None:
        self.settings = sanitize(raw)

    def reset(self) -> None:
        self._samples.clear()
        self._until = 0.0
        self._stall = 0.0
        self._failures = 0
        self._previous_game_over = False
        self._alert_full = False
        self._outside = False
        self._earn_baseline = None
        self._home_earned = None
        self._trip_from_home = False
        self._outside_earned = 0.0
        self._last_trip_earned = 0.0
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
             alert: float = 0.0, rate_hint: float | None = None,
             stage: str = "", earn_rp: float | None = None) -> EventState:
        settings = self.settings
        dt = 0.0 if self._last is None else _clamp(now - self._last, 0.0, 0.5)
        self._last = now

        at_home = is_home_stage(stage)
        trip_active = bool(active and not at_home)

        # Inside the private home only the home-return punishment may run; every
        # other punishment is dropped and the RP-or-die countdown is cleared.
        if at_home and self._until > now and self.state.reason != "home":
            self._until = 0.0
            self.state.reason = ""

        # --- 失败惩罚: one outside trip, compared on the way back home -----
        quota_failed = False
        home_rp_failed = False
        if earn_rp is not None:
            earned = float(earn_rp)
            if at_home:
                # Remember where the next trip starts from: the value on the
                # last packet seen at home, not the first packet outside.
                self._home_earned = earned
            if trip_active:
                if not self._outside or self._earn_baseline is None:
                    self._outside = True
                    base = self._home_earned
                    # A trip only counts when we actually watched it start at
                    # home; after a control-center restart mid-trip the earned
                    # counter would look short and fake a failure.
                    self._trip_from_home = base is not None
                    self._earn_baseline = earned if base is None else float(base)
                    self._outside_earned = 0.0
                self._outside_earned = max(0.0, earned - float(self._earn_baseline))
            elif at_home and self._outside:
                self._outside = False
                base = self._earn_baseline if self._earn_baseline is not None else earned
                self._outside_earned = max(0.0, earned - base)
                self._last_trip_earned = self._outside_earned
                if (self._trip_from_home and settings["failure"] and settings["home_rp_check"]
                        and self._outside_earned < float(settings["target_rp"])):
                    quota_failed = True
                    home_rp_failed = True
                self._earn_baseline = earned
                self._trip_from_home = False

        # --- failure edges: game over, full alert gauge, home quota --------
        alert_full = bool(alert >= ALERT_FULL)
        counted = bool(game_over and not self._previous_game_over)
        if alert_full and not self._alert_full:
            counted = True
        if not alert_full and alert < ALERT_CLEAR:
            self._alert_full = False
        elif alert_full:
            self._alert_full = True
        self._previous_game_over = bool(game_over)

        counted = bool(counted and trip_active and settings["failure"])
        threshold = max(1, int(settings["failure_count"]))
        if counted:
            self._failures += 1
        if quota_failed:
            self._failures += 1

        if quota_failed:
            # Walking back in short of the quota is punished on the spot, so the
            # counter goes back to zero at the same moment the shock starts.
            self._failures = 0
            if settings["failure"] and now >= self._until:
                self._start(now, "home")
        elif counted and self._failures >= threshold:
            # Reaching the threshold triggers the punishment and clears the
            # counter, whether or not another punishment is still running.
            self._failures = 0
            if now >= self._until:
                self._start(now, "failure")

        # --- 不刷RP就会死 ---------------------------------------------------
        rate = self._rate(now, rp)
        if rate_hint is not None:
            # The game exposes its own RP/s counter; trust it over our delta.
            rate = max(0.0, float(rate_hint))
        if at_home:
            # No countdown at home: cleared, and it restarts when leaving.
            self._stall = 0.0
        elif trip_active:
            punishing = now < self._until
            if not punishing and settings["can_stop"] and rate is not None:
                if rate < float(settings["rp_rate"]):
                    self._stall += dt
                    if self._stall >= float(settings["rp_seconds"]):
                        self._stall = 0.0
                        self._start(now, "can-stop")
                else:
                    self._stall = 0.0
        # else: the game is paused (menu / cut); keep the progress it had.

        if self._until and now >= self._until:
            self._until = 0.0
            self.state.reason = ""

        punishing = now < self._until
        self.state.punishing = punishing
        self.state.remaining = max(0.0, self._until - now) if punishing else 0.0
        self.state.rp_rate = rate
        self.state.rp_stall = self._stall
        self.state.failures = self._failures
        self.state.at_home = at_home
        self.state.outside = self._outside
        self.state.outside_earned = self._outside_earned
        self.state.target_rp = float(settings["target_rp"])
        self.state.home_rp_failed = home_rp_failed
        self.state.last_trip_earned = self._last_trip_earned
        return self.state


def event_hud_packet(sequence: int, settings, state, visible: bool) -> str:
    """Build the MANAKA_EVENT_V1 datagram for the in-game event strip.

    Layout (``|`` separated)::

        MANAKA_EVENT_V1|seq|visible|punishing|seconds|aTitle|aValue|aMeta|
                        bTitle|bValue|bMeta|nextSeconds|urgent|END

    Box A is 不刷RP就会死 and only carries a rate/threshold/next line; box B is
    失败惩罚 and carries the failure count plus the trip RP quota. A block with
    an empty value is hidden by the game side, and the remaining box then fills
    the whole strip.
    """
    punishing = bool(state.punishing)
    reason = str(state.reason or "")
    seconds = int(round(state.remaining)) if punishing else 0
    at_home = bool(state.at_home)
    next_seconds = -1.0
    urgent = 0
    title_a = value_a = meta_a = ""
    title_b = value_b = meta_b = ""

    if settings["can_stop"]:
        title_a = "不刷RP就会死"
        if at_home:
            value_a = "在自宅"
            meta_a = "不计时"
        elif punishing and reason == "can-stop":
            value_a = f"{seconds}秒"
            meta_a = "惩罚中"
            urgent = 1 if seconds <= 10 else 0
        else:
            rate = "--" if state.rp_rate is None else f"{state.rp_rate:.2f}"
            left = max(0.0, float(settings["rp_seconds"]) - float(state.rp_stall))
            value_a = f"{rate} RP/s"
            meta_a = f"阈值 {float(settings['rp_rate']):.2f} · 距触发 {int(round(left))}秒"
            if punishing:
                meta_a += " · 惩罚中"
            else:
                next_seconds = left
                urgent = 1 if left <= 10 else 0

    if settings["failure"]:
        title_b = "失败惩罚"
        value_b = f"{state.failures}/{int(settings['failure_count'])}"
        home_check = bool(settings["home_rp_check"])
        target = float(settings["target_rp"])
        if punishing:
            # 失败惩罚 has no countdown of its own; only the RP-or-die box ever
            # shows one. The failure box just reports the state and the trip.
            meta_b = "惩罚中"
            if home_check and state.last_trip_earned:
                meta_b += f" · 回家 {state.last_trip_earned:.1f}/{target:.0f}"
        elif home_check:
            if at_home:
                meta_b = (f"回家 {state.last_trip_earned:.1f}/{target:.0f}"
                          if state.last_trip_earned else f"等外出 · 目标 {target:.0f}")
            elif state.outside:
                meta_b = f"本次 {state.outside_earned:.1f}/{target:.0f}"
            else:
                meta_b = f"目标 {target:.0f}"
        else:
            remaining = max(1, int(settings["failure_count"]) - int(state.failures))
            meta_b = f"再失败 {remaining} 次触发"

    return (f"MANAKA_EVENT_V1|{int(sequence)}|{1 if visible else 0}|"
            f"{1 if punishing else 0}|{seconds}|{title_a}|{value_a}|{meta_a}|"
            f"{title_b}|{value_b}|{meta_b}|{next_seconds:.1f}|{urgent}|END")
