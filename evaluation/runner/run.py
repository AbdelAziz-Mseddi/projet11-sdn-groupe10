"""Generic, auditable 300-second runner; site-specific lab hooks are commands."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import subprocess
import sys
import time
import platform
from datetime import datetime, timezone
from pathlib import Path


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def append_jsonl(path: Path, data: dict) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(data, ensure_ascii=False, sort_keys=True) + "\n")


def run_command(command: str, log: Path, env: dict[str, str]) -> None:
    with log.open("ab") as stream:
        subprocess.run(shlex.split(command), stdout=stream, stderr=subprocess.STDOUT,
                       check=True, env=env)


def repository_revision() -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[2],
            text=True, capture_output=True, check=True,
        )
        return result.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def execute(args: argparse.Namespace) -> Path:
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    row = next((item for item in plan["runs"] if item["run_id"] == args.run_id), None)
    if row is None:
        raise SystemExit(f"run_id absent du plan : {args.run_id}")
    root = args.results / row["run_id"]
    root.mkdir(parents=True, exist_ok=False)
    raw = root / "raw"
    raw.mkdir()
    command_map = {"prepare": args.prepare, "start": args.start,
                   "inject": args.inject, "recover": args.recover, "stop": args.stop}
    required = ["prepare", "start", "inject", "recover", "stop"]
    missing = [name for name in required if not command_map[name]]
    metrics_path = raw / "metrics.jsonl"
    inventory_path = raw / "inventory.json"
    env = os.environ.copy()
    env.update({
        "EVAL_RUN_ID": row["run_id"],
        "EVAL_CONFIG_HASH": row["config_hash"],
        "EVAL_RAW_DIR": str(raw.resolve()),
        "EVAL_STRATEGY": row["strategy"],
        # Names consumed by the submitted CTL-01..04 collector.
        "P11_RUN_ID": row["run_id"],
        "P11_METRICS_OUT": str(metrics_path.resolve()),
        "P11_INVENTORY_OUT": str(inventory_path.resolve()),
    })
    injection_env = {**env, "EVAL_PROFILE": row["profile"]}
    metadata = {**row, "status": "running", "started_at_utc": datetime.now(timezone.utc).isoformat(),
                "host": platform.node(), "python": sys.version,
                "plan_hash": hashlib.sha256(args.plan.read_bytes()).hexdigest(),
                "repository_revision": repository_revision(),
                "commands_configured": [name for name in required if command_map[name]],
                "raw_dir": "raw/", "metrics_path": "raw/metrics.jsonl",
                "inventory_path": "raw/inventory.json"}
    write_json(root / "manifest.json", metadata)
    if missing:
        metadata.update(status="blocked_missing_lab_hooks", missing_hooks=missing,
                        finished_at_utc=datetime.now(timezone.utc).isoformat())
        write_json(root / "manifest.json", metadata)
        return root

    journal = root / "runner-events.jsonl"
    monotonic_start: float | None = None
    error: str | None = None
    try:
        # Prepare a clean lab before starting the 300-second measurement clock.
        run_command(command_map["prepare"], root / "prepare.log", env)
        monotonic_start = time.monotonic()
        env["P11_T0_MONOTONIC_S"] = repr(monotonic_start)
        env["EVAL_T0_MONOTONIC_S"] = repr(monotonic_start)
        metadata["t0_monotonic_s"] = monotonic_start
        run_command(command_map["start"], root / "start.log", env)
        timeline = plan["timeline_s"]
        event_start = timeline["event"][0]
        event_end = timeline["event"][1]
        time.sleep(max(0, event_start - (time.monotonic() - monotonic_start)))
        run_command(command_map["inject"], root / "inject.log", injection_env)
        append_jsonl(journal, {"t_run_s": round(time.monotonic() - monotonic_start, 3),
                               "t_runner_s": round(time.monotonic() - monotonic_start, 3),
                               "t_monotonic_s": time.monotonic(),
                               "event": "injection_start", "profile": row["profile"]})
        time.sleep(max(0, event_end - (time.monotonic() - monotonic_start)))
        run_command(command_map["recover"], root / "recover.log", env)
        append_jsonl(journal, {"t_run_s": round(time.monotonic() - monotonic_start, 3),
                               "t_runner_s": round(time.monotonic() - monotonic_start, 3),
                               "t_monotonic_s": time.monotonic(),
                               "event": "injection_end", "profile": row["profile"]})
        time.sleep(max(0, row["duration_s"] - (time.monotonic() - monotonic_start)))
        metadata["status"] = "completed"
    except Exception as exc:  # noqa: BLE001 - failure must be archived for audit
        error = f"{type(exc).__name__}: {exc}"
        metadata["status"] = "failed"
        metadata["error"] = error
    finally:
        if command_map["stop"]:
            try:
                run_command(command_map["stop"], root / "stop.log", env)
            except Exception as exc:  # noqa: BLE001
                metadata["cleanup_error"] = f"{type(exc).__name__}: {exc}"
                metadata["status"] = "failed_cleanup"
        metadata.update(finished_at_utc=datetime.now(timezone.utc).isoformat(),
                        elapsed_s=round(time.monotonic() - monotonic_start, 3) if monotonic_start else None,
                        error=error)
        write_json(root / "manifest.json", metadata)
    return root


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=Path(__file__).resolve().parents[1] / "plan.json")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--results", type=Path, default=Path("results/raw-runs"))
    for name in ("prepare", "start", "inject", "recover", "stop"):
        parser.add_argument(f"--{name}-command")
    args = parser.parse_args()
    path = execute(args)
    print(path)
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    if manifest["status"] != "completed":
        raise SystemExit(2 if manifest["status"].startswith("blocked") else 1)


if __name__ == "__main__":
    main()
