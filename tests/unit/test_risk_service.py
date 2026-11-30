"""RSK-04 · Adapters: collector and detector records -> QoS cost, risk, freshness.

The detector part uses the real ``controller.detector.DetectionService``.  The
collector part uses ``controller.collector.snapshot`` (CTL-04) when it is
present on the branch; otherwise records follow its exact output format.
All inputs are synthetic and stamped as such in ``run_id``.
"""

from pathlib import Path
import importlib.util
import json
import tempfile
import unittest

from jsonschema import Draft202012Validator

from controller.detector import DetectionService
from controller.qos import load_topology
from controller.risk import ContractError, RiskQosService
from controller.risk.replay import main as replay_main, replay

ROOT = Path(__file__).resolve().parents[2]
RISK = Draft202012Validator(json.loads((ROOT / "contracts" / "RiskSnapshot.schema.json").read_text(encoding="utf-8")))
METRIC = Draft202012Validator(json.loads((ROOT / "contracts" / "MetricSnapshot.schema.json").read_text(encoding="utf-8")))
ANOMALY = Draft202012Validator(json.loads((ROOT / "contracts" / "AnomalySnapshot.schema.json").read_text(encoding="utf-8")))
CFG = load_topology()[1]
RUN = "synthetic-rsk04"
LINK = {"s1->s2": "L12", "s2->s1": "L12", "s2->s4": "L24", "s4->s2": "L24",
        "s1->s3": "L13", "s3->s1": "L13", "s3->s4": "L34", "s4->s3": "L34"}
DELAY = {"L12": 2.0, "L24": 2.0, "L13": 5.0, "L34": 5.0}


def metric(entity, t, *, data_bps=1_000_000.0, flow_bps=None, pps=100.0, delay=None, loss=0.0,
           data_valid=True, qos_valid=True, flags=(), run=RUN):
    """A record in the exact format of controller/collector/snapshot.py (CTL-04).

    By default all the data on the arc is the service itself (no external load)."""
    flow_bps = data_bps if flow_bps is None else flow_bps
    link = LINK[entity]
    src, dst = entity.split("->")
    rec = {
        "schema_version": "collective-1.1", "run_id": run, "config_hash": CFG,
        "entity_id": entity, "link_id": link, "direction": f"{src}>{dst}",
        "t_monotonic_s": t, "window_s": 2.0,
        "data_bps": data_bps if data_valid else None,
        "data_pps": pps if data_valid else None,
        "mean_packet_bytes": (data_bps / 8 / pps if pps else None) if data_valid else None,
        "flow_bps": flow_bps if data_valid else None,
        "delay_ms": (DELAY[link] if delay is None else delay) if qos_valid else None,
        "utilization": min(data_bps / 10e6, 1.0) if data_valid else None,
        "loss_ratio": loss if qos_valid else None,
        "data_valid": data_valid, "qos_valid": qos_valid, "valid": data_valid and qos_valid,
        "quality_flags": sorted(flags),
    }
    METRIC.validate(rec)
    return rec


def window(t, **special):
    return [metric(e, t, **special.get(e, {})) for e in LINK]


