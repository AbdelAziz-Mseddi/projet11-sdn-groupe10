"""Collect pilot data and fit a provisional model using non-campaign runs."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shlex
import sys

from controller.detector.train import train_from_partitions
from evaluation.analysis.calibrate_threshold import compare
from evaluation.datasets.annotate import annotate
from evaluation.datasets.prepare import prepare
from evaluation.runner.run import execute, repository_revision

ROOT = Path(__file__).resolve().parents[2]


def development_plan(campaign_plan: dict) -> dict:
    templates = {
        row["profile"]: row for row in campaign_plan["runs"]
        if row["strategy"] == "Q" and row["repetition"] == 1
    }
    runs = []
    train = [("N", rate, size) for rate in (800000, 1200000, 1600000, 2000000, 2400000)
             for size in (800, 1200)]
    validation = [("N", rate, 1200) for rate in (1000000, 1500000, 2000000, 2200000)]
    validation.extend((profile, rate, 1200) for profile in ("F6", "F12", "I", "D") for rate in (1800000, 2000000))
    for partition, settings in (("train", train), ("validation", validation)):
        for number, (profile, rate, size) in enumerate(settings, 1):
            key = f"DEV-{partition}-{number:02d}"
            runs.append({
                **templates[profile], "batch": "DEV", "run_id": key, "comparison_key": key,
                "comparator_run_id": None, "repetition": number,
                "development_partition": partition, "service_bps": rate, "service_payload_bytes": size,
            })
    return {**campaign_plan, "runs": runs}


def write_json(path: Path, content: dict) -> None:
    path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")


def run(results: Path) -> None:
    if os.geteuid() != 0:
        raise SystemExit("Run the development series as root in the dedicated Mininet VM.")
    canonical = json.loads((ROOT / "evaluation/plan.json").read_text(encoding="utf-8"))
    plan = development_plan(canonical)
    results.mkdir(parents=True, exist_ok=True)
    plan_path = results / "development-plan.json"
    if plan_path.exists():
        if json.loads(plan_path.read_text(encoding="utf-8")) != plan:
            raise SystemExit("The existing development plan differs from the checkout.")
    else:
        write_json(plan_path, plan)
    revision = repository_revision()
    adapter = f"{shlex.quote(sys.executable)} -m evaluation.runner.mininet_d_adapter"
    hooks = {f"{action}_command": f"{adapter} {action}" for action in ("prepare", "start", "inject", "recover", "stop")}
    assignments = {}
    for row in plan["runs"]:
        run_id = row["run_id"]
        path = results / run_id
        if not path.exists():
            execute(argparse.Namespace(plan=plan_path, results=results, run_id=run_id,
                                       campaign_traffic=True, model=None, **hooks))
        manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
        if (manifest["status"] != "completed" or manifest["repository_revision"] != revision
                or any(manifest.get(key) != value for key, value in row.items() if key != "status")):
            raise SystemExit(f"{run_id} requires review before continuing; its archive is preserved.")
        annotate(path)
        assignments[run_id] = {"partition": row["development_partition"], "comparison_key": row["comparison_key"]}
        print(f"{run_id}: completed and annotated", flush=True)
    split_path = results / "split.json"
    write_json(split_path, {
        "schema_version": "dataset-split-1.0", "status": "derived_from_completed_runs",
        "seed": "g10-development-v1", "test_tuning_allowed": False, "runs": assignments,
    })
    partitions = prepare(results, split_path)
    train_path = results / "train.jsonl"
    validation_path = results / "validation.jsonl"
    for name, path in (("train", train_path), ("validation", validation_path)):
        path.write_text("".join(json.dumps(row) + "\n" for row in partitions[name]), encoding="utf-8")
    compare(partitions["validation"], results / "threshold-candidates.csv")
    model = train_from_partitions(train_path, validation_path, split_path, results / "iforest-provisoire.joblib")
    print(f"Provisional model trained. Validation FPR: {model.calibration.false_positive_rate:.4f}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    run(parser.parse_args().results)


if __name__ == "__main__":
    main()
