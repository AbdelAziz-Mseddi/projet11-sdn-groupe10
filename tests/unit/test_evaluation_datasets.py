"""Regression checks for EVA-03 assignment integrity and dependency loading."""

from pathlib import Path
import subprocess
import sys
import unittest

from evaluation.datasets.split import split_runs


ROOT = Path(__file__).resolve().parents[2]


class EvaluationDatasetTests(unittest.TestCase):
    def test_duplicate_run_ids_are_rejected(self):
        manifests = [
            {"run_id": "same", "status": "completed", "comparison_key": "group-a"},
            {"run_id": "same", "status": "completed", "comparison_key": "group-b"},
        ]
        with self.assertRaisesRegex(ValueError, "run_id dupliqué"):
            split_runs(manifests)

    def test_dataset_cli_help_does_not_load_det_runtime(self):
        result = subprocess.run(
            [sys.executable, "-m", "evaluation.datasets.prepare", "--help"],
            cwd=ROOT, text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