class Adapters(unittest.TestCase):
    def setUp(self):
        self.svc = RiskQosService("RD30", run_id=RUN, config_hash=CFG)
        self.detector = DetectionService()

    def feed(self, t, **special):
        for rec in window(t, **special):
            self.svc.on_metric(rec, t)
            batch = self.detector.process(rec, t)
            ANOMALY.validate(batch.active)
            self.svc.on_anomaly(batch.active, t)
            if batch.observation is not None:
                self.assertIsNone(self.svc.on_anomaly(batch.observation, t))
        return self.svc.tick(t)

    def test_nominal_costs_match_the_report(self):
        view = self.feed(2.0)
        q = view.qos_costs()
        self.assertEqual((q["s1->s2"], q["s2->s4"], q["s1->s3"], q["s3->s4"]), (0.041, 0.041, 0.101, 0.101))
        self.assertEqual(view.risk.risks()["s2->s4"], 0.0)
        self.assertEqual(view.weights()["s2->s4"], 0.041)
        self.assertEqual(view.incomplete_arcs(), [])
        for rec in view.risk.records():
            RISK.validate(rec)

    def test_service_rate_is_removed_from_the_load(self):
        view = self.feed(2.0, **{"s2->s4": {"data_bps": 7e6, "flow_bps": 1e6, "delay": 3.0}})
        self.assertEqual(view.qos_costs()["s2->s4"], 0.241)  # F6 of the report

    def test_real_detector_alert_reaches_the_memory_and_the_node(self):
        flood = {"s2->s4": {"data_bps": 3_000_000.0, "pps": 5000.0}}  # 75-byte packets
        self.feed(2.0, **flood)
        view = self.feed(4.0, **flood)  # second window > 0.6 confirms
        self.assertEqual(view.risk.links["s2->s4"]["risk"], 1.0)
        self.assertEqual(view.risk.nodes["node:s2"]["risk"], 1.0)
        self.assertEqual(view.risk.arc_risk("s1->s2"), 1.0)
        self.assertEqual(view.risk.arc_risk("s2->s1"), 0.0)
        self.assertEqual(view.weights()["s2->s4"], round(0.041 + 0.5 * 1.0, 6))
        self.assertEqual(self.svc.observations_ignored, 0)  # no Isolation Forest configured

    def test_freshness_and_cut_link(self):
        self.feed(2.0)
        view = self.svc.tick(8.5)  # 6.5 s without any record
        self.assertTrue(all(r["stale"] for r in view.qos.values()))
        self.assertEqual(len(view.incomplete_arcs()), 8)
        view = self.feed(10.0, **{
            "s2->s4": {"data_valid": False, "qos_valid": False, "flags": ("link_down",)},
            "s4->s2": {"data_valid": False, "qos_valid": False, "flags": ("link_down",)},
        })
        self.assertEqual(sorted(view.down_arcs()), ["s2->s4", "s4->s2"])
        self.assertNotIn("s2->s4", view.incomplete_arcs())  # DOWN is not "missing"
        self.assertIsNone(view.weights()["s2->s4"])
        self.assertFalse(view.risk.nodes["node:s3"]["stale"])

    def test_missing_quality_is_incomplete_not_zero(self):
        view = self.feed(2.0, **{"s1->s3": {"qos_valid": False, "flags": ("probes_all_lost",)}})
        self.assertIsNone(view.qos_costs()["s1->s3"])
        self.assertIn("s1->s3", view.incomplete_arcs())
        self.assertEqual(view.qos["s1->s3"]["status"], "INCOMPLETE")

    def test_contract_errors_and_rejections(self):
        with self.assertRaises(ContractError):
            self.svc.on_metric(metric("s1->s2", 2.0, run="other-run"), 2.0)
        with self.assertRaises(ContractError):
            self.svc.on_metric({**metric("s1->s2", 2.0), "link_id": "L13"}, 2.0)
        with self.assertRaises(ContractError):
            self.svc.on_metric({**metric("s1->s2", 2.0), "utilization": 1.5}, 2.0)
        self.svc.on_metric(metric("s1->s2", 4.0), 4.0)
        self.svc.on_metric(metric("s1->s2", 4.0, delay=19.0), 4.0)
        self.assertEqual(self.svc.tick(4.0).qos_costs()["s1->s2"], 0.041)
        self.assertEqual(self.svc.metric_rejections[0].reason, "duplicate")

    def test_strategy_and_active_detector_must_agree(self):
        ml = RiskQosService("RDML30", run_id=RUN, config_hash=CFG)
        batch = self.detector.process(metric("s1->s2", 2.0), 2.0)
        with self.assertRaises(ContractError):
            ml.on_anomaly(batch.active, 2.0)  # threshold is active, RDML30 expects iforest

    def test_q_ignores_risk_even_when_unknown(self):
        q = RiskQosService("Q", run_id=RUN, config_hash=CFG)
        for rec in window(2.0):
            q.on_metric(rec, 2.0)
        view = q.tick(2.0)  # no anomaly at all
        self.assertEqual(view.weights()["s2->s4"], 0.041)
        self.assertEqual(view.incomplete_arcs(), [])


