"""RSK-04 · Real lab measurements reproduce the conventions of the examples.

Replays the collector files recorded in the Mininet/OVS lab (results/ctl-05,
results/ctl-02-03) through the real detector, RiskQosService and the router's
adapter.  See ``rsk04_real_data.py``.
"""

from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rsk04_real_data as real  # noqa: E402

RESULT = None


def setUpModule():
    global RESULT
    RESULT = real.verify()


class Contracts(unittest.TestCase):
    def test_every_real_record_is_accepted_and_every_output_follows_the_schema(self):
        for run in RESULT["contracts"]:
            with self.subTest(run=run["run_id"]):
                self.assertEqual(run["contract_errors"], 0)
                self.assertEqual(run["metric_rejections"], 0)
                self.assertEqual(run["risk_rejections"], 0)
                self.assertGreater(run["risk_snapshots_checked"], 0)
                self.assertEqual(run["risk_snapshot_schema_errors"], 0)

    def test_config_hash_is_the_lab_one_on_any_checkout(self):
        for run in RESULT["contracts"]:
            self.assertEqual(
                run["config_hash_match"],
                run["config_hash_records"] == run["config_hash_catalogue"],
                run,
            )
            self.assertTrue(run["config_hash_compatible"], run)

    def test_benign_runs_raise_no_alert_and_keep_a_known_zero_risk(self):
        for run in RESULT["contracts"]:
            self.assertEqual(run["confirmed_alerts"], 0)
            self.assertEqual(set(run["final_link_risk"].values()), {0.0})


class Ctl05(unittest.TestCase):
    def test_idle_costs_match_the_analytic_examples(self):
        idle = RESULT["ctl05_cut_and_freshness"]["idle_cost_vs_examples"]
        self.assertEqual(len(idle), 8)
        for arc, row in idle.items():
            with self.subTest(arc=arc):
                self.assertGreaterEqual(row["windows"], 10)
                self.assertTrue(row["within_tolerance"], row)

    def test_cut_link_is_down_not_missing_and_others_stay_usable(self):
        cut = RESULT["ctl05_cut_and_freshness"]["cut"]
        self.assertGreaterEqual(cut["windows"], 10)
        self.assertEqual(cut["l24_down_records"], cut["l24_records"])
        self.assertEqual(cut["other_arcs_usable"], cut["other_arcs_total"])
        self.assertTrue(cut["router_sees_l24_down"])
        self.assertTrue(cut["router_l24_cost_unknown"])
        self.assertEqual(cut["incomplete_arcs_during_cut"], [])
        self.assertFalse(cut["node_s2_stale_during_cut"])
        self.assertFalse(cut["node_s3_stale_during_cut"])
        self.assertEqual(cut["l24_risk_during_cut"], [0.0])  # frozen, not erased

    def test_restore_and_start_of_run(self):
        state = RESULT["ctl05_cut_and_freshness"]
        self.assertLess(state["l24_usable_again_t"], real.RESTORE_S + 4.5)
        start = state["start"]
        self.assertEqual(start["statuses"], ["INCOMPLETE"])
        self.assertFalse(start["any_cost_value"])  # unknown, never zero
        self.assertFalse(start["any_risk_value"])


class ServiceRemoval(unittest.TestCase):
    def test_the_service_does_not_penalise_itself(self):
        iperf = RESULT["iperf_service_removal"]
        self.assertGreater(iperf["service_arc_utilization_median"], 0.45)
        self.assertLess(iperf["service_arc_u_ext_median"], 0.01)
        self.assertEqual(iperf["service_arc_cost_status"], {"OK": 2 * iperf["steady_windows"]})

    def test_tolerance_keeps_jitter_and_rejects_the_stop_window(self):
        iperf = RESULT["iperf_service_removal"]
        self.assertLess(iperf["steady_state_max_excess"], 0.10)
        self.assertEqual(len(iperf["inconsistent_window_times"]), 1)
        self.assertGreater(iperf["inconsistent_window_times"][0], real.IPERF_STEADY[1])


class ConfigurationHashes(unittest.TestCase):
    @staticmethod
    def summary(record_hash, catalogue_hash):
        service = SimpleNamespace(metric_rejections=[], memory=SimpleNamespace(rejections=[], states={}))
        return real.contract_summary({
            "service": service,
            "records": [{"run_id": "test", "config_hash": record_hash}],
            "steps": [],
            "path": real.ROOT / "results" / "rsk-04" / "test.jsonl",
            "catalogue_hash": catalogue_hash,
            "schema_errors": 0,
        })

    def test_exact_hash_match_is_reported_separately_from_compatibility(self):
        summary = self.summary("sha256:cd731d891fcf6c09", "sha256:cd731d891fcf6c09")
        self.assertTrue(summary["config_hash_match"])
        self.assertTrue(summary["config_hash_compatible"])

    def test_only_the_known_migration_pair_is_historically_compatible(self):
        migrated = self.summary("sha256:cd731d891fcf6c09", "sha256:083f0d0cbb9c6c44")
        self.assertFalse(migrated["config_hash_match"])
        self.assertTrue(migrated["config_hash_compatible"])

        unrelated = self.summary("sha256:cd731d891fcf6c09", "sha256:0000000000000000")
        self.assertFalse(unrelated["config_hash_match"])
        self.assertFalse(unrelated["config_hash_compatible"])

        reverse = self.summary("sha256:083f0d0cbb9c6c44", "sha256:cd731d891fcf6c09")
        self.assertFalse(reverse["config_hash_match"])
        self.assertFalse(reverse["config_hash_compatible"])


if __name__ == "__main__":
    unittest.main()
