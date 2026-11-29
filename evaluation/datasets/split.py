"""Create leakage-safe, whole-run dataset assignments from completed logs."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def split_runs(manifests: list[dict], seed: str = "eva03-v1") -> dict:
    groups: dict[str, list[str]] = {}
    seen_run_ids: set[str] = set()
    for manifest in manifests:
        run_id = manifest.get("run_id")
        if not isinstance(run_id, str) or not run_id.strip():
            raise ValueError("run_id absent ou invalide dans un manifeste")
        if run_id in seen_run_ids:
            raise ValueError(f"run_id dupliqué dans les manifestes : {run_id}")
        seen_run_ids.add(run_id)
        if manifest.get("status") != "completed":
            continue
        key = manifest.get("comparison_key")
        if not key:
            raise ValueError(f"comparison_key absent pour {run_id}")
        groups.setdefault(key, []).append(run_id)
    if not groups:
        raise ValueError("Aucun essai terminé : séparation impossible, aucun jeu synthétique créé.")
    if len(groups) < 3:
        raise ValueError(
            "Au moins trois groupes comparison_key sont requis pour produire "
            "des partitions train, validation et test."
        )
    # Hashing the whole comparison group keeps paired runs in the same partition.
    ordered = sorted(groups, key=lambda key: hashlib.sha256(f"{seed}:{key}".encode()).hexdigest())
    n = len(ordered)
    n_train = max(1, int(n * .6))
    n_validation = max(1, int(n * .2)) if n >= 3 else 0
    assignments = {}
    for index, key in enumerate(ordered):
        part = "train" if index < n_train else "validation" if index < n_train + n_validation else "test"
        for run_id in groups[key]:
            assignments[run_id] = {"partition": part, "comparison_key": key}
    return {"schema_version": "dataset-split-1.0", "status": "derived_from_completed_runs",
            "seed": seed, "unit": "comparison_key (whole-run groups)",
            "test_tuning_allowed": False, "runs": assignments}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("results/raw-runs"))
    parser.add_argument("--output", type=Path, default=Path("evaluation/datasets/split.json"))
    parser.add_argument("--seed", default="eva03-v1")
    args = parser.parse_args()
    manifests = [json.loads(path.read_text(encoding="utf-8"))
                 for path in args.results.glob("*/manifest.json")]
    split = split_runs(manifests, args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(split, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Répartition écrite : {len(split['runs'])} essais réels.")


if __name__ == "__main__":
    main()
