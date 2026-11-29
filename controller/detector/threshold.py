"""Reference anomaly detector using packet-rate and mean-size thresholds."""

from __future__ import annotations

from dataclasses import dataclass
import math

from .features import FeatureVector

ALERT_THRESHOLD = 0.6
CONFIRMATION_WINDOWS = 2


def _clip01(value: float) -> float:
    return min(max(value, 0.0), 1.0)


@dataclass(frozen=True)
class ThresholdConfig:
    t_low_pps: float = 1000.0
    t_high_pps: float = 3000.0
    size_small_bytes: float = 128.0
    size_large_bytes: float = 512.0
    model_version: str = "thr-1"

    def __post_init__(self) -> None:
        values = (
            self.t_low_pps,
            self.t_high_pps,
            self.size_small_bytes,
            self.size_large_bytes,
        )
        if any(not math.isfinite(value) for value in values):
            raise ValueError("threshold parameters must be finite")
        if self.t_low_pps < 0 or self.size_small_bytes < 0:
            raise ValueError("threshold parameters must not be negative")
        if self.t_high_pps <= self.t_low_pps:
            raise ValueError("t_high_pps must be greater than t_low_pps")
        if self.size_large_bytes <= self.size_small_bytes:
            raise ValueError("size_large_bytes must be greater than size_small_bytes")
        if not self.model_version:
            raise ValueError("model_version must not be empty")


@dataclass(frozen=True)
class ThresholdDetector:
    config: ThresholdConfig = ThresholdConfig()
    detector_id: str = "threshold"

    @property
    def model_version(self) -> str:
        return self.config.model_version

    def score(self, features: FeatureVector) -> float:
        z_pps = _clip01(
            (features.x1 - self.config.t_low_pps)
            / (self.config.t_high_pps - self.config.t_low_pps)
        )
        z_size = _clip01(
            (self.config.size_large_bytes - features.x3)
            / (self.config.size_large_bytes - self.config.size_small_bytes)
        )
        return _clip01(z_pps * (0.6 + 0.4 * z_size))
