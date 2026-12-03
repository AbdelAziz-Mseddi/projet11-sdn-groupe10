"""Run the frozen campaign serially in the dedicated Mininet VM."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
import math
import os
from pathlib import Path
import shlex
import subprocess
import sys

from evaluation.datasets.annotate import annotate
from evaluation.runner.run import execute, repository_revision
from controller.risk.strategy import strategy

ROOT = Path(__file__).resolve().parents[2]


def run(args: argparse.Namespace) -> None:
    if os.geteuid() != 0:
        raise SystemExit("Run the campaign as root inside the dedicated Mininet VM.")
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    plan_hash = hashlib.sha256(args.plan.read_bytes()).hexdigest()
    model = args.model.resolve(strict=True)
    model_hash = hashlib.sha256(model.read_bytes()).hexdigest()
    thresholds = args.threshold_config.resolve(strict=True)
    threshold_hash = hashlib.sha256(thresholds.read_bytes()).hexdigest()
    revision = repository_revision()
    if revision is None:
        raise SystemExit("The campaign requires a versioned checkout.")
    canonical_plan = ROOT / "evaluation/plan.json"
    if args.plan.read_bytes() != canonical_plan.read_bytes():
        raise SystemExit("The campaign requires the versioned evaluation plan.")
    if not math.isfinite(args.nominal_service_bps) or args.nominal_service_bps <= 0:
        raise SystemExit("A positive measured nominal service rate is required.")
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip():
        raise SystemExit("The campaign requires a clean checkout.")
    topology_path = ROOT / "config/topology.json"
    topology_bytes = topology_path.read_bytes()
    topology = json.loads(topology_bytes)
    versions = subprocess.check_output([sys.executable, "-m", "pip", "freeze"], text=True).splitlines()
    frozen = {
        "revision": revision, "plan_sha256": plan_hash, "model_sha256": model_hash,
        "threshold_sha256": threshold_hash, "thresholds": json.loads(thresholds.read_text()),
        "topology_sha256": hashlib.sha256(topology_bytes).hexdigest(),
        "campaign_hash": plan["campaign_hash"], "run_count": len(plan["runs"]),
        "nominal_service_bps": args.nominal_service_bps,
        "strategies": {name: asdict(strategy(name)) for name in sorted({row["strategy"] for row in plan["runs"]})},
        "routing": topology["routing"],
        "exclusions": "Keep failed and incomplete archives. A failed run stops the batch for review.",
        "python": sys.version, "python_packages": sorted(versions),
        "vm_packages": subprocess.check_output(
            ["dpkg-query", "-W", "mininet", "openvswitch-switch", "iperf3", "tcpdump", "tshark"], text=True,
        ).splitlines(),
    }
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
        if (hashlib.sha256(model.read_bytes()).hexdigest() != model_hash
                or hashlib.sha256(thresholds.read_bytes()).hexdigest() != threshold_hash):
            raise SystemExit("A frozen detector artifact changed on disk.")
        path = args.results / row["run_id"]
        if path.exists():
            receipt = path / "manifest.json"
            if not receipt.is_file():
                raise SystemExit(f"Incomplete archive at {path}. Inspect it before resuming.")
            manifest = json.loads(receipt.read_text(encoding="utf-8"))
            if (manifest.get("repository_revision") != revision or manifest.get("plan_hash") != plan_hash
                    or manifest.get("model_sha256") != model_hash or manifest.get("run_id") != row["run_id"]
                    or manifest.get("threshold_sha256") != threshold_hash
                    or manifest.get("status") != "completed"):
                raise SystemExit(f"Run {row['run_id']} requires review. Its archive was preserved.")
        else:
            path = execute(argparse.Namespace(
                plan=args.plan, run_id=row["run_id"], results=args.results,
                campaign_traffic=True, model=model, threshold_config=thresholds, capture="control", **hooks,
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
    parser.add_argument("--threshold-config", type=Path, required=True)
    parser.add_argument("--nominal-service-bps", type=float, required=True,
                        help="measured pre-event reference goodput for availability")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
