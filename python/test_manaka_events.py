import unittest

from manaka_events import DEFAULTS, EventEngine, sanitize


class SanitizeTests(unittest.TestCase):
    def test_defaults_and_bounds(self):
        clean = sanitize({"rp_rate": -5, "rp_seconds": 0, "strength": 999, "ovc_level": "nope",
                          "failure_count": 0, "punish_seconds": 1000})
        self.assertEqual(clean["rp_rate"], 0.0)
        self.assertEqual(clean["rp_seconds"], 1)
        self.assertEqual(clean["strength"], 200)
        self.assertEqual(clean["ovc_level"], DEFAULTS["ovc_level"])
        self.assertEqual(clean["failure_count"], 1)
        self.assertEqual(clean["punish_seconds"], 300)

    def test_unknown_payload_falls_back_to_defaults(self):
        self.assertEqual(sanitize(None), DEFAULTS)


class CanStopTests(unittest.TestCase):
    def engine(self, **overrides):
        settings = {**DEFAULTS, "can_stop": True, "rp_rate": 5.0, "rp_seconds": 3, "punish_seconds": 10}
        settings.update(overrides)
        return EventEngine(settings)

    def test_stall_accumulates_until_it_fires(self):
        engine = self.engine()
        now = 0.0
        # Flat RP: 1 RP per second, below the 5 RP/s threshold.
        for _ in range(80):
            now += 0.1
            state = engine.tick(now, rp=now * 1.0, game_over=False)
            if state.punishing:
                break
        self.assertTrue(state.punishing)
        self.assertEqual(state.reason, "can-stop")
        self.assertAlmostEqual(state.remaining, 10.0, delta=0.2)

    def test_healthy_rate_keeps_the_timer_at_zero(self):
        engine = self.engine()
        now = 0.0
        for _ in range(50):
            now += 0.1
            state = engine.tick(now, rp=now * 40.0, game_over=False)
        self.assertFalse(state.punishing)
        self.assertGreaterEqual(state.rp_rate, 5.0)
        self.assertEqual(state.rp_stall, 0.0)

    def test_rate_needs_a_window_before_it_counts(self):
        engine = self.engine()
        state = engine.tick(0.1, rp=0.0, game_over=False)
        self.assertIsNone(state.rp_rate)
        self.assertEqual(state.rp_stall, 0.0)

    def test_game_reported_rate_overrides_the_rp_delta(self):
        engine = self.engine(rp_rate=0.5, rp_seconds=30)
        now = 0.0
        for _ in range(10):
            now += 0.1
            state = engine.tick(now, rp=100.0, game_over=False, rate_hint=0.3)
        self.assertAlmostEqual(state.rp_rate, 0.3)
        self.assertGreater(state.rp_stall, 0.0)   # 0.3 < 0.5 -> it is stalled

    def test_punishment_expires(self):
        engine = self.engine(rp_seconds=1, punish_seconds=2)
        now = 0.0
        for _ in range(40):
            now += 0.1
            state = engine.tick(now, rp=0.0, game_over=False)
            if state.punishing:
                break
        self.assertTrue(state.punishing)
        now += 2.1
        state = engine.tick(now, rp=0.0, game_over=False)
        self.assertFalse(state.punishing)
        self.assertEqual(state.remaining, 0.0)

    def test_disabled_rule_never_fires(self):
        engine = self.engine(can_stop=False)
        now = 0.0
        for _ in range(200):
            now += 0.1
            state = engine.tick(now, rp=0.0, game_over=False)
        self.assertFalse(state.punishing)


class FailureTests(unittest.TestCase):
    def test_failure_threshold_needs_more_than_the_value(self):
        engine = EventEngine({**DEFAULTS, "failure": True, "failure_count": 3, "punish_seconds": 5})
        now = 0.0
        for _ in range(3):
            now += 1.0
            state = engine.tick(now, rp=0, game_over=True)
            now += 1.0
            state = engine.tick(now, rp=0, game_over=False)
        self.assertFalse(state.punishing)
        self.assertEqual(state.failures, 3)
        now += 1.0
        state = engine.tick(now, rp=0, game_over=True)
        self.assertTrue(state.punishing)
        self.assertEqual(state.reason, "failure")
        self.assertEqual(state.failures, 0)

    def test_holding_game_over_does_not_recount(self):
        engine = EventEngine({**DEFAULTS, "failure": True, "failure_count": 1})
        now = 0.0
        for _ in range(10):
            now += 0.1
            engine.tick(now, rp=0, game_over=True)
        self.assertEqual(engine.state.failures, 1)

    def test_full_npc_alert_counts_as_a_failure(self):
        engine = EventEngine({**DEFAULTS, "failure": True, "failure_count": 1, "punish_seconds": 5})
        now = 0.0
        for _ in range(6):
            now += 0.5
            engine.tick(now, rp=0, game_over=False, alert=0.2)
        self.assertEqual(engine.state.failures, 0)
        # Gauge fills up once: one failure.
        for _ in range(4):
            now += 0.5
            engine.tick(now, rp=0, game_over=False, alert=1.0)
        self.assertEqual(engine.state.failures, 1)
        self.assertFalse(engine.state.punishing)
        # It has to drop below the clear threshold and fill again to recount.
        now += 0.5
        engine.tick(now, rp=0, game_over=False, alert=0.1)
        now += 0.5
        state = engine.tick(now, rp=0, game_over=False, alert=1.0)
        self.assertTrue(state.punishing)
        self.assertEqual(state.reason, "failure")

    def test_rate_still_reports_while_paused(self):
        engine = EventEngine({**DEFAULTS, "can_stop": True})
        now = 0.0
        for _ in range(12):
            now += 0.1
            state = engine.tick(now, rp=0.0, game_over=False, active=False)
        self.assertIsNotNone(state.rp_rate)
        self.assertEqual(state.rp_stall, 0.0)


if __name__ == "__main__":
    unittest.main()
