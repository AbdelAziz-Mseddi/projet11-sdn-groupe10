"""RSK-05 · The return to A follows the cost; 0.15 stays a recovery indicator.

Synthetic analytic windows through the real detector and risk/QoS service; see
``rsk05_traces.py``.  To be replayed with controller/routing once RTE-02 lands.
"""

import logging
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rsk05_traces as traces  # noqa: E402

R_STAR = (0.9 * 0.404 - 0.164) / 1.5  # return needs R(s2->s4) <= 0.1331


def setUpModule():
    logging.disable(logging.WARNING)


def tearDownModule():
    logging.disable(logging.NOTSET)


class Traces(unittest.TestCase):
    cache = {}

    def trace(self, profile, strategy):
        key = (profile, strategy)
        if key not in self.cache:
            self.cache[key] = traces.run_trace(profile, strategy)
        return self.cache[key]

    def test_return_follows_the_cost_not_0_15(self):
        for profile in ("F6", "F12", "I"):
            for strategy in ("RD15", "RD30", "RD60"):
                s = self.trace(profile, strategy)["summary"]
                with self.subTest(profile=profile, strategy=strategy):
                    self.assertIsNotNone(s["return_to_A_t"])
                    # Decision window and the one before: second favourable window.
                    self.assertLessEqual(s["R_at_return"], R_STAR + 1e-6)
                    self.assertLessEqual(s["R_one_window_before_return"], R_STAR + 1e-6)
                    gain = (s["J_B_at_return"] - s["J_A_at_return"]) / s["J_B_at_return"]
                    self.assertGreaterEqual(gain, 0.10 - 1e-9)
                    # 0.15 is crossed earlier and is not what triggers the return.
                    self.assertLess(s["score_below_0_15_t"], s["return_to_A_t"])

    def test_return_time_matches_the_analytic_half_life(self):
        for strategy, h in (("RD15", 15.0), ("RD30", 30.0), ("RD60", 60.0)):
            rows = self.trace("F6", strategy)["rows"]
            s = self.trace("F6", strategy)["summary"]
            r_last = next(r["R_s2_s4"] for r in rows if r["t"] == s["last_confirmed_alert_t"])
            crossing = s["last_confirmed_alert_t"] + h * math.log2(r_last / R_STAR)
            first_window = math.ceil(crossing / 2.0) * 2.0
            self.assertEqual(s["return_to_A_t"], first_window + 2.0, strategy)  # + 1 confirming window

    def test_h_variants_are_ordered(self):
        for profile in ("F6", "F12", "I"):
            t = [self.trace(profile, s)["summary"]["return_to_A_t"] for s in ("RD15", "RD30", "RD60")]
            self.assertLess(t[0], t[1])
            self.assertLess(t[1], t[2])

    def test_persistent_risk_never_returns_after_an_alert(self):
        for profile in ("F6", "F12", "I"):
            s = self.trace(profile, "R")["summary"]
            self.assertEqual(s["leave_A_t"] is not None, True)
            self.assertIsNone(s["return_to_A_t"])  # "pas de retour", not 300 s
            self.assertIsNone(s["score_below_0_15_t"])  # "non atteint", not a delay

    def test_q_follows_qos_only(self):
        f6 = self.trace("F6", "Q")["summary"]
        self.assertIsNone(f6["leave_A_t"])  # J_Q(A) = 0.364 < J_Q(B) = 0.404
        f12 = self.trace("F12", "Q")["summary"]
        self.assertEqual(f12["leave_reason"], "OPTIM_GAIN")
        self.assertGreater(f12["R_at_return"], 0.5)  # risk computed and logged, lambda = 0

    def test_benign_and_nominal_profiles_never_switch(self):
        for profile in ("N", "B"):
            for strategy in ("Q", "R", "RD30"):
                s = self.trace(profile, strategy)["summary"]
                self.assertEqual(s["switches_excluding_init"], 0, (profile, strategy))
                self.assertIsNone(s["first_confirmed_alert_t"])

    def test_cut_link_switches_immediately_and_returns_without_risk(self):
        for strategy in ("Q", "R", "RD30"):
            s = self.trace("D", strategy)["summary"]
            self.assertEqual(s["leave_reason"], "PHYS_FAILURE")
            self.assertEqual(s["leave_A_t"], 62.0)
            self.assertEqual(s["return_to_A_t"], 126.0)  # 2 valid windows, then 2 favourable ones
            self.assertIsNone(s["first_confirmed_alert_t"])


if __name__ == "__main__":
    unittest.main()
