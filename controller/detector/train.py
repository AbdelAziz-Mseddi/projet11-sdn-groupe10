"""Train and freeze Isolation Forest from EVA-03 train/validation partitions."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from .features import FEATURE_ORDER, FeatureVector
from .iforest import IsolationForestDetector

SPLIT_SCHEMA_VERSION = "dataset-split-1.0"
LABELS = {"normal", "anomaly", "unscorable"}


def train_from_partitions(
    train_path: str | Path,
    validation_path: str | Path,
    split_path: str | Path,
    output_path: str | Path,
) -> IsolationForestDetector:
    """Validate EVA-03 partitions, fit on normal training rows, and calibrate."""

    split = _read_split(Path(split_path))
    assignments = split["runs"]
    training_rows = _read_partition(Path(train_path), "train", assignments)
    validation_rows = _read_partition(Path(validation_path), "validation", assignments)

    training_partition_keys = {row["comparison_key"] for row in training_rows}
    validation_partition_keys = {row["comparison_key"] for row in validation_rows}
    if training_partition_keys.intersection(validation_partition_keys):
        raise ValueError("training and validation share comparison_key groups")

    train_features: list[FeatureVector] = []
    train_run_ids: set[str] = set()
    training_keys: set[str] = set()
    for row in training_rows:
        if row["empty_window"]:
            continue
        if row["label"] == "unscorable":
            continue
        if row["label"] != "normal":
            raise ValueError("Isolation Forest training partition must contain normal rows only")
        train_features.append(row["features"])
        train_run_ids.add(row["run_id"])
        training_keys.add(row["comparison_key"])
    if not train_features:
        raise ValueError("training partition contains no usable normal feature rows")

    validation_features: list[FeatureVector] = []
    validation_is_normal: list[bool] = []
    validation_run_ids: set[str] = set()
    validation_keys: set[str] = set()
    for row in validation_rows:
        if row["empty_window"] or row["label"] == "unscorable":
            continue
        is_normal = row["label"] == "normal"
        validation_features.append(row["features"])
        validation_is_normal.append(is_normal)
        if is_normal:
            validation_run_ids.add(row["run_id"])
            validation_keys.add(row["comparison_key"])
    if not validation_features or not any(validation_is_normal):
        raise ValueError("validation partition contains no usable normal feature rows")

    detector = IsolationForestDetector()
    detector.fit(train_features, validation_features, validation_is_normal)
    detector.training_provenance = {
        "split_schema_version": SPLIT_SCHEMA_VERSION,
        "split_seed": split["seed"],
        "training_run_ids": sorted(train_run_ids),
        "validation_run_ids": sorted(validation_run_ids),
        "training_comparison_keys": sorted(training_keys),
        "validation_comparison_keys": sorted(validation_keys),
        "empty_windows_excluded": True,
        "unscorable_rows_excluded": True,
    }
    artifact_path = Path(output_path)
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    detector.save(artifact_path)
    return detector


def _read_split(path: Path) -> dict[str, Any]:
    try:
        split = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read dataset split manifest: {path}") from exc
    if not isinstance(split, dict):
        raise ValueError("dataset split manifest must be a JSON object")
    if split.get("schema_version") != SPLIT_SCHEMA_VERSION:
        raise ValueError("unsupported dataset split manifest schema")
    if split.get("status") != "derived_from_completed_runs":
        raise ValueError("split manifest must be derived from completed runs")
    if split.get("test_tuning_allowed") is not False:
        raise ValueError("split manifest must prohibit test-data tuning")
    if not isinstance(split.get("seed"), str) or not split["seed"]:
        raise ValueError("split manifest must provide its seed")
    assignments = split.get("runs")
    if not isinstance(assignments, dict) or not assignments:
        raise ValueError("split manifest must assign completed runs")
    group_partitions: dict[str, str] = {}
    for run_id, assignment in assignments.items():
        partition = assignment.get("partition") if isinstance(assignment, dict) else None
        comparison_key = (
            assignment.get("comparison_key") if isinstance(assignment, dict) else None
        )
        if (
            not isinstance(run_id, str)
            or not run_id
            or not isinstance(assignment, dict)
            or not isinstance(partition, str)
            or partition not in {"train", "validation", "test"}
            or not isinstance(comparison_key, str)
            or not comparison_key
        ):
            raise ValueError("split manifest contains an invalid run assignment")
        previous_partition = group_partitions.setdefault(comparison_key, partition)
        if previous_partition != partition:
            raise ValueError("split manifest assigns a comparison_key to multiple partitions")
    return split


def _read_partition(
    path: Path,
    expected_partition: str,
    assignments: dict[str, Any],
) -> list[dict[str, Any]]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ValueError(f"cannot read {expected_partition} partition: {path}") from exc
    if not lines:
        raise ValueError(f"{expected_partition} partition is empty: {path}")

    rows: list[dict[str, Any]] = []
    unique_windows: set[tuple[str, str, float]] = set()
    for line_number, line in enumerate(lines, start=1):
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_number}: invalid JSON") from exc
        row = _validate_row(raw, path, line_number)
        assignment = assignments.get(row["run_id"])
        if assignment is None:
            raise ValueError(f"{path}:{line_number}: run_id is absent from split manifest")
        if assignment["partition"] != expected_partition:
            raise ValueError(
                f"{path}:{line_number}: run {row['run_id']} belongs to "
                f"{assignment['partition']}, not {expected_partition}"
            )
        if assignment["comparison_key"] != row["comparison_key"]:
            raise ValueError(f"{path}:{line_number}: comparison_key does not match split manifest")
        window_key = (row["run_id"], row["entity_id"], row["t_monotonic_s"])
        if window_key in unique_windows:
            raise ValueError(f"{path}:{line_number}: duplicate run/entity/window row")
        unique_windows.add(window_key)
        rows.append(row)
    return rows


def _validate_row(raw: object, path: Path, line_number: int) -> dict[str, Any]:
    prefix = f"{path}:{line_number}"
    if not isinstance(raw, dict):
        raise ValueError(f"{prefix}: dataset row must be an object")
    for key in ("run_id", "comparison_key", "entity_id"):
        if not isinstance(raw.get(key), str) or not raw[key]:
            raise ValueError(f"{prefix}: {key} must be a non-empty string")
    timestamp = _finite_number(raw.get("t_monotonic_s"))
    if timestamp is None or timestamp < 0:
        raise ValueError(f"{prefix}: t_monotonic_s must be finite and non-negative")
    label = raw.get("label")
    if not isinstance(label, str) or label not in LABELS:
        raise ValueError(f"{prefix}: label must be one of {sorted(LABELS)}")
    empty_window = raw.get("empty_window")
    if not isinstance(empty_window, bool):
        raise ValueError(f"{prefix}: empty_window must be boolean")
    raw_features = raw.get("features")
    if not isinstance(raw_features, dict) or set(raw_features) != set(FEATURE_ORDER):
        raise ValueError(f"{prefix}: features must contain exactly {FEATURE_ORDER}")
    values = []
    for name in FEATURE_ORDER:
        value = _finite_number(raw_features[name])
        if value is None:
            raise ValueError(f"{prefix}: feature {name} must be finite numeric data")
        values.append(value)
    if any(value < 0 for value in values):
        raise ValueError(f"{prefix}: features must not be negative")
    return {
        "run_id": raw["run_id"],
        "comparison_key": raw["comparison_key"],
        "entity_id": raw["entity_id"],
        "t_monotonic_s": timestamp,
        "features": FeatureVector(*values),
        "label": label,
        "empty_window": empty_window,
    }


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    return number if math.isfinite(number) else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path, default=Path("results/datasets/train.jsonl"))
    parser.add_argument(
        "--validation",
        type=Path,
        default=Path("results/datasets/validation.jsonl"),
    )
    parser.add_argument(
        "--split",
        type=Path,
        default=Path("evaluation/datasets/split.json"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("results/models/iforest.joblib"),
    )
    args = parser.parse_args()
    detector = train_from_partitions(args.train, args.validation, args.split, args.output)
    calibration = detector.calibration
    print(
        "Isolation Forest saved: "
        f"train_rows={detector.training_rows}, "
        f"validation_normal_rows={calibration.validation_normal_count}, "
        f"validation_false_positive_rate={calibration.false_positive_rate:.4f}"
    )


if __name__ == "__main__":
    main()
