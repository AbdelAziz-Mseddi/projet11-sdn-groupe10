from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest

from evaluation.datasets.annotate import annotate
from evaluation.runner.scenario import intervals


class AnnotationTest(unittest.TestCase):
    def test_intermittent_schedule(self):
        self.assertEqual(intervals("I", 60, 120), [(60, 70), (80, 90), (100, 110)])
        self.assertEqual(intervals("N", 60, 120), [])

    def test_label_depends_on_the_entire_window_and_direction(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw = root / "raw"
            raw.mkdir()
            (root / "manifest.json").write_text(json.dumps({
                "status": "completed", "traffic_mode": "campaign_udp", "duration_s": 300,
                "run_id": "real-f6", "profile": "F6", "config_hash": "hash",
            }))
            (raw / "traffic-events.jsonl").write_text(json.dumps({
                "profile": "F6", "t_start_s": 60.1, "t_end_s": 119.9, "payload_bytes": 128,
                "sent_packets": 350390,
            }) + "\n")
            records = [
                {"config_hash": "hash", "run_id": "real-f6", "window_s": 2, "data_valid": valid,
                 "entity_id": arc, "t_monotonic_s": stamp}
                for stamp, arc, valid in (
                    (30, "s2->s4", True), (61, "s2->s4", True), (63, "s2->s4", True),
                    (63, "s4->s2", True), (65, "s2->s4", False), (120, "s2->s4", True),
                    (123, "s2->s4", True),
                )
            ]
            (raw / "metrics.jsonl").write_text("".join(json.dumps(row) + "\n" for row in records))
            self.assertEqual(annotate(root), 7)
            labels = [json.loads(row) for row in (raw / "ground-truth.jsonl").read_text().splitlines()]
            self.assertEqual(Counter(row["label"] for row in labels),
                             {"normal": 2, "anomaly": 1, "unscorable": 4})
            self.assertEqual([row["t_end_s"] for row in labels if row["label"] == "anomaly"], [63])


if __name__ == "__main__":
    unittest.main()
