"""Preparation tests for the FM-05 pure controller loop."""

from __future__ import annotations

from pathlib import Path
import unittest

from controller.detector import DetectionService
from controller.integration import ControllerLoop
from controller.qos import load_topology
from controller.risk import RiskQosService
from controller.routing import RoutingConfig, RoutingEngine, build_branches


ROOT = Path(__file__).resolve().parents[1]
TOPOLOGY, CONFIG_HASH = load_topology(ROOT / "config" / "topology.json")
RUN_ID = "test-fm05"
LINKS = {
    "s1->s2": "L12", "s2->s1": "L12", "s2->s4": "L24", "s4->s2": "L24",
    "s1->s3": "L13", "s3->s1": "L13", "s3->s4": "L34", "s4->s3": "L34",
}
DELAYS = {"L12": 2.0, "L24": 2.0, "L13": 5.0, "L34": 5.0}


def metrics(t: float, down: set[str] | None = None) -> list[dict]:
    down = down or set()
    records = []
    for entity, link_id in LINKS.items():
        src, dst = entity.split("->")
        cut = entity in down
        records.append({
            "schema_version": "collective-1.1", "run_id": RUN_ID, "config_hash": CONFIG_HASH,
            "entity_id": entity, "link_id": link_id, "direction": f"{src}>{dst}",
            "t_monotonic_s": t, "window_s": 2.0,
            "data_bps": None if cut else 1_000_000.0,
            "data_pps": None if cut else 100.0,
            "mean_packet_bytes": None if cut else 1250.0,
            "flow_bps": None if cut else 1_000_000.0,
            "delay_ms": None if cut else DELAYS[link_id],
            "utilization": None if cut else 0.1,
            "loss_ratio": None if cut else 0.0,
            "data_valid": not cut, "qos_valid": not cut, "valid": not cut,
            "quality_flags": ["link_down"] if cut else [],
        })
    return records


def success(decision: dict) -> dict:
    return {
        "schema_version": "collective-1.1", "run_id": RUN_ID, "config_hash": CONFIG_HASH,
        "flow_id": "h1-h2", "generation": decision["generation"], "status": "SUCCESS",
        "start_time": decision["decision_time"], "end_time": decision["decision_time"] + 0.1,
        "active_generation": decision["generation"], "active_paths": decision["new_path"],
        "installed_switches": ["s1", "s2", "s3", "s4"], "verification_status": "PASSED",
        "error_code": None, "error_message": None, "rollback_performed": False,
    }


class ControllerLoopTests(unittest.TestCase):
    def setUp(self) -> None:
        self.submitted: list[dict] = []
        risk = RiskQosService("Q", run_id=RUN_ID, config_hash=CONFIG_HASH)
        router = RoutingEngine(
            build_branches(TOPOLOGY),
            RoutingConfig.from_topology(TOPOLOGY, lam=risk.strategy.lam),
            RUN_ID,
            CONFIG_HASH,
        )

        def submit(decision: dict) -> dict:
            self.submitted.append(decision)
            return success(decision)

        self.loop = ControllerLoop(DetectionService(), risk, router, TOPOLOGY, submit)

    def test_initial_window_is_installed_and_reconciled(self) -> None:
        step = self.loop.on_metric_snapshots(metrics(2.0))

        self.assertEqual([item["reason"] for item in step.decisions], ["INIT"])
        self.assertEqual(self.loop.router.active, "A")
        self.assertEqual(self.loop.router.active_generation, 1)
        self.assertEqual(len(step.anomalies), 8)
        self.assertEqual(len(step.risk_snapshots), 10)
        self.assertEqual(step.install_logs[-1]["action"], "install_confirmed")

    def test_l24_down_emits_failover_and_submits_it_once(self) -> None:
        self.loop.on_metric_snapshots(metrics(2.0))
        step = self.loop.on_metric_snapshots(metrics(4.0, {"s2->s4", "s4->s2"}))

        self.assertEqual([item["reason"] for item in step.decisions], ["PHYS_FAILURE"])
        self.assertEqual(self.loop.router.active, "B")
        self.assertEqual(len(self.submitted), 2)  # INIT then failover, not one per down arc

    def test_rejects_incoherent_metric_batch_before_state_changes(self) -> None:
        records = metrics(2.0)
        records[-1]["t_monotonic_s"] = 4.0

        with self.assertRaisesRegex(ValueError, "mixes timestamps"):
            self.loop.on_metric_snapshots(records)
        self.assertEqual(self.submitted, [])


if __name__ == "__main__":
    unittest.main()
