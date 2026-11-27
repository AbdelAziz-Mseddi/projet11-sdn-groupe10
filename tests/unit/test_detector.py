"""Behavioral tests for DET-01 through DET-05."""

from pathlib import Path
import json
import unittest

from jsonschema import Draft202012Validator
import numpy as np

from controller.detector import (
    DetectionService,
    FeatureBuilder,
    FeatureVector,
    IsolationForestDetector,
    ThresholdConfig,
    ThresholdDetector,
)
from controller.detector.iforest import calibrate_normal_scores

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads(
    (ROOT / "contracts" / "AnomalySnapshot.schema.json").read_text(encoding="utf-8")
)
VALIDATOR = Draft202012Validator(SCHEMA)


def metric(
    t: float,
    *,
    entity_id: str = "s2->s4",
    pps: float = 200.0,
    bps: float = 2_000_000.0,
    size: float | None = 1242.0,
    valid: bool = True,
    flags: list[str] | None = None,
) -> dict[str, object]:
    return {
        "schema_version": "collective-1.1",
        "run_id": "synthetic-detector",
        "config_hash": "synthetic-config",
        "entity_id": entity_id,
        "t_monotonic_s": t,
        "window_s": 2.0,
        "data_pps": pps if valid else None,
        "data_bps": bps if valid else None,
        "mean_packet_bytes": size if valid else None,
        "valid": valid,
        "quality_flags": flags or [],
    }


class FeatureBuilderTests(unittest.TestCase):
    def test_builds_exact_ordered_features_and_first_delta_is_missing(self):
        builder = FeatureBuilder()
        first = builder.build(metric(2.0), now_s=2.0)
        self.assertTrue(first.valid)
        self.assertEqual(
            (first.features.x1, first.features.x2, first.features.x3, first.features.x4),
            (200.0, 250_000.0, 1242.0, None),
        )

        second = builder.build(metric(4.0, bps=2_500_000.0), now_s=4.0)
        self.assertEqual(second.features.x4, 500_000.0)
        self.assertEqual(second.features.as_tuple(), (200.0, 312_500.0, 1242.0, 500_000.0))

    def test_invalid_stale_and_future_windows_reset_the_baseline(self):
        builder = FeatureBuilder()
        builder.build(metric(2.0), now_s=2.0)
        exactly_six_seconds_old = builder.build(metric(3.0), now_s=9.0)
        self.assertTrue(exactly_six_seconds_old.valid)
        builder.reset("s2->s4")
        builder.build(metric(2.0), now_s=2.0)
        stale = builder.build(metric(3.0), now_s=9.01)
        self.assertFalse(stale.valid)
        self.assertEqual(stale.reason, "stale_snapshot")
        fresh = builder.build(metric(4.0), now_s=4.0)
        self.assertIsNone(fresh.features.x4)

        future = builder.build(metric(8.0), now_s=7.0)
        self.assertFalse(future.valid)
        self.assertEqual(future.reason, "future_snapshot")

    def test_empty_window_has_zero_features_and_is_marked(self):
        result = FeatureBuilder().build(
            metric(2.0, pps=0.0, bps=0.0, size=None, flags=["empty_window"]),
            now_s=2.0,
        )
        self.assertTrue(result.valid)
        self.assertTrue(result.empty_window)
        self.assertEqual((result.features.x1, result.features.x2, result.features.x3), (0.0, 0.0, 0.0))

    def test_feature_history_is_independent_per_entity(self):
        builder = FeatureBuilder()
        builder.build(metric(2.0, entity_id="s2->s4", bps=2_000_000.0), now_s=2.0)
        other_entity = builder.build(
            metric(2.0, entity_id="s4->s2", bps=1_000_000.0),
            now_s=2.0,
        )
        self.assertIsNone(other_entity.features.x4)

        updated = builder.build(
            metric(4.0, entity_id="s2->s4", bps=2_500_000.0),
            now_s=4.0,
        )
        self.assertEqual(updated.features.x4, 500_000.0)

    def test_unsupported_metric_contract_version_is_invalid(self):
        snapshot = metric(2.0)
        snapshot["schema_version"] = "collective-1.0"
        result = FeatureBuilder().build(snapshot, now_s=2.0)
        self.assertFalse(result.valid)
        self.assertEqual(result.reason, "unsupported_schema_version")


