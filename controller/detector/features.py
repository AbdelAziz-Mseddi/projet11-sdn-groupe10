"""Build the shared threshold and Isolation Forest feature vector."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Mapping

MAX_SNAPSHOT_AGE_S = 6.0
FEATURE_ORDER = ("x1", "x2", "x3", "x4")
METRIC_SCHEMA_VERSION = "collective-1.1"


@dataclass(frozen=True)
class FeatureVector:
    x1: float
    x2: float
    x3: float
    x4: float | None

    def as_tuple(self) -> tuple[float, float, float, float]:
        if self.x4 is None:
            raise ValueError("x4 is unavailable for the first observation")
        return self.x1, self.x2, self.x3, self.x4


@dataclass(frozen=True)
class FeatureResult:
    features: FeatureVector | None
    valid: bool
    empty_window: bool
    reason: str | None = None


@dataclass
class FeatureBuilder:
    """Translate MetricSnapshot records without using scenario or host identity."""

    max_age_s: float = MAX_SNAPSHOT_AGE_S
    _previous_bps: dict[str, tuple[float, float]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if (
            isinstance(self.max_age_s, bool)
            or not isinstance(self.max_age_s, (int, float))
            or not math.isfinite(self.max_age_s)
            or self.max_age_s <= 0
        ):
            raise ValueError("max_age_s must be finite and positive")

    def build(self, snapshot: Mapping[str, object], now_s: float) -> FeatureResult:
        entity_id = snapshot.get("entity_id")
        if not isinstance(entity_id, str) or not entity_id:
            raise ValueError("MetricSnapshot.entity_id must be a non-empty string")
        if isinstance(now_s, bool) or not isinstance(now_s, (int, float)) or not math.isfinite(now_s):
            raise ValueError("now_s must be finite")

        t_monotonic_s = _finite_number(snapshot.get("t_monotonic_s"))
        window_s = _finite_number(snapshot.get("window_s"))
        if t_monotonic_s is None or window_s is None or window_s <= 0:
            return self._invalid(entity_id, "invalid_timestamp_or_window")
        age_s = now_s - t_monotonic_s
        if age_s < 0:
            return self._invalid(entity_id, "future_snapshot")
        if age_s > self.max_age_s:
            return self._invalid(entity_id, "stale_snapshot")
        if snapshot.get("schema_version") != METRIC_SCHEMA_VERSION:
            return self._invalid(entity_id, "unsupported_schema_version")
        if snapshot.get("valid") is not True:
            return self._invalid(entity_id, "metric_snapshot_invalid")

        flags = snapshot.get("quality_flags")
        if not isinstance(flags, (list, tuple)) or any(not isinstance(flag, str) for flag in flags):
            return self._invalid(entity_id, "invalid_quality_flags")
        empty_window = "empty_window" in flags

        data_pps = _finite_number(snapshot.get("data_pps"))
        data_bps = _finite_number(snapshot.get("data_bps"))
        mean_packet_bytes = _finite_number(snapshot.get("mean_packet_bytes"))
        if data_pps is None or data_bps is None or data_pps < 0 or data_bps < 0:
            return self._invalid(entity_id, "missing_or_invalid_data_rate")
        if empty_window:
            if data_pps != 0 or data_bps != 0:
                return self._invalid(entity_id, "inconsistent_empty_window")
            mean_packet_bytes = 0.0
        elif mean_packet_bytes is None or mean_packet_bytes < 0:
            return self._invalid(entity_id, "missing_or_invalid_packet_size")

        previous = self._previous_bps.get(entity_id)
        if previous is not None and t_monotonic_s <= previous[0]:
            return self._invalid(entity_id, "non_increasing_timestamp")
        delta_bps = None if previous is None else abs(data_bps - previous[1])
        self._previous_bps[entity_id] = (t_monotonic_s, data_bps)

        features = FeatureVector(
            x1=data_pps,
            x2=data_bps / 8.0,
            x3=mean_packet_bytes,
            x4=delta_bps,
        )
        return FeatureResult(features, True, empty_window)

    def reset(self, entity_id: str) -> None:
        self._previous_bps.pop(entity_id, None)

    def _invalid(self, entity_id: str, reason: str) -> FeatureResult:
        self.reset(entity_id)
        return FeatureResult(None, False, False, reason)


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    return number if math.isfinite(number) else None
