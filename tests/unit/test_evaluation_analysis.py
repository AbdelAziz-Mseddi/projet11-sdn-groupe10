"""Regression checks for EVA-04 detector separation and nullable metrics."""

import json
from pathlib import Path
import tempfile
import unittest

from evaluation.analysis.analyze import analyze_run


class EvaluationAnalysisTests(unittest.TestCase):
    def write_json(self, path: Path, value: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value) + "\n", encoding="utf-8")

    def write_jsonl(self, path: Path, values: list[dict]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(value) + "\n" for value in values), encoding="utf-8")

    @staticmethod
    def anomaly(role: str, detector_id: str, t: int, confirmed: bool) -> dict:
        return {"run_id": "r1", "entity_id": "L12:s1>s2", "t_monotonic_s": t,
                "role": role, "detector_id": detector_id, "valid": True,
                "normalized_score": 0.8 if confirmed else 0.1, "confirmed": confirmed}

    def test_active_and_observation_are_scored_separately(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            run = Path(temp_dir) / "r1"
            self.write_json(run / "manifest.json", {
                "run_id": "r1", "status": "completed", "batch": "B1",
                "strategy": "R", "profile": "N", "repetition": 1,
            })
            self.write_jsonl(run / "runner-events.jsonl", [
                {"event": "injection_end", "t_run_s": 10},
            ])
            self.write_jsonl(run / "raw" / "ground-truth.jsonl", [
                {"run_id": "r1", "entity_id": "L12:s1>s2", "t_start_s": 10.5,
                 "t_end_s": 11.5, "label": "anomaly"},
                {"run_id": "r1", "entity_id": "L12:s1>s2", "t_start_s": 11.5,
                 "t_end_s": 13, "label": "normal"},
            ])
            self.write_jsonl(run / "raw" / "anomalies.jsonl", [
                self.anomaly("active", "threshold", 11, True),
                self.anomaly("active", "threshold", 12, False),
                self.anomaly("observation", "iforest", 11, False),
                self.anomaly("observation", "iforest", 12, True),
            ])
            self.write_jsonl(run / "raw" / "risk.jsonl", [
                {"run_id": "r1", "t_monotonic_s": 12, "risk": 0.1, "valid": True},
            ])
            self.write_jsonl(run / "raw" / "metrics.jsonl", [
                {"run_id": "r1", "data_valid": True, "qos_valid": True,
                 "delay_ms": 3.0, "loss_ratio": 0.0, "flow_bps": 100.0},
            ])

            result = analyze_run(run)
            self.assertEqual((result["tp"], result["fp"], result["fn"], result["tn"]), (1, 0, 0, 1))
            self.assertEqual(result["recovery_time_s"], 2)
            by_role = {(row["role"], row["detector_id"]): row for row in result["detector_metrics"]}
            self.assertEqual((by_role[("active", "threshold")]["tp"],
                              by_role[("active", "threshold")]["tn"]), (1, 1))
            self.assertEqual((by_role[("observation", "iforest")]["fp"],
                              by_role[("observation", "iforest")]["fn"]), (1, 1))

    def test_unscored_anomaly_file_does_not_claim_analysis(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            run = Path(temp_dir) / "r1"
            self.write_json(run / "manifest.json", {"run_id": "r1", "status": "completed"})
            self.write_jsonl(run / "raw" / "anomalies.jsonl", [
                self.anomaly("active", "threshold", 11, True),
            ])
            self.write_jsonl(run / "raw" / "ground-truth.jsonl", [])
            result = analyze_run(run)
            self.assertEqual(result["status"], "metrics_only_missing_anomaly_or_labels")
            self.assertIsNone(result["tp"])

    def test_missing_receiver_series_preserves_client_aggregate(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            run = Path(temp_dir) / "r1"
            self.write_json(run / "manifest.json", {
                "run_id": "r1", "status": "completed", "duration_s": 300,
            })
            self.write_json(run / "raw" / "service-clock.json", {
                "t_launch_s": 4, "wall_t0_s": 1000,
            })
            self.write_json(run / "raw" / "iperf-client.json", {"end": {"sum_received": {
                "bits_per_second": 2_000_000, "packets": 100, "lost_packets": 3,
            }}})
            (run / "raw" / "service-ping.log").write_text("")
            (run / "raw" / "iperf-server.log").write_text("incomplete receiver log")
            result = analyze_run(run, nominal_bps=2_000_000)
            self.assertFalse(result["receiver_intervals_usable"])
            self.assertEqual(result["whole_run_service_goodput_bps"], 2_000_000)
            self.assertEqual(result["whole_run_udp_loss_ratio"], .03)
            self.assertIsNone(result["reference_service_goodput_bps"])
            self.assertIsNone(result["availability_fraction"])

    def test_mismatched_run_id_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            run = Path(temp_dir) / "r1"
            self.write_json(run / "manifest.json", {"run_id": "r1", "status": "completed"})
            self.write_jsonl(run / "raw" / "anomalies.jsonl", [
                {**self.anomaly("active", "threshold", 11, True), "run_id": "other"},
            ])
            with self.assertRaisesRegex(ValueError, "run_id différent"):
                analyze_run(run)


if __name__ == "__main__":
    unittest.main()
