"""CTL-04 · MetricSnapshot: contract, empty window, replaced counter, silence, staleness.

All inputs are synthetic and stamped as such in ``run_id``.
"""

from pathlib import Path
import json
import unittest

from jsonschema import Draft202012Validator

from controller.collector.catalog import load_catalog
from controller.collector.counters import FlowSample, PortSample
from controller.collector.probes import ProbeTracker
from controller.collector.snapshot import SnapshotBuilder

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((ROOT / "contracts" / "MetricSnapshot.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)
ARC = "L12:s1>s2"


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog(ROOT / "config" / "topology.json")
        self.probes = ProbeTracker(arc_ids=tuple(a.arc_id for a in self.catalog.arcs), nonce=3)
        self.b = SnapshotBuilder(self.catalog, self.probes, run_id="synthetic-ctl04", t0=100.0)
        for dpid in (1, 2, 3, 4):
            self.b.switch_connected(dpid, True)

    def feed(self, t, tx_bytes, tx_packets, duration, flows=None):
        self.b.port_sample(ARC, PortSample(t, tx_bytes, tx_packets, duration))
        self.b.flow_samples(ARC, flows or {})

    def probe_ok(self, t_send):
        _, payload = self.probes.next_probe(ARC, t_send)
        self.probes.on_packet_in(payload, t_send + 0.0025, 0.0004, 0.0006)

    def snap(self, now):
        records = {r["direction"]: r for r in self.b.build(now)}
        for rec in records.values():
            VALIDATOR.validate(rec)
        return records["s1>s2"]

    def test_eight_records_follow_contract(self):
        records = self.b.build(102.0)
        self.assertEqual(len(records), 8)
        for rec in records:
            VALIDATOR.validate(rec)
            self.assertEqual(rec["config_hash"], self.catalog.config_hash)
        self.assertEqual(records[0]["entity_id"], "s1->s2")

    def test_valid_window(self):
        key = ("svc",)
        self.feed(100.25, 0, 0, 10.0, {key: FlowSample(key, 0, 0, 5.0)})
        for t in (100.5, 101.0, 101.5, 102.0):
            self.probe_ok(t - 1.0)
        self.feed(102.25, 500_000 + 4 * 64, 504, 12.0, {key: FlowSample(key, 250_000, 250, 7.0)})
        self.b.ledger.record(1, 2, 101.0, 64 * 4)  # the four probes, between the two samples
        rec = self.snap(102.3)
        self.assertTrue(rec["valid"], rec["quality_flags"])
        self.assertAlmostEqual(rec["data_bps"], 2_000_000.0)
        self.assertAlmostEqual(rec["flow_bps"], 1_000_000.0)
        self.assertAlmostEqual(rec["utilization"], 0.2)
        self.assertAlmostEqual(rec["delay_ms"], 2.0)
        self.assertEqual(rec["loss_ratio"], 0.0)
        self.assertEqual(rec["t_monotonic_s"], 2.3)

    def test_empty_replaced_and_silent_are_distinct(self):
        self.probe_ok(100.5)
        # empty window
        self.feed(100.0, 1000, 10, 10.0)
        self.feed(102.0, 1000, 10, 12.0)
        empty = self.snap(102.0)
        # replaced counter
        self.feed(104.0, 10, 1, 0.5)
        replaced = self.snap(104.0)
        # silence: no new reply for > 2 windows
        silent = self.snap(108.5)

        self.assertEqual((empty["data_bps"], empty["data_valid"]), (0.0, True))
        self.assertIn("empty_window", empty["quality_flags"])
        self.assertIsNone(replaced["data_bps"])
        self.assertFalse(replaced["data_valid"])
        self.assertIn("counter_replaced", replaced["quality_flags"])
        self.assertIsNone(silent["data_bps"])
        self.assertIn("stats_silent", silent["quality_flags"])
        self.assertNotIn("counter_replaced", silent["quality_flags"])

    def test_stale_between_one_and_two_windows(self):
        self.feed(100.0, 0, 0, 1.0)
        self.feed(102.0, 10, 1, 3.0)
        self.assertIn("stale", self.snap(105.5)["quality_flags"])

    def test_link_down_overrides_and_clears(self):
        self.feed(100.0, 0, 0, 1.0)
        self.feed(102.0, 10, 1, 3.0)
        self.b.port_status(2, 1, link_down=True)  # s2 port 1 is the L12 end on s2
        rec = self.snap(102.0)
        self.assertEqual(rec["quality_flags"], ["link_down"])
        self.assertFalse(rec["valid"])
        self.assertIsNone(rec["loss_ratio"])
        self.b.port_status(2, 1, link_down=False)
        self.assertNotIn("link_down", self.snap(102.0)["quality_flags"])

    def test_disconnected_switch(self):
        self.b.switch_connected(1, False)
        self.assertIn("switch_disconnected", self.snap(102.0)["quality_flags"])

    def test_unknown_flow_makes_data_invalid_not_zero(self):
        self.feed(100.0, 0, 0, 10.0)
        self.feed(102.0, 1000, 1, 12.0, {("svc",): FlowSample(("svc",), 900, 1, 40.0)})
        rec = self.snap(102.0)
        self.assertIsNone(rec["flow_bps"])
        self.assertFalse(rec["data_valid"])
        self.assertIn("flow_entry_unbaselined", rec["quality_flags"])


if __name__ == "__main__":
    unittest.main()
