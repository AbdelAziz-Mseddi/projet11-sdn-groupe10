"""Validate out-of-campaign calibration and prepare the INT-05 detector inputs."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import shutil

from controller.detector.features import FeatureVector
from controller.detector.iforest import IsolationForestDetector
from controller.detector.threshold import ALERT_THRESHOLD, ThresholdConfig, ThresholdDetector
from evaluation.analysis.calibrate_threshold import compare
from evaluation.datasets.prepare import read_jsonl
from evaluation.runner.development import development_plan
from evaluation.runner.run import repository_revision

ROOT = Path(__file__).resolve().parents[2]


def require(condition, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(dev: Path, output: Path) -> dict:
    campaign = json.loads((ROOT / "evaluation/plan.json").read_text())
    plan = json.loads((dev / "development-plan.json").read_text())
    require(plan == development_plan(campaign), "development plan differs from the intended 10+12 runs")
    split = json.loads((dev / "split.json").read_text())
    assignments = {
        row["run_id"]: {"partition": row["development_partition"], "comparison_key": row["comparison_key"]}
        for row in plan["runs"]
    }
    require(split["runs"] == assignments and split["test_tuning_allowed"] is False,
            "invalid development partition manifest")
    require(not set(assignments).intersection(row["run_id"] for row in campaign["runs"]),
            "development and campaign identifiers overlap")

    source_revisions = set()
    for row in plan["runs"]:
        run = dev / row["run_id"]
        receipt = json.loads((run / "manifest.json").read_text())
        owner = json.loads((run / "raw/mininet-adapter-status.json").read_text())
        require(receipt["status"] == owner["status"] == "completed"
                and receipt["traffic_mode"] == "campaign_udp"
                and all(receipt[key] == value for key, value in row.items() if key != "status"),
                f"unusable development run: {row['run_id']}")
        require((run / "raw/ground-truth.jsonl").stat().st_size > 0, f"ground truth missing: {row['run_id']}")
        source_revisions.add(receipt["repository_revision"])
    require(len(source_revisions) == 1, "mixed execution revisions in development series")

    validation = read_jsonl(dev / "validation.jsonl")
    training = read_jsonl(dev / "train.jsonl")
    for name, rows in (("train", training), ("validation", validation)):
        require(bool(rows) and all(assignments.get(row["run_id"]) == {
            "partition": name, "comparison_key": row["comparison_key"]} for row in rows), f"invalid {name} rows")
    usable_train = [row for row in training if not row["empty_window"] and row["label"] != "unscorable"]
    require(bool(usable_train) and all(row["label"] == "normal" for row in usable_train),
            "model training contains non-normal rows")
    usable = [row for row in validation if not row["empty_window"] and row["label"] in {"normal", "anomaly"}]
    by_label = Counter(row["label"] for row in usable)
    require(by_label["normal"] and by_label["anomaly"], "validation needs normal and injected windows")

    source_model = dev / "iforest-provisoire.joblib"
    model = IsolationForestDetector.load(source_model)
    metadata = model.metadata()
    provenance = metadata["training_provenance"]
    require(model.training_rows == len(usable_train) and set(provenance["training_run_ids"])
            == {row["run_id"] for row in usable_train}, "model does not match normal training provenance")
    require(set(provenance["validation_run_ids"]) == {row["run_id"] for row in usable if row["label"] == "normal"},
            "model does not match normal validation provenance")
    cal = model.calibration
    require(cal is not None and model.model is not None, "model has no usable calibration")
    matrix = [FeatureVector(**row["features"]).as_tuple() for row in usable]
    raw = -model.model.score_samples(matrix)
    norm = (raw - cal.s_low) / (cal.s_high - cal.s_low)
    require(all(math.isfinite(float(value)) for value in norm), "model returned a non-finite validation score")
    ml_fps = sum(label["label"] == "normal" and score > ALERT_THRESHOLD for label, score in zip(usable, norm, strict=True))
    ml_tps = sum(label["label"] == "anomaly" and score > ALERT_THRESHOLD for label, score in zip(usable, norm, strict=True))
    require(cal.validation_normal_count == by_label["normal"] and cal.false_positive_count == ml_fps,
            "recomputed Isolation Forest false positives differ from the calibration receipt")
    require(ml_fps <= math.ceil(.05 * by_label["normal"]) and ml_tps > 0,
            "Isolation Forest exceeds the 5% normal-window budget or detected no injected window")

    output.mkdir(parents=True, exist_ok=False)
    candidates = compare(validation, output / "threshold-candidates.csv")
    acceptable = [row for row in candidates if row["within_fpr_budget"] and row["true_positive"] > 0]
    require(bool(acceptable), "no threshold candidate meets the validation budget and detects injected traffic")
    defaults = ThresholdConfig()
    fields = ("t_low_pps", "t_high_pps", "size_small_bytes", "size_large_bytes")
    selected = min(acceptable, key=lambda row: (
        -row["raw_f1"], row["raw_fpr"], sum(abs(row[key] - getattr(defaults, key)) / getattr(defaults, key) for key in fields),
    ))
    cfg = ThresholdConfig(**{key: selected[key] for key in fields}, model_version="thr-int05-v1")
    detector = ThresholdDetector(cfg)
    scores = [detector.score(FeatureVector(**row["features"])) for row in usable]
    require(sum(row["label"] == "anomaly" and score > ALERT_THRESHOLD
                for row, score in zip(usable, scores, strict=True)) == selected["true_positive"],
            "chosen threshold settings could not reproduce validation counts")

    threshold_path = output / "thresholds.json"
    threshold_path.write_text(json.dumps(asdict(cfg), indent=2) + "\n")
    model_path = output / "iforest.joblib"
    shutil.copyfile(source_model, model_path)
    report = {
        "status": "calibration_validated", "validation_scope": "development runs only",
        "campaign_revision": repository_revision(), "development_revision": next(iter(source_revisions)),
        "run_counts": dict(Counter(row["development_partition"] for row in plan["runs"])),
        "validation_windows": dict(by_label), "threshold_selection": selected,
        "iforest": {**metadata, "true_positive_count": int(ml_tps)},
        "threshold_sha256": digest(threshold_path), "model_sha256": digest(model_path),
    }
    (output / "validation-int05.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2), flush=True)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    validate(args.development, args.output)


if __name__ == "__main__":
    main()
