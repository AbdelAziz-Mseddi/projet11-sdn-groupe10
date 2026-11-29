"""Tests for consuming whole-run EVA-03 feature partitions."""

import json
from pathlib import Path
import tempfile
import unittest

from controller.detector import IsolationForestDetector
from controller.detector.train import train_from_partitions


def feature_row(
    run_id: str,
    comparison_key: str,
    t: float,
    *,
    label: str = "normal",
    empty_window: bool = False,
) -> dict[str, object]:
    return {
        "run_id": run_id,
        "comparison_key": comparison_key,
        "entity_id": "s2->s4",
        "t_monotonic_s": t,
        "features": {
            "x1": 100.0 + t,
            "x2": 10_000.0 + t,
            "x3": 100.0 + t,
            "x4": 1.0 + t,
        },
        "label": label,
        "empty_window": empty_window,
    }


class TrainFromPartitionsTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.split_path = self.root / "split.json"
        self.train_path = self.root / "train.jsonl"
        self.validation_path = self.root / "validation.jsonl"
        self.output_path = self.root / "models" / "iforest.joblib"
        self.split = {
            "schema_version": "dataset-split-1.0",
            "status": "derived_from_completed_runs",
            "seed": "fixture-seed",
            "unit": "comparison_key (whole-run groups)",
            "test_tuning_allowed": False,
            "runs": {
                "train-run": {"partition": "train", "comparison_key": "train-group"},
                "validation-run": {
                    "partition": "validation",
                    "comparison_key": "validation-group",
                },
                "anomaly-run": {
                    "partition": "validation",
                    "comparison_key": "validation-anomaly-group",
                },
                "test-run": {"partition": "test", "comparison_key": "test-group"},
            },
        }
        self.write_rows(
            self.train_path,
            [
                feature_row("train-run", "train-group", float(i + 1))
                for i in range(24)
            ]
            + [
                feature_row(
                    "train-run",
                    "train-group",
                    30.0,
                    empty_window=True,
                )
            ],
        )
        self.write_rows(
            self.validation_path,
            [
                feature_row("validation-run", "validation-group", float(i + 5))
                for i in range(20)
            ]
            + [
                feature_row(
                    "validation-run",
                    "validation-group",
                    50.0,
                    label="anomaly",
                ),
                feature_row(
                    "anomaly-run",
                    "validation-anomaly-group",
                    55.0,
                    label="anomaly",
                ),
                feature_row(
                    "validation-run",
                    "validation-group",
                    60.0,
                    label="unscorable",
                ),
                feature_row(
                    "validation-run",
                    "validation-group",
                    70.0,
                    label="normal",
                    empty_window=True,
                ),
            ],
        )
        self.write_split()

    def tearDown(self):
        self.temp_dir.cleanup()

    @staticmethod
    def write_rows(path: Path, rows: list[dict[str, object]]) -> None:
        path.write_text(
            "".join(json.dumps(row) + "\n" for row in rows),
            encoding="utf-8",
        )

    def write_split(self):
        self.split_path.write_text(json.dumps(self.split), encoding="utf-8")

    def test_trains_on_normal_train_rows_and_records_validation_provenance(self):
        detector = train_from_partitions(
            self.train_path,
            self.validation_path,
            self.split_path,
            self.output_path,
        )
        self.assertTrue(self.output_path.exists())
        self.assertEqual(detector.training_rows, 24)
        self.assertEqual(detector.calibration.validation_normal_count, 20)
        self.assertGreaterEqual(detector.calibration.false_positive_count, 0)
        self.assertLessEqual(detector.calibration.false_positive_count, 20)
        self.assertAlmostEqual(
            detector.calibration.false_positive_rate,
            detector.calibration.false_positive_count / 20,
        )

        restored = IsolationForestDetector.load(self.output_path)
        self.assertEqual(
            restored.training_provenance,
            {
                "split_schema_version": "dataset-split-1.0",
                "split_seed": "fixture-seed",
                "training_run_ids": ["train-run"],
                "validation_run_ids": ["validation-run"],
                "training_comparison_keys": ["train-group"],
                "validation_comparison_keys": ["validation-group"],
                "empty_windows_excluded": True,
                "unscorable_rows_excluded": True,
            },
        )

    def test_rejects_rows_assigned_to_the_wrong_partition(self):
        self.write_rows(
            self.train_path,
            [feature_row("validation-run", "validation-group", 1.0)],
        )
        with self.assertRaisesRegex(ValueError, "belongs to validation"):
            train_from_partitions(
                self.train_path,
                self.validation_path,
                self.split_path,
                self.output_path,
            )
        self.assertFalse(self.output_path.exists())

    def test_rejects_shared_comparison_groups(self):
        self.split["runs"]["validation-run"]["comparison_key"] = "train-group"
        self.write_split()
        self.write_rows(
            self.validation_path,
            [feature_row("validation-run", "train-group", 5.0)],
        )
        with self.assertRaisesRegex(ValueError, "comparison_key to multiple partitions"):
            train_from_partitions(
                self.train_path,
                self.validation_path,
                self.split_path,
                self.output_path,
            )
        self.assertFalse(self.output_path.exists())

    def test_rejects_anomalous_training_rows(self):
        self.write_rows(
            self.train_path,
            [feature_row("train-run", "train-group", 1.0, label="anomaly")],
        )
        with self.assertRaisesRegex(ValueError, "normal rows only"):
            train_from_partitions(
                self.train_path,
                self.validation_path,
                self.split_path,
                self.output_path,
            )
        self.assertFalse(self.output_path.exists())

    def test_rejects_split_manifest_that_allows_test_tuning(self):
        self.split["test_tuning_allowed"] = True
        self.write_split()
        with self.assertRaisesRegex(ValueError, "prohibit test-data tuning"):
            train_from_partitions(
                self.train_path,
                self.validation_path,
                self.split_path,
                self.output_path,
            )
        self.assertFalse(self.output_path.exists())

    def test_rejects_comparison_group_split_across_train_and_test(self):
        self.split["runs"]["test-run"]["comparison_key"] = "train-group"
        self.write_split()
        with self.assertRaisesRegex(ValueError, "multiple partitions"):
            train_from_partitions(
                self.train_path,
                self.validation_path,
                self.split_path,
                self.output_path,
            )
        self.assertFalse(self.output_path.exists())


if __name__ == "__main__":
    unittest.main()
