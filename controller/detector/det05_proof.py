"""Synthetic, reproducible DET-05 integration proof.

Run with ``python -m controller.detector.det05_proof``. Both detectors receive
each identical MetricSnapshot through DetectionService. The risk comparison
uses three independent memories: active plus observation, active only, and no
anomaly. A confirmed observation-only probe verifies the role gate directly.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from controller.detector import DetectionService, FeatureVector, IsolationForestDetector
from controller.qos.catalog import load_topology
from controller.risk import RiskQosService


def _forest() -> IsolationForestDetector:
    # Explicitly synthetic, deterministic training data for an executable
    # wiring proof. It is not a production-calibrated artifact.
    training = [
        FeatureVector(100.0 + i, 1000.0 + i, 900.0 + i, float(i + 1))
        for i in range(40)
    ]
    validation = [
        FeatureVector(105.0 + i, 1005.0 + i, 905.0 + i, float(i + 2))
        for i in range(40)
    ]
    detector = IsolationForestDetector()
    detector.fit(training, validation, [True] * 40)
    return detector


def _metric(t: float, config_hash: str) -> dict[str, Any]:
    pps, bps = 5000.0, 3_000_000.0
    return {
        "schema_version": "collective-1.1", "run_id": "synthetic-det05-proof",
        "config_hash": config_hash, "entity_id": "s2->s4", "link_id": "L24",
        "direction": "s2>s4", "t_monotonic_s": t, "window_s": 2.0,
        "data_bps": bps, "data_pps": pps, "mean_packet_bytes": bps / 8 / pps,
        "flow_bps": bps, "delay_ms": 2.0, "utilization": 0.3,
        "loss_ratio": 0.0, "data_valid": True, "qos_valid": True,
        "valid": True, "quality_flags": [],
    }


def run_proof() -> dict[str, Any]:
    _, config_hash = load_topology()
    detection = DetectionService(iforest=_forest())
    with_observation = RiskQosService("RD30", run_id="synthetic-det05-proof", config_hash=config_hash)
    active_only = RiskQosService("RD30", run_id="synthetic-det05-proof", config_hash=config_hash)
    baseline = RiskQosService("RD30", run_id="synthetic-det05-proof", config_hash=config_hash)
    windows = []

    # Supply the previous valid sample so x4 exists on every scored window.
    # This warm-up is excluded from the paired comparison and risk memories.
    detection.feature_builder.build(_metric(0.0, config_hash), now_s=0.0)

    for t in (2.0, 4.0):
        metric = _metric(t, config_hash)
        batch = detection.process(metric, now_s=t)
        for service in (with_observation, active_only, baseline):
            service.on_metric(metric, now_s=t)
        # Both published records inherit the exact same run/entity/window.
        assert batch.active["t_monotonic_s"] == batch.observation["t_monotonic_s"] == t
        assert batch.active["entity_id"] == batch.observation["entity_id"] == metric["entity_id"]
        assert batch.active["valid"] and batch.observation["valid"]
        with_observation.on_anomaly(batch.active, t)
        active_only.on_anomaly(batch.active, t)
        # Counterfactual control: same valid active records, but no alert.
        baseline_active = {
            **batch.active,
            "raw_score": 0.0,
            "normalized_score": 0.0,
            "confirmed": False,
        }
        baseline.on_anomaly(baseline_active, t)

        # Even a confirmed observation is excluded from risk by its role.
        observation_probe = {
            **batch.observation,
            "valid": True,
            "raw_score": 1.0,
            "normalized_score": 1.0,
            "confirmed": True,
        }
        with_observation.on_anomaly(observation_probe, t)
        windows.append({
            "metric_snapshot": metric,
            "active": batch.active,
            "observation": batch.observation,
            "observation_role_gate_probe": observation_probe,
            "stage_durations_ms": batch.stage_durations_ms,
        })

    actual_view = with_observation.tick(4.0)
    active_view = active_only.tick(4.0)
    baseline_view = baseline.tick(4.0)
    actual_risk = actual_view.risk.links["s2->s4"]["risk"]
    active_risk = active_view.risk.links["s2->s4"]["risk"]
    baseline_risk = baseline_view.risk.links["s2->s4"]["risk"]
    assert actual_risk == active_risk
    assert actual_risk > baseline_risk
    assert with_observation.observations_ignored == 2

    return {
        "proof": "DET-05",
        "classification": "synthetic wiring proof; not production detector evaluation",
        "run_id": "synthetic-det05-proof",
        "config_hash": config_hash,
        "same_windows": True,
        "window_count": len(windows),
        "windows": windows,
        "risk_effect": {
            "active_plus_observation": actual_risk,
            "active_only": active_risk,
            "no_anomaly_baseline": baseline_risk,
            "observations_ignored": with_observation.observations_ignored,
            "active_output_changes_risk": actual_risk > baseline_risk,
            "observation_output_changes_risk": actual_risk != active_risk,
        },
        "stage_timing_unit": "ms",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write proof JSON (stdout by default)")
    args = parser.parse_args()
    result = run_proof()
    rendered = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