class ThresholdAndServiceTests(unittest.TestCase):
    def test_score_formula_edges(self):
        detector = ThresholdDetector()
        self.assertEqual(detector.score(FeatureVector(200.0, 0.0, 1242.0, None)), 0.0)
        self.assertEqual(detector.score(FeatureVector(800.0, 0.0, 1242.0, None)), 0.0)
        self.assertEqual(detector.score(FeatureVector(3000.0, 0.0, 128.0, None)), 1.0)
        self.assertAlmostEqual(detector.score(FeatureVector(3000.0, 0.0, 512.0, None)), 0.6)
        self.assertAlmostEqual(detector.score(FeatureVector(4600.0, 0.0, 217.0, None)), 0.9073, places=3)

    def test_only_two_strictly_high_consecutive_windows_confirm(self):
        service = DetectionService()
        first = service.process(metric(2.0, pps=3000.0, size=128.0), now_s=2.0)
        second = service.process(metric(4.0, pps=3000.0, size=128.0), now_s=4.0)
        self.assertFalse(first.active["confirmed"])
        self.assertTrue(second.active["confirmed"])
        self.assertEqual(first.active["normalized_score"], 1.0)

        exact = DetectionService()
        exact.process(metric(2.0, pps=3000.0, size=512.0), now_s=2.0)
        exact_result = exact.process(metric(4.0, pps=3000.0, size=512.0), now_s=4.0)
        self.assertEqual(exact_result.active["normalized_score"], 0.6)
        self.assertFalse(exact_result.active["confirmed"])

    def test_invalid_window_resets_confirmation_and_outputs_null_scores(self):
        service = DetectionService()
        service.process(metric(2.0, pps=3000.0, size=128.0), now_s=2.0)
        invalid = service.process(metric(4.0, valid=False), now_s=4.0)
        VALIDATOR.validate(invalid.active)
        self.assertFalse(invalid.active["valid"])
        self.assertFalse(invalid.active["confirmed"])
        self.assertIsNone(invalid.active["raw_score"])
        resumed = service.process(metric(6.0, pps=3000.0, size=128.0), now_s=6.0)
        self.assertFalse(resumed.active["confirmed"])

    def test_empty_window_skips_untrained_forest_and_is_valid_zero(self):
        service = DetectionService(iforest=IsolationForestDetector())
        batch = service.process(
            metric(2.0, pps=0.0, bps=0.0, size=None, flags=["empty_window"]),
            now_s=2.0,
        )
        self.assertEqual(batch.active["normalized_score"], 0.0)
        self.assertTrue(batch.active["valid"])
        self.assertIsNotNone(batch.observation)
        self.assertEqual(batch.observation["normalized_score"], 0.0)
        self.assertTrue(batch.observation["valid"])

    def test_roles_keep_observation_separate_from_active(self):
        service = DetectionService(iforest=IsolationForestDetector())
        batch = service.process(metric(2.0), now_s=2.0)
        VALIDATOR.validate(batch.active)
        VALIDATOR.validate(batch.observation)
        self.assertEqual(batch.active["role"], "active")
        self.assertEqual(batch.active["detector_id"], "threshold")
        self.assertEqual(batch.observation["role"], "observation")
        self.assertEqual(batch.observation["detector_id"], "iforest")
        self.assertFalse(batch.observation["valid"])

    def test_trained_iforest_can_be_active_on_the_same_window(self):
        training = [
            FeatureVector(100.0 + index, 1000.0 + index, 100.0 + index, float(index))
            for index in range(40)
        ]
        validation = [
            FeatureVector(105.0 + index, 1005.0 + index, 105.0 + index, float(index + 1))
            for index in range(40)
        ]
        forest = IsolationForestDetector()
        forest.fit(training, validation, [True] * 32 + [False] * 8)
        service = DetectionService(iforest=forest, active_detector="iforest")

        first = service.process(metric(2.0), now_s=2.0)
        second = service.process(metric(4.0, bps=2_500_000.0), now_s=4.0)

        VALIDATOR.validate(first.active)
        VALIDATOR.validate(first.observation)
        VALIDATOR.validate(second.active)
        VALIDATOR.validate(second.observation)
        self.assertEqual(first.active["detector_id"], "iforest")
        self.assertEqual(first.active["role"], "active")
        self.assertFalse(first.active["valid"])
        self.assertEqual(second.active["detector_id"], "iforest")
        self.assertTrue(second.active["valid"])
        self.assertEqual(second.observation["detector_id"], "threshold")
        self.assertEqual(second.observation["role"], "observation")
        self.assertIn("iforest", second.stage_durations_ms)
        self.assertIn("threshold", second.stage_durations_ms)

    def test_threshold_parameter_validation(self):
        with self.assertRaises(ValueError):
            ThresholdConfig(t_low_pps=3000.0, t_high_pps=1000.0)


