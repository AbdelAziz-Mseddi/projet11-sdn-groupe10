"""INT-03 offline prevalidation: the checks of every scenario must hold.

Synthetic inputs, real detector / risk / routing code, simulated Flow Manager.
See ``int03_offline.py``.  This is not a network measurement.
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for path in (HERE.parents[1], HERE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import int03_offline as int03  # noqa: E402


class Int03OfflineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runs = {name: int03.run_scenario(name) for name in int03.SCENARIOS}

    def reasons(self, name: str) -> list[tuple[float, str, str]]:
        return [(d["t"], d["reason"], d["to"]) for d in self.runs[name]["summary"]["decisions"]]

    def test_all_checks_pass(self) -> None:
        for name, run in self.runs.items():
            with self.subTest(scenario=name):
                failed = [check for check, ok in run["checks"].items() if not ok]
                self.assertEqual(failed, [])

    def test_qos_switch_and_return_under_f12(self) -> None:
        self.assertEqual(
            self.reasons("F12-Q"),
            [(2.0, "INIT", "A"), (64.0, "OPTIM_GAIN", "B"), (124.0, "OPTIM_GAIN", "A")],
        )

    def test_l24_cut_switches_immediately(self) -> None:
        reasons = self.reasons("D-Q")
        self.assertEqual(reasons[1], (60.0, "PHYS_FAILURE", "B"))
        self.assertEqual(reasons[2][1:], ("OPTIM_GAIN", "A"))
        self.assertGreaterEqual(reasons[2][0], 124.0)  # two windows of readmission first

    def test_intermittent_profile_stays_stable(self) -> None:
        self.assertEqual(self.runs["I-RD30"]["summary"]["installed_switches_excluding_init"], 2)

    def test_failed_install_is_reconciled_and_retried(self) -> None:
        statuses = [r["status"] for r in self.runs["F12-Q-echec"]["install_results"]]
        self.assertIn("ROLLED_BACK", statuses)
        self.assertEqual(self.runs["F12-Q-echec"]["summary"]["final_branch"], "A")

    def test_silent_flow_manager_leads_to_recovery(self) -> None:
        reasons = [r for _, r, _ in self.reasons("F12-Q-silence")]
        self.assertIn("RECOVERY", reasons)

    def test_lying_flow_manager_is_detected(self) -> None:
        """A SUCCESS that does not move the traffic must fail the checks."""

        original = int03.SimulatedFlowManager.apply

        def lying(fm, decision, now):
            result = original(fm, decision, now)
            if decision["reason"] == "OPTIM_GAIN":
                fm.active_branch = "A"
            return result

        int03.SimulatedFlowManager.apply = lying
        try:
            run = int03.run_scenario("F12-Q")
        finally:
            int03.SimulatedFlowManager.apply = original
        self.assertFalse(run["checks"]["traffic_follows_confirmed_installs"])


if __name__ == "__main__":
    unittest.main()
