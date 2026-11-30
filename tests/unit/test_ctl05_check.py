"""CTL-05 · ctl05_check.py on synthetic traces (complete and truncated)."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integration"))

from ctl05_check import evaluate, main, monitored_entities, times_from_events  # noqa: E402

ENTITIES = monitored_entities()
L24 = {e for e, link in ENTITIES.items() if link == "L24"}


def trace(cut=(20, 40), end=60, drop=(), cut_flag=True, others_valid=True, recover=True):
    """One record per arc every 2 s; ``drop`` removes entities from the whole trace."""

    records = []
    for t in range(2, end + 1, 2):
        for entity, link in ENTITIES.items():
            if entity in drop:
                continue
            in_cut = cut[0] < t <= cut[1] + 2
            if link == "L24" and in_cut and cut_flag:
                valid, flags = False, ["link_down"]
            elif link == "L24" and t > cut[1] + 2 and not recover:
                valid, flags = False, ["link_down"]
            elif link != "L24" and in_cut and not others_valid:
                valid, flags = False, ["stats_silent"]
            else:
                valid, flags = True, []
            records.append({"t_monotonic_s": float(t), "entity_id": entity, "link_id": link,
                            "valid": valid, "quality_flags": flags})
    return records


class EvaluateTest(unittest.TestCase):
    def test_complete_trace_is_expected_failure(self):
        s = evaluate(trace(), 20.0, 40.0)
        self.assertEqual(s["verdict"], "expected_failure", s)
        self.assertEqual(s["cut_link_directions"], sorted(L24))
        self.assertEqual(s["other_arcs"], 6)

    def test_truncated_trace_is_rejected(self):
        # Abdelaziz's case: only s2->s4 for L24 and a single witness arc
        keep = {"s2->s4", "s1->s2"}
        s = evaluate(trace(drop=set(ENTITIES) - keep), 20.0, 40.0)
        self.assertEqual(s["verdict"], "insufficient_trace", s)

    def test_missing_entire_window_is_rejected(self):
        records = [record for record in trace() if record["t_monotonic_s"] != 32]
        summary = evaluate(records, 20.0, 40.0)
        self.assertEqual(summary["verdict"], "insufficient_trace")
        self.assertEqual(summary["publication_gaps_in_cut"], [[30.0, 34.0]])

    def test_cli_rejects_events_from_another_run(self):
        records = [{"run_id": "metrics-run", "config_hash": "same"}]
        events = [{"run_id": "events-run", "config_hash": "same"}]
        with patch("ctl05_check.load", side_effect=[records, events]):
            with patch("sys.stderr") as stderr, self.assertRaises(SystemExit) as error:
                main(["metrics.jsonl", "--events", "events.jsonl"])
        self.assertEqual(error.exception.code, 2)
        self.assertIn("different runs", str(stderr.write.call_args_list))

    def test_missing_one_l24_direction_is_rejected(self):
        s = evaluate(trace(drop={"s4->s2"}), 20.0, 40.0)
        self.assertEqual(s["verdict"], "insufficient_trace", s)

    def test_missing_one_witness_arc_is_rejected(self):
        s = evaluate(trace(drop={"s3->s4"}), 20.0, 40.0)
        self.assertEqual(s["verdict"], "insufficient_trace", s)

    def test_global_failure_unflagged_and_not_recovered(self):
        self.assertEqual(evaluate(trace(others_valid=False), 20.0, 40.0)["verdict"], "global_collection_failure")
        self.assertEqual(evaluate(trace(cut_flag=False), 20.0, 40.0)["verdict"], "failure_not_seen")
        self.assertEqual(evaluate(trace(recover=False), 20.0, 40.0)["verdict"], "not_recovered")

    def test_restore_not_observed_long_enough(self):
        self.assertEqual(evaluate(trace(end=44), 20.0, 40.0)["verdict"], "insufficient_trace")


class EventsTest(unittest.TestCase):
    def test_times_from_port_events(self):
        events = [
            {"event": "port_status", "t_monotonic_s": 5.0, "down": False, "arcs": ["L12:s1>s2"]},
            {"event": "port_status", "t_monotonic_s": 20.1, "down": True, "arcs": ["L24:s2>s4", "L24:s4>s2"]},
            {"event": "port_status", "t_monotonic_s": 20.2, "down": True, "arcs": ["L24:s2>s4", "L24:s4>s2"]},
            {"event": "port_status", "t_monotonic_s": 40.3, "down": False, "arcs": ["L24:s2>s4", "L24:s4>s2"]},
        ]
        self.assertEqual(times_from_events(events), (20.1, 40.3))

    def test_ovs_up_then_down_pairs_are_not_a_restore(self):
        # Pattern recorded on the real lab (run ctl05-reel-01) for `link s2 s4 down`
        arcs = ["L24:s2>s4", "L24:s4>s2"]
        ev = lambda t, sw, port, down: {"event": "port_status", "t_monotonic_s": t, "switch": sw,  # noqa: E731
                                         "port_no": port, "down": down, "arcs": arcs}
        events = [ev(41.2923, "s4", 1, False), ev(41.2929, "s4", 1, True),
                  ev(41.2931, "s2", 2, False), ev(41.2932, "s2", 2, True),
                  ev(66.1199, "s4", 1, False), ev(66.1202, "s2", 2, False),
                  ev(90.3542, "s4", 1, True)]
        self.assertEqual(times_from_events(events), (41.2929, 66.1202))

    def test_missing_restore_is_an_error(self):
        with self.assertRaises(ValueError):
            times_from_events([{"event": "port_status", "t_monotonic_s": 1.0, "down": True, "arcs": ["L24:s2>s4"]}])


if __name__ == "__main__":
    unittest.main()
