"""Isolation Forest training, validation-only calibration, and frozen metadata."""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Sequence

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest

from .features import FEATURE_ORDER, FeatureVector
from .threshold import ALERT_THRESHOLD

TARGET_FALSE_POSITIVE_RATE = 0.05


@dataclass(frozen=True)
class ScoreCalibration:
    s_low: float
    s_high: float
    validation_normal_count: int
    false_positive_count: int
    false_positive_rate: float
    target_false_positive_rate: float = TARGET_FALSE_POSITIVE_RATE


@dataclass
class IsolationForestDetector:
    n_estimators: int = 200
    random_state: int = 42
    model_version: str = "iforest-1"
    model: IsolationForest | None = None
    calibration: ScoreCalibration | None = None
    training_rows: int = 0
    training_provenance: dict[str, object] | None = None

    @property
    def detector_id(self) -> str:
        return "iforest"

    def fit(
        self,
        training: Sequence[FeatureVector],
        validation: Sequence[FeatureVector],
        validation_is_normal: Sequence[bool],
    ) -> ScoreCalibration:
        train_matrix = _feature_matrix(training)
        validation_matrix = _feature_matrix(validation)
        if any(not isinstance(label, bool) for label in validation_is_normal):
            raise ValueError("validation labels must be booleans")
        normal_mask = np.asarray(validation_is_normal, dtype=bool)
        if normal_mask.ndim != 1 or len(normal_mask) != len(validation_matrix):
            raise ValueError("validation labels must match validation rows")
        if not normal_mask.any():
            raise ValueError("validation must contain at least one normal row")
        if isinstance(self.n_estimators, bool) or not isinstance(self.n_estimators, int) or self.n_estimators < 1:
            raise ValueError("n_estimators must be positive")
        if isinstance(self.random_state, bool) or not isinstance(self.random_state, int):
            raise ValueError("random_state must be an integer")
        if not isinstance(self.model_version, str) or not self.model_version:
            raise ValueError("model_version must not be empty")

        model = IsolationForest(
            n_estimators=self.n_estimators,
            max_samples="auto",
            contamination="auto",
            random_state=self.random_state,
        )
        model.fit(train_matrix)

        scores = -model.score_samples(validation_matrix)
        normal_scores = scores[normal_mask]
        calibration = calibrate_normal_scores(normal_scores)
        normalized = np.clip(
            (normal_scores - calibration.s_low) / (calibration.s_high - calibration.s_low),
            0.0,
            1.0,
        )
        false_positive_count = int(np.count_nonzero(normalized > ALERT_THRESHOLD))
        calibration = ScoreCalibration(
            s_low=calibration.s_low,
            s_high=calibration.s_high,
            validation_normal_count=len(normal_scores),
            false_positive_count=false_positive_count,
            false_positive_rate=false_positive_count / len(normal_scores),
        )
        self.model = model
        self.calibration = calibration
        self.training_rows = len(train_matrix)
        return calibration

    def score(self, features: FeatureVector) -> tuple[float, float] | None:
        if features.x4 is None:
            return None
        if self.model is None or self.calibration is None:
            raise RuntimeError("Isolation Forest has not been trained and calibrated")
        vector = np.asarray([features.as_tuple()], dtype=float)
        raw_score = float(-self.model.score_samples(vector)[0])
        normalized_score = float(
            np.clip(
                (raw_score - self.calibration.s_low)
                / (self.calibration.s_high - self.calibration.s_low),
                0.0,
                1.0,
            )
        )
        return raw_score, normalized_score

    def metadata(self) -> dict[str, object]:
        if self.model is None or self.calibration is None:
            raise RuntimeError("Isolation Forest has not been trained and calibrated")
        metadata: dict[str, object] = {
            "detector_id": self.detector_id,
            "model_version": self.model_version,
            "feature_order": list(FEATURE_ORDER),
            "n_estimators": self.n_estimators,
            "max_samples": "auto",
            "contamination": "auto",
            "random_state": self.random_state,
            "training_rows": self.training_rows,
            "calibration": {
                "source": "validation_normal",
                "s_low": self.calibration.s_low,
                "s_high": self.calibration.s_high,
                "validation_normal_count": self.calibration.validation_normal_count,
                "false_positive_count": self.calibration.false_positive_count,
                "false_positive_rate": self.calibration.false_positive_rate,
                "target_false_positive_rate": self.calibration.target_false_positive_rate,
                "alert_threshold": ALERT_THRESHOLD,
            },
        }
        if self.training_provenance is not None:
            metadata["training_provenance"] = self.training_provenance
        return metadata

    def save(self, path: str | Path) -> None:
        if self.model is None or self.calibration is None:
            raise RuntimeError("Isolation Forest has not been trained and calibrated")
        joblib.dump(
            {
                "model": self.model,
                "metadata": self.metadata(),
            },
            path,
        )

    @classmethod
    def load(cls, path: str | Path) -> IsolationForestDetector:
        payload = joblib.load(path)
        if not isinstance(payload, dict) or set(payload) != {"model", "metadata"}:
            raise ValueError("invalid Isolation Forest artifact")
        model = payload["model"]
        metadata = payload["metadata"]
        if not isinstance(model, IsolationForest) or not isinstance(metadata, dict):
            raise ValueError("invalid Isolation Forest artifact")
        if metadata.get("feature_order") != list(FEATURE_ORDER):
            raise ValueError("Isolation Forest artifact feature order mismatch")
        details = metadata.get("calibration")
        if not isinstance(details, dict) or details.get("source") != "validation_normal":
            raise ValueError("Isolation Forest artifact lacks validation calibration")
        calibration = ScoreCalibration(
            s_low=float(details["s_low"]),
            s_high=float(details["s_high"]),
            validation_normal_count=int(details["validation_normal_count"]),
            false_positive_count=int(details["false_positive_count"]),
            false_positive_rate=float(details["false_positive_rate"]),
            target_false_positive_rate=float(details["target_false_positive_rate"]),
        )
        if calibration.s_high <= calibration.s_low:
            raise ValueError("invalid Isolation Forest score bounds")
        return cls(
            n_estimators=int(metadata["n_estimators"]),
            random_state=int(metadata["random_state"]),
            model_version=str(metadata["model_version"]),
            model=model,
            calibration=calibration,
            training_rows=int(metadata["training_rows"]),
            training_provenance=metadata.get("training_provenance"),
        )


