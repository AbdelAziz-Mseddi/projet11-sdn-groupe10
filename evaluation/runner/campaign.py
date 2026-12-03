"""Run the frozen campaign serially in the dedicated Mininet VM."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import sys

from evaluation.datasets.annotate import annotate
from evaluation.runner.run import execute, repository_revision

ROOT = Path(__file__).resolve().parents[2]


def run(args: argparse.Namespace) -> None:
    if os.geteuid() != 0:
        raise SystemExit("Run the campaign as root inside the dedicated Mininet VM.")
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    plan_hash = hashlib.sha256(args.plan.read_bytes()).hexdigest()
    model = args.model.resolve(strict=True)
    model_hash = hashlib.sha256(model.read_bytes()).hexdigest()
    revision = repository_revision()
    if revision is None:
        raise SystemExit("The campaign requires a versioned checkout.")
    canonical_plan = ROOT / "evaluation/plan.json"
    if args.plan.read_bytes() != canonical_plan.read_bytes():
        raise SystemExit("The campaign requires the versioned evaluation plan.")
    frozen = {"revision": revision, "plan_sha256": plan_hash, "model_sha256": model_hash}
    args.results.mkdir(parents=True, exist_ok=True)
    freeze_path = args.results / "freeze.json"
    try:
        with freeze_path.open("x", encoding="utf-8") as stream:
            json.dump(frozen, stream, indent=2)
            stream.write("\n")
    except FileExistsError:
        if json.loads(freeze_path.read_text(encoding="utf-8")) != frozen:
            raise SystemExit("The checkout, plan or model differs from the frozen campaign.")

    adapter = f"{shlex.quote(sys.executable)} -m evaluation.runner.mininet_d_adapter"
    hooks = {f"{action}_command": f"{adapter} {action}" for action in ("prepare", "start", "inject", "recover", "stop")}
    for row in plan["runs"]:
        path = args.results / row["run_id"]
        if path.exists():
            receipt = path / "manifest.json"
            if not receipt.is_file():
                raise SystemExit(f"Incomplete archive at {path}. Inspect it before resuming.")
            manifest = json.loads(receipt.read_text(encoding="utf-8"))
            if (manifest.get("repository_revision") != revision or manifest.get("plan_hash") != plan_hash
                    or manifest.get("model_sha256") != model_hash or manifest.get("run_id") != row["run_id"]
                    or manifest.get("status") != "completed"):
                raise SystemExit(f"Run {row['run_id']} requires review. Its archive was preserved.")
        else:
            path = execute(argparse.Namespace(
                plan=args.plan, run_id=row["run_id"], results=args.results,
                campaign_traffic=True, model=model, capture="control", **hooks,
            ))
            manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
            if manifest["status"] != "completed":
                raise SystemExit(f"Run {row['run_id']} failed: {manifest.get('error')}")
        annotate(path)
        print(f"{row['run_id']} completed and annotated", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=ROOT / "evaluation/plan.json")
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
