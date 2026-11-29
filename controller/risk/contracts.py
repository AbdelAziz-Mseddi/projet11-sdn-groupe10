"""Input checks for the records consumed by the risk memory (collective-1.1).

The JSON schemas in ``contracts/`` stay the reference; these checks repeat the
rules the memory relies on so that a bad record raises ``ContractError``
*before* any state is changed, without a runtime dependency on ``jsonschema``.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Mapping

SCHEMA_VERSION = "collective-1.1"
ALERT_THRESHOLD = 0.6  # confirmed=true requires normalized_score > 0.6


class ContractError(ValueError):
    """A record does not follow the shared contract; nothing was mutated."""


@dataclass(frozen=True)
class Anomaly:
    run_id: str
    config_hash: str
    entity_id: str
    t: float
    detector_id: str
    model_version: str
    role: str
    normalized_score: float | None
    confirmed: bool
    valid: bool

    @property
    def alert(self) -> float:
        """``A(t)``: the score if the detector confirmed it, otherwise 0."""

        return float(self.normalized_score) if self.confirmed else 0.0


def _text(record: Mapping[str, object], key: str, name: str) -> str:
    value = record.get(key)
    if not isinstance(value, str) or not value:
        raise ContractError(f"{name}.{key} must be a non-empty string")
    return value


def _time(record: Mapping[str, object], key: str, name: str) -> float:
    value = record.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ContractError(f"{name}.{key} must be a finite number >= 0")
    return float(value)


def _bool(record: Mapping[str, object], key: str, name: str) -> bool:
    value = record.get(key)
    if not isinstance(value, bool):
        raise ContractError(f"{name}.{key} must be a boolean")
    return value


def parse_anomaly(record: Mapping[str, object]) -> Anomaly:
    name = "AnomalySnapshot"
    if record.get("schema_version") != SCHEMA_VERSION:
        raise ContractError(f"{name}.schema_version must be {SCHEMA_VERSION}")
    detector_id = _text(record, "detector_id", name)
    if detector_id not in {"threshold", "iforest"}:
        raise ContractError(f"{name}.detector_id must be threshold or iforest")
    role = _text(record, "role", name)
    if role not in {"active", "observation"}:
        raise ContractError(f"{name}.role must be active or observation")
    valid = _bool(record, "valid", name)
    confirmed = _bool(record, "confirmed", name)
    score = record.get("normalized_score")
    if score is not None and (
        isinstance(score, bool) or not isinstance(score, (int, float))
        or not math.isfinite(score) or not 0.0 <= score <= 1.0
    ):
        raise ContractError(f"{name}.normalized_score must be in [0, 1] or null")
    if not valid and (score is not None or record.get("raw_score") is not None or confirmed):
        raise ContractError(f"{name}: valid=false requires null scores and confirmed=false")
    if valid and score is None:
        raise ContractError(f"{name}: valid=true requires a normalized_score")
    if confirmed and not (score is not None and score > ALERT_THRESHOLD):
        raise ContractError(f"{name}: confirmed=true requires normalized_score > {ALERT_THRESHOLD}")
    return Anomaly(
        run_id=_text(record, "run_id", name),
        config_hash=_text(record, "config_hash", name),
        entity_id=_text(record, "entity_id", name),
        t=_time(record, "t_monotonic_s", name),
        detector_id=detector_id,
        model_version=_text(record, "model_version", name),
        role=role,
        normalized_score=None if score is None else float(score),
        confirmed=confirmed,
        valid=valid,
    )


METRIC_NUMBERS = (
    "data_bps", "data_pps", "mean_packet_bytes", "flow_bps", "delay_ms",
    "utilization", "loss_ratio",
)


def check_metric(record: Mapping[str, object]) -> None:
    """Structural checks of a ``MetricSnapshot`` before its cost is computed."""

    name = "MetricSnapshot"
    if record.get("schema_version") != SCHEMA_VERSION:
        raise ContractError(f"{name}.schema_version must be {SCHEMA_VERSION}")
    for key in ("run_id", "config_hash", "entity_id", "link_id", "direction"):
        _text(record, key, name)
    _time(record, "t_monotonic_s", name)
    window = record.get("window_s")
    if isinstance(window, bool) or not isinstance(window, (int, float)) or not window > 0:
        raise ContractError(f"{name}.window_s must be > 0")
    for key in METRIC_NUMBERS:
        value = record.get(key)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise ContractError(f"{name}.{key} must be a finite number >= 0 or null")
    for key in ("utilization", "loss_ratio"):
        value = record.get(key)
        if value is not None and value > 1:
            raise ContractError(f"{name}.{key} must be <= 1")
    for key in ("data_valid", "qos_valid", "valid"):
        _bool(record, key, name)
    flags = record.get("quality_flags")
    if not isinstance(flags, list) or not all(isinstance(f, str) and f for f in flags):
        raise ContractError(f"{name}.quality_flags must be a list of strings")