def _feature_matrix(rows: Sequence[FeatureVector]) -> np.ndarray:
    if not rows:
        raise ValueError("feature rows must not be empty")
    try:
        matrix = np.asarray([row.as_tuple() for row in rows], dtype=float)
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("all rows must contain finite x1-x4 features") from exc
    if matrix.ndim != 2 or matrix.shape[1] != len(FEATURE_ORDER) or not np.isfinite(matrix).all():
        raise ValueError("all rows must contain finite x1-x4 features")
    return matrix


def calibrate_normal_scores(scores: Sequence[float]) -> ScoreCalibration:
    """Derive the fixed 95th-percentile score bound from normal validation rows."""

    values = np.asarray(scores, dtype=float)
    if values.ndim != 1 or len(values) == 0 or not np.isfinite(values).all():
        raise ValueError("normal validation scores must be a non-empty finite sequence")
    s_low = float(np.median(values))
    q95 = float(np.quantile(values, 0.95))
    if not math.isfinite(s_low) or not math.isfinite(q95) or q95 <= s_low:
        raise ValueError("normal validation scores do not support calibration")
    s_high = s_low + (q95 - s_low) / ALERT_THRESHOLD
    normalized = np.clip((values - s_low) / (s_high - s_low), 0.0, 1.0)
    false_positive_count = int(np.count_nonzero(normalized > ALERT_THRESHOLD))
    return ScoreCalibration(
        s_low=s_low,
        s_high=s_high,
        validation_normal_count=len(values),
        false_positive_count=false_positive_count,
        false_positive_rate=false_positive_count / len(values),
    )
