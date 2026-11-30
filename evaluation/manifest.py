"""Reproducible EVA-01 plan generation for the 150-run campaign."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def campaign_hash(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.name.encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def build_plan(root: Path = ROOT) -> dict:
    benchmark_path = root / "config" / "benchmarks.json"
    topology_path = root / "config" / "topology.json"
    benchmarks = json.loads(benchmark_path.read_text(encoding="utf-8"))
    # CTL's MetricSnapshot.config_hash is the short SHA-256 of the exact
    # topology.json bytes. Keep that contract value separate from the wider
    # fingerprint of the experiment plan.
    config_hash = "sha256:" + hashlib.sha256(topology_path.read_bytes()).hexdigest()[:16]
    runs: list[dict] = []
    shared: dict[tuple[str, str, int], str] = {}

    def add(batch: str, strategy: str, profile: str, repetition: int,
            comparator: str | None = None) -> str:
        detector_id = "none" if strategy == "Q" else "iforest" if strategy == "RDML30" else "threshold"
        run_id = f"{batch}-{strategy}-{profile}-r{repetition:02d}"
        runs.append({
            "run_id": run_id, "batch": batch, "strategy": strategy,
            "detector_id": detector_id, "profile": profile, "repetition": repetition,
            "duration_s": benchmarks["run_duration_s"],
            "config_hash": config_hash,
            "comparison_key": f"{profile}-r{repetition:02d}",
            "comparator_run_id": comparator,
            "status": "planned",
        })
        return run_id

    repetitions = benchmarks["repetitions"]
    for strategy in benchmarks["B1"]["strategies"]:
        for profile in benchmarks["B1"]["profiles"]:
            for repetition in range(1, repetitions + 1):
                run_id = add("B1", strategy, profile, repetition)
                shared[(strategy, profile, repetition)] = run_id
    for profile in benchmarks["B2"]["profiles"]:
        for repetition in range(1, repetitions + 1):
            comparator = shared[("RD30", profile, repetition)]
            add("B2", benchmarks["B2"]["strategies"][0], profile,
                repetition, comparator)
    for strategy in benchmarks["B3"]["strategies"]:
        for profile in benchmarks["B3"]["profiles"]:
            for repetition in range(1, repetitions + 1):
                comparator = shared[("RD30", profile, repetition)]
                add("B3", strategy, profile, repetition, comparator)

    assert len(runs) == benchmarks["unique_runs"]
    assert len({row["run_id"] for row in runs}) == len(runs)
    return {
        "schema_version": "evaluation-plan-1.0",
        "status": "planned_not_executed",
        "config_hash": config_hash,
        "campaign_hash": campaign_hash([benchmark_path, topology_path]),
        "detector_protocol": {
            "alert_threshold": 0.6,
            "confirmation_windows": 2,
            "threshold_initial_parameters": {
                "t_low_pps": 1000, "t_high_pps": 3000,
                "size_small_bytes": 128, "size_large_bytes": 512,
                "model_version": "thr-1", "status": "initial_not_calibrated_on_campaign"
            },
            "iforest_parameters": {
                "n_estimators": 200, "max_samples": "auto", "contamination": "auto",
                "random_state": 42, "normal_validation_target_false_positive_rate": 0.05,
                "status": "parameters_proposed_model_artifact_not_available"
            }
        },
        "timebase": "runner_elapsed_seconds",
        "timeline_s": {
            "warmup": [0, benchmarks["warmup_s"]],
            "reference": [benchmarks["warmup_s"], benchmarks["warmup_s"] + benchmarks["reference_s"]],
            "event": [benchmarks["event_start_s"], benchmarks["event_end_s"]],
            "recovery": [benchmarks["event_end_s"], benchmarks["run_duration_s"]],
        },
        "runs": runs,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation" / "plan.json")
    args = parser.parse_args()
    plan = build_plan()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with args.output.with_suffix(".csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(plan["runs"][0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(plan["runs"])
    print(f"Plan écrit : {args.output} ({len(plan['runs'])} essais planifiés, aucune exécution).")


if __name__ == "__main__":
    main()
