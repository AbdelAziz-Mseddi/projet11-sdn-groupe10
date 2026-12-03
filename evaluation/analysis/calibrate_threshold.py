"""Compare threshold candidates on labeled development validation windows."""
from __future__ import annotations

from dataclasses import asdict
import csv
from itertools import product
from pathlib import Path

from controller.detector.features import FeatureVector
from controller.detector.threshold import ALERT_THRESHOLD, ThresholdConfig, ThresholdDetector


def compare(rows: list[dict], output: Path) -> list[dict]:
    observations = [
        (FeatureVector(**row["features"]), row["label"] == "anomaly") for row in rows
        if row["label"] in {"normal", "anomaly"} and not row["empty_window"]
    ]
    positives = sum(label for _, label in observations)
    negatives = len(observations) - positives
    if not positives or not negatives:
        raise ValueError("Threshold calibration requires normal and injected validation windows.")
    candidates = []
    for low, high, small, large in product(
        (750, 1000, 1500), (2500, 3000, 4000), (128, 192, 256), (384, 512, 640),
    ):
        cfg = ThresholdConfig(low, high, small, large)
        detector = ThresholdDetector(cfg)
        tp = fp = 0
        for vector, label in observations:
            if detector.score(vector) > ALERT_THRESHOLD:
                tp += int(label)
                fp += int(not label)
        fn = positives - tp
        candidates.append({
            **asdict(cfg), "alert_threshold": ALERT_THRESHOLD, "true_positive": tp, "false_positive": fp,
            "false_negative": fn, "true_negative": negatives - fp,
            "raw_recall": tp / positives, "raw_fpr": fp / negatives,
            "raw_f1": 2 * tp / (2 * tp + fp + fn), "within_fpr_budget": fp / negatives <= .05,
        })
    candidates.sort(key=lambda row: (not row["within_fpr_budget"], -row["raw_f1"], row["raw_fpr"]))
    with output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=candidates[0].keys())
        writer.writeheader()
        writer.writerows(candidates)
    return candidates