class IsolationForestTests(unittest.TestCase):
    def test_calibration_places_the_95th_percentile_at_exactly_point_six(self):
        scores = [float(value) for value in range(100)]
        calibration = calibrate_normal_scores(scores)
        q95 = float(np.quantile(scores, 0.95))
        normalized_q95 = (q95 - calibration.s_low) / (
            calibration.s_high - calibration.s_low
        )
        self.assertAlmostEqual(normalized_q95, 0.6)

    def test_training_calibration_and_score_are_deterministic(self):
        training = [
            FeatureVector(100.0 + index, 1000.0, 100.0, float(index))
            for index in range(40)
        ]
        validation = [
            FeatureVector(105.0 + index, 1000.0, 100.0, float(index + 1))
            for index in range(40)
        ]
        labels = [True] * 32 + [False] * 8
        detector = IsolationForestDetector()
        calibration = detector.fit(training, validation, labels)
        self.assertGreater(calibration.s_high, calibration.s_low)
        self.assertEqual(calibration.validation_normal_count, 32)
        self.assertGreaterEqual(calibration.false_positive_rate, 0.0)
        self.assertLessEqual(calibration.false_positive_rate, 1.0)
        score = detector.score(validation[-1])
        self.assertIsNotNone(score)
        self.assertGreaterEqual(score[1], 0.0)
        self.assertLessEqual(score[1], 1.0)
        self.assertEqual(detector.metadata()["feature_order"], ["x1", "x2", "x3", "x4"])
        repeated = IsolationForestDetector()
        repeated.fit(training, validation, labels)
        self.assertEqual(score, repeated.score(validation[-1]))

    def test_frozen_artifact_round_trip_preserves_score(self):
        import tempfile

        training = [
            FeatureVector(100.0 + index, 1000.0, 100.0, float(index))
            for index in range(40)
        ]
        validation = [
            FeatureVector(105.0 + index, 1000.0, 100.0, float(index + 1))
            for index in range(40)
        ]
        detector = IsolationForestDetector()
        detector.fit(training, validation, [True] * 32 + [False] * 8)
        before = detector.score(validation[-1])
        with tempfile.TemporaryDirectory() as temp_dir:
            artifact = Path(temp_dir) / "detector.joblib"
            detector.save(artifact)
            restored = IsolationForestDetector.load(artifact)
        self.assertEqual(before, restored.score(validation[-1]))

    def test_calibration_rejects_bad_labels_and_missing_delta(self):
        detector = IsolationForestDetector()
        rows = [FeatureVector(1.0, 1.0, 1.0, 1.0)]
        with self.assertRaises(ValueError):
            detector.fit(rows, rows, [])
        with self.assertRaises(ValueError):
            detector.fit(
                [FeatureVector(1.0, 1.0, 1.0, None)],
                rows,
                [True],
            )

    def test_snapshot_contract_rejects_exact_threshold_confirmation(self):
        service = DetectionService(
            threshold=ThresholdDetector(
                ThresholdConfig(
                    t_low_pps=0.0,
                    t_high_pps=1.0,
                    size_small_bytes=0.0,
                    size_large_bytes=1.0,
                )
            )
        )
        batch = service.process(metric(2.0, pps=1.0, bps=8.0, size=1.0), now_s=2.0)
        VALIDATOR.validate(batch.active)
        self.assertEqual(batch.active["normalized_score"], 0.6)
        self.assertFalse(batch.active["confirmed"])


if __name__ == "__main__":
    unittest.main()