class Replay(unittest.TestCase):
    def test_replay_of_recorded_files(self):
        detector = DetectionService()
        metrics, anomalies = [], []
        for t in range(2, 42, 2):
            flood = {"s2->s4": {"data_bps": 3e6, "pps": 5000.0}} if 10 <= t <= 20 else {}
            for rec in window(float(t), **flood):
                if t == 30 and rec["entity_id"] == "s2->s4":
                    continue  # one missing window
                metrics.append(rec)
                anomalies.append(detector.process(rec, float(t)).active)
        out, summary = replay(metrics, anomalies, strategy="RD30")
        self.assertEqual(summary["contract_errors"], [])
        self.assertTrue(summary["risk_snapshots_schema_checked"])
        self.assertEqual(summary["risk_snapshot_schema_errors"], 0)
        self.assertEqual(summary["ticks"], 20)
        self.assertLess(summary["final_link_risk"]["s2->s4"], 1.0)
        self.assertGreater(summary["final_link_risk"]["s2->s4"], 0.5)

        with tempfile.TemporaryDirectory() as tmp:
            mpath, apath, opath = (Path(tmp) / n for n in ("m.jsonl", "a.jsonl", "o.jsonl"))
            mpath.write_text("\n".join(json.dumps(r) for r in metrics), encoding="utf-8")
            apath.write_text("\n".join(json.dumps(r) for r in anomalies), encoding="utf-8")
            import contextlib, io
            with contextlib.redirect_stdout(io.StringIO()):
                code = replay_main(["--metrics", str(mpath), "--anomalies", str(apath), "--out", str(opath)])
            self.assertEqual(code, 0)
            self.assertGreater(len(opath.read_text(encoding="utf-8").splitlines()), 100)


@unittest.skipUnless(
    importlib.util.find_spec("controller.collector.snapshot") is not None,
    "CTL-04 (controller/collector/snapshot.py) not merged on this branch",
)
class CollectorChain(unittest.TestCase):
    """CTL-04 SnapshotBuilder -> DET-03 DetectionService -> RSK-04 service."""

    def test_builder_output_is_accepted(self):
        from controller.collector.catalog import load_catalog
        from controller.collector.counters import FlowSample, PortSample
        from controller.collector.probes import ProbeTracker
        from controller.collector.snapshot import SnapshotBuilder

        catalog = load_catalog(ROOT / "config" / "topology.json")
        probes = ProbeTracker(arc_ids=tuple(a.arc_id for a in catalog.arcs), nonce=3)
        builder = SnapshotBuilder(catalog, probes, run_id=RUN, t0=100.0)
        for dpid in (1, 2, 3, 4):
            builder.switch_connected(dpid, True)
        key = ("svc",)
        for arc in catalog.arcs:
            builder.port_sample(arc.arc_id, PortSample(100.25, 0, 0, 10.0))
            builder.flow_samples(arc.arc_id, {key: FlowSample(key, 0, 0, 5.0)})
        for arc in catalog.arcs:
            for t in (100.5, 101.0, 101.5, 102.0):
                _, payload = probes.next_probe(arc.arc_id, t - 1.0)
                probes.on_packet_in(payload, t - 1.0 + 0.0025, 0.0004, 0.0006)
            builder.port_sample(arc.arc_id, PortSample(102.25, 500_000, 500, 12.0))
            builder.flow_samples(arc.arc_id, {key: FlowSample(key, 250_000, 250, 7.0)})
        records = builder.build(102.3)
        svc = RiskQosService("RD30", run_id=RUN, config_hash=catalog.config_hash)
        detector = DetectionService()
        for rec in records:
            METRIC.validate(rec)
            svc.on_metric(rec, rec["t_monotonic_s"])
            svc.on_anomaly(detector.process(rec, rec["t_monotonic_s"]).active, rec["t_monotonic_s"])
        view = svc.tick(records[0]["t_monotonic_s"])
        self.assertEqual(view.incomplete_arcs(), [])
        # 2 Mbit/s of data, 1 Mbit/s of service, ~2 ms of corrected probe delay.
        self.assertAlmostEqual(view.qos_costs()["s1->s2"], 0.001 + 0.4 * 0.1 + 0.3 * 0.1, places=3)
        for rec in view.risk.records():
            RISK.validate(rec)


if __name__ == "__main__":
    unittest.main()
