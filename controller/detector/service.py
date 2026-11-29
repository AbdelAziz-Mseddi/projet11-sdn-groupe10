"""Detection orchestration and AnomalySnapshot publication records."""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
import math
from time import perf_counter
from typing import Mapping

from .features import FeatureBuilder, FeatureResult
from .iforest import IsolationForestDetector
from .threshold import ALERT_THRESHOLD, CONFIRMATION_WINDOWS, ThresholdDetector

LOG = logging.getLogger(__name__)
SCHEMA_VERSION = "collective-1.1"


@dataclass(frozen=True)
class DetectionBatch:
    active: dict[str, object]
    observation: dict[str, object] | None
    stage_durations_ms: dict[str, float]


@dataclass
class DetectionService:
    threshold: ThresholdDetector = field(default_factory=ThresholdDetector)
    iforest: IsolationForestDetector | None = None
    active_detector: str = "threshold"
    feature_builder: FeatureBuilder = field(default_factory=FeatureBuilder)
    _confirmation_counts: dict[tuple[str, str], int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.active_detector not in {"threshold", "iforest"}:
            raise ValueError("active_detector must be 'threshold' or 'iforest'")
        if self.active_detector == "iforest" and self.iforest is None:
            raise ValueError("active Isolation Forest detector is not configured")

    def process(self, snapshot: Mapping[str, object], now_s: float) -> DetectionBatch:
        envelope = _snapshot_envelope(snapshot)
        started = perf_counter()
        result = self.feature_builder.build(snapshot, now_s)
        timings = {"feature_build": (perf_counter() - started) * 1000.0}
        if not result.valid:
            LOG.warning(
                "detector_invalid_window run_id=%s entity_id=%s reason=%s",
                envelope["run_id"],
                envelope["entity_id"],
                result.reason,
            )

        active_id = self.active_detector
        active_detector = self._detector(active_id)
        active_record, timings[active_id] = self._evaluate(
            active_detector, active_id, "active", envelope, result
        )
        observation_record = None
        observation_id = "iforest" if active_id == "threshold" else "threshold"
        observation_detector = self._detector(observation_id)
        if observation_detector is not None:
            observation_record, timings[observation_id] = self._evaluate(
                observation_detector, observation_id, "observation", envelope, result
            )
        LOG.info(
            "detector_window run_id=%s entity_id=%s active=%s timings_ms=%s",
            envelope["run_id"],
            envelope["entity_id"],
            active_id,
            timings,
        )
        return DetectionBatch(active_record, observation_record, timings)

    def _detector(self, detector_id: str) -> ThresholdDetector | IsolationForestDetector | None:
        return self.threshold if detector_id == "threshold" else self.iforest

    def _evaluate(
        self,
        detector: ThresholdDetector | IsolationForestDetector | None,
        detector_id: str,
        role: str,
        envelope: dict[str, object],
        result: FeatureResult,
    ) -> tuple[dict[str, object], float]:
        started = perf_counter()
        model_version = (
            detector.model_version if detector is not None else "iforest-unconfigured"
        )
        if not result.valid or result.features is None:
            record = self._record(
                envelope, detector_id, model_version, role, None, None, False
            )
            self._reset_confirmation(str(envelope["entity_id"]), detector_id)
            return record, (perf_counter() - started) * 1000.0

        if result.empty_window:
            raw_score, normalized_score = 0.0, 0.0
        elif detector is None:
            record = self._record(
                envelope, detector_id, model_version, role, None, None, False
            )
            self._reset_confirmation(str(envelope["entity_id"]), detector_id)
            return record, (perf_counter() - started) * 1000.0
        elif detector_id == "threshold":
            raw_score = detector.score(result.features)
            normalized_score = raw_score
        else:
            score = detector.score(result.features)
            if score is None:
                LOG.warning(
                    "detector_missing_feature run_id=%s entity_id=%s detector=%s feature=x4",
                    envelope["run_id"],
                    envelope["entity_id"],
                    detector_id,
                )
                record = self._record(
                    envelope, detector_id, model_version, role, None, None, False
                )
                self._reset_confirmation(str(envelope["entity_id"]), detector_id)
                return record, (perf_counter() - started) * 1000.0
            raw_score, normalized_score = score

        if not math.isfinite(raw_score) or not math.isfinite(normalized_score):
            raise ValueError("detector produced a non-finite score")
        normalized_score = min(max(normalized_score, 0.0), 1.0)
        key = (str(envelope["entity_id"]), detector_id)
        if normalized_score > ALERT_THRESHOLD:
            self._confirmation_counts[key] = self._confirmation_counts.get(key, 0) + 1
        else:
            self._confirmation_counts[key] = 0
        confirmed = self._confirmation_counts[key] >= CONFIRMATION_WINDOWS
        record = self._record(
            envelope,
            detector_id,
            model_version,
            role,
            raw_score,
            normalized_score,
            confirmed,
        )
        return record, (perf_counter() - started) * 1000.0

    def _reset_confirmation(self, entity_id: str, detector_id: str) -> None:
        self._confirmation_counts[(entity_id, detector_id)] = 0

    @staticmethod
    def _record(
        envelope: dict[str, object],
        detector_id: str,
        model_version: str,
        role: str,
        raw_score: float | None,
        normalized_score: float | None,
        confirmed: bool,
    ) -> dict[str, object]:
        return {
            "schema_version": SCHEMA_VERSION,
            **envelope,
            "detector_id": detector_id,
            "model_version": model_version,
            "role": role,
            "raw_score": raw_score,
            "normalized_score": normalized_score,
            "confirmed": confirmed,
            "valid": raw_score is not None and normalized_score is not None,
        }


def _snapshot_envelope(snapshot: Mapping[str, object]) -> dict[str, object]:
    required_text = ("run_id", "config_hash", "entity_id")
    envelope: dict[str, object] = {}
    for key in required_text:
        value = snapshot.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(f"MetricSnapshot.{key} must be a non-empty string")
        envelope[key] = value
    timestamp = snapshot.get("t_monotonic_s")
    if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
        raise ValueError("MetricSnapshot.t_monotonic_s must be a finite number")
    timestamp = float(timestamp)
    if not math.isfinite(timestamp) or timestamp < 0:
        raise ValueError("MetricSnapshot.t_monotonic_s must be a finite non-negative number")
    envelope["t_monotonic_s"] = timestamp
    return envelope
