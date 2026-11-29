"""Build offline, whole-run feature datasets using the DET production feature code.

Ground truth is a separate offline annotation, never a detector input. See the
schema documented in evaluation/datasets/README.md.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def label_for(row: dict, annotations: list[dict]) -> str | None:
    matches = [a for a in annotations
               if a.get("run_id") == row.get("run_id")
               and a.get("entity_id") == row.get("entity_id")
               and isinstance(a.get("t_start_s"), (int, float))
               and isinstance(a.get("t_end_s"), (int, float))
               and a["t_start_s"] <= row.get("t_monotonic_s", -1) <= a["t_end_s"]]
    if not matches:
        return None
    matches.sort(key=lambda a: a["t_start_s"])
    labels = {a.get("label") for a in matches}
    if len(labels) != 1 or not labels <= {"normal", "anomaly", "unscorable"}:
        raise ValueError(f"conflicting/invalid ground truth for {row.get('run_id')} {row.get('entity_id')}")
    return next(iter(labels))


def prepare(results: Path, split_path: Path) -> dict[str, list[dict]]:
    try:
        from controller.detector.features import FeatureBuilder
    except ImportError as exc:
        raise RuntimeError(
            "EVA-03 dépend de controller.detector.features (DET-01, PR #8) et des "
            "dépendances de requirements-dev.txt; intégrer DET-01 puis installer ces dépendances."
        ) from exc
    split = json.loads(split_path.read_text(encoding="utf-8"))
    assignment = split["runs"]
    builders: dict[str, FeatureBuilder] = defaultdict(FeatureBuilder)
    output: dict[str, list[dict]] = {name: [] for name in ("train", "validation", "test")}
    for manifest_path in sorted(results.glob("*/manifest.json")):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        run_id = manifest.get("run_id")
        destination = assignment.get(run_id)
        if manifest.get("status") != "completed" or destination is None:
            continue
        annotations = read_jsonl(manifest_path.parent / "raw" / "ground-truth.jsonl")
        metrics = read_jsonl(manifest_path.parent / "raw" / "metrics.jsonl")
        metrics.sort(key=lambda r: (r.get("t_monotonic_s", -1), r.get("entity_id", "")))
        builder = FeatureBuilder()
        for metric in metrics:
            t = metric.get("t_monotonic_s")
            if not isinstance(t, (int, float)):
                continue
            result = builder.build(metric, float(t))
            if not result.valid or result.features is None or result.features.x4 is None:
                continue
            vector = result.features
            label = label_for(metric, annotations)
            output[destination["partition"]].append({
                "run_id": run_id,
                "comparison_key": destination["comparison_key"],
                "entity_id": metric["entity_id"],
                "t_monotonic_s": metric["t_monotonic_s"],
                "features": {"x1": vector.x1, "x2": vector.x2,
                             "x3": vector.x3, "x4": vector.x4},
                "label": label,
                "empty_window": result.empty_window,
            })
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("results/raw-runs"))
    parser.add_argument("--split", type=Path, default=Path("evaluation/datasets/split.json"))
    parser.add_argument("--output", type=Path, default=Path("results/datasets"))
    args = parser.parse_args()
    datasets = prepare(args.results, args.split)
    if not any(datasets.values()):
        raise SystemExit("Aucune fenêtre valide issue d’essais réels; aucun dataset n’a été créé.")
    if any(row["label"] is None for rows in datasets.values() for row in rows):
        raise SystemExit("Étiquetage hors ligne incomplet; aucune partition n’a été exportée.")
    args.output.mkdir(parents=True, exist_ok=True)
    for partition, rows in datasets.items():
        target = args.output / f"{partition}.jsonl"
        target.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    print("Datasets construits depuis des runs terminés et des labels hors ligne.")


if __name__ == "__main__":
    main()
