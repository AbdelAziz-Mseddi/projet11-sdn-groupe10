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

from jsonschema import Draft202012Validator


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def append_jsonl(path: Path, data: dict) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(data, ensure_ascii=False, sort_keys=True) + "\n")


def run_command(command: str, log: Path, env: dict[str, str]) -> None:
    with log.open("ab") as stream:
        subprocess.run(shlex.split(command), stdout=stream, stderr=subprocess.STDOUT,
                       check=True, env=env)


def validate_collected_outputs(
    metrics_path: Path, inventory_path: Path, run_id: str, expected_config_hash: str
) -> list[str]:
    """Return collection defects that prevent a run from being marked complete."""
    errors: list[str] = []
    try:
        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        errors.append(f"inventaire absent ou JSON invalide ({exc})")
    else:
        if not isinstance(inventory, dict) or inventory.get("ok") is not True:
            errors.append("inventaire incomplet ou non conforme (ok != true)")
        elif inventory.get("run_id") != run_id:
            errors.append("run_id de l’inventaire différent du run courant")
        if isinstance(inventory, dict) and inventory.get("config_hash") != expected_config_hash:
            errors.append("config_hash de l’inventaire absent ou différent du plan")

    records = []
    try:
        with metrics_path.open(encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    errors.append(f"metrics JSONL invalide ligne {line_number} ({exc})")
                    continue
                if not isinstance(record, dict):
                    errors.append(f"metrics ligne {line_number} n’est pas un objet JSON")
                    continue
                records.append(record)
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"traces métriques absentes ou illisibles ({exc})")

    if not records:
        errors.append("aucun MetricSnapshot exploitable dans metrics.jsonl")
    schema_path = Path(__file__).resolve().parents[2] / "contracts" / "MetricSnapshot.schema.json"
    try:
        validator = Draft202012Validator(json.loads(schema_path.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        errors.append(f"schéma MetricSnapshot illisible ({exc})")
        validator = None
    for index, record in enumerate(records, 1):
        if record.get("run_id") != run_id:
            errors.append(f"MetricSnapshot {index}: run_id absent ou différent")
            break
        if record.get("config_hash") != expected_config_hash:
            errors.append(f"MetricSnapshot {index}: config_hash absent ou différent du plan")
            break
        if validator is not None:
            violations = sorted(validator.iter_errors(record), key=lambda item: list(item.path))
            if violations:
                errors.append(f"MetricSnapshot {index}: non conforme au schéma ({violations[0].message})")
                break
    return errors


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
    model = getattr(args, "model", None)
    if model is None and os.environ.get("P11_IFOREST_MODEL"):
        model = Path(os.environ["P11_IFOREST_MODEL"])
    if model is None and row["strategy"] == "RDML30":
        raise SystemExit("RDML30 exige --model avec le modèle calibré et figé.")
    if model is not None:
        model = model.resolve(strict=True)
        model_hash = hashlib.sha256(model.read_bytes()).hexdigest()
    threshold_config = getattr(args, "threshold_config", None)
    if threshold_config is not None:
        threshold_config = threshold_config.resolve(strict=True)
        threshold_hash = hashlib.sha256(threshold_config.read_bytes()).hexdigest()
    root = args.results / row["run_id"]
    root.mkdir(parents=True, exist_ok=False)
    raw = root / "raw"
    raw.mkdir()
    command_map = {name: getattr(args, f"{name}_command")
                   for name in ("prepare", "start", "inject", "recover", "stop")}
    required = ["prepare", "start", "inject", "recover", "stop"]
    missing = [name for name in required if not command_map[name]]
    metrics_path = raw / "metrics.jsonl"
    inventory_path = raw / "inventory.json"
    env = os.environ.copy()
    for key in ("EVAL_PROFILE", "P11_T0_MONOTONIC_S", "EVAL_T0_MONOTONIC_S"):
        env.pop(key, None)
    env.pop("P11_IFOREST_MODEL", None)
    env.pop("P11_THRESHOLD_CONFIG", None)
    env.pop("P11_CAPTURE", None)
    env.update({
        "EVAL_RUN_ID": row["run_id"],
        "EVAL_CONFIG_HASH": row["config_hash"],
        "EVAL_RAW_DIR": str(raw.resolve()),
        "EVAL_STRATEGY": row["strategy"],
        "EVAL_DURATION_S": str(row["duration_s"]),
        # Names consumed by the submitted CTL-01..04 collector.
        "P11_RUN_ID": row["run_id"],
        "P11_METRICS_OUT": str(metrics_path.resolve()),
        "P11_INVENTORY_OUT": str(inventory_path.resolve()),
        "P11_EVENTS_OUT": str((raw / "events.jsonl").resolve()),
        "P11_EVAL_OUTPUT_DIR": str(raw.resolve()),
    })
    metadata = {**row, "status": "running", "started_at_utc": datetime.now(timezone.utc).isoformat(),
                "host": platform.node(), "python": sys.version,
                "plan_hash": hashlib.sha256(args.plan.read_bytes()).hexdigest(),
                "repository_revision": repository_revision(),
                "traffic_mode": "campaign_udp" if getattr(args, "campaign_traffic", False) else "pilot_tcp",
                "capture": getattr(args, "capture", None),
                "commands_configured": [name for name in required if command_map[name]],
                "raw_dir": "raw/", "metrics_path": "raw/metrics.jsonl",
                "inventory_path": "raw/inventory.json"}
    if metadata["traffic_mode"] == "campaign_udp":
        env["P11_CAMPAIGN_TRAFFIC"] = "1"
    else:
        env.pop("P11_CAMPAIGN_TRAFFIC", None)
    env.pop("P11_SERVICE_BPS", None)
    env.pop("P11_SERVICE_PAYLOAD", None)
    if row.get("development_partition") in {"train", "validation"}:
        if metadata["traffic_mode"] != "campaign_udp":
            raise ValueError("development runs require campaign-mode traffic")
        env["P11_SERVICE_BPS"] = str(row["service_bps"])
        env["P11_SERVICE_PAYLOAD"] = str(row["service_payload_bytes"])
    if model is not None:
        env["P11_IFOREST_MODEL"] = str(model)
        metadata["model_sha256"] = model_hash
    if threshold_config is not None:
        env["P11_THRESHOLD_CONFIG"] = str(threshold_config)
        metadata["threshold_sha256"] = threshold_hash
    if metadata["capture"] is not None:
        env["P11_CAPTURE"] = metadata["capture"]
    event_start, event_end = plan["timeline_s"]["event"]
    env["P11_EVENT_START_S"] = str(event_start)
    env["P11_EVENT_END_S"] = str(event_end)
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
        time.sleep(max(0, event_start - (time.monotonic() - monotonic_start)))
        run_command(command_map["inject"], root / "inject.log", {**env, "EVAL_PROFILE": row["profile"]})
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
        if metadata["status"] == "completed":
            output_errors = validate_collected_outputs(
                metrics_path, inventory_path, row["run_id"], row["config_hash"]
            )
            if output_errors:
                metadata["status"] = "failed_validation"
                metadata["validation_errors"] = output_errors
                error = "; ".join(output_errors)
        metadata.update(finished_at_utc=datetime.now(timezone.utc).isoformat(),
                        elapsed_s=round(time.monotonic() - monotonic_start, 3) if monotonic_start else None,
                        error=error)
        write_json(root / "manifest.json", metadata)
    return root


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=Path(__file__).resolve().parents[1] / "plan.json")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--campaign-traffic", action="store_true", help="use the design’s UDP service and RTT probe")
    parser.add_argument("--model", type=Path, help="trusted frozen Isolation Forest artifact")
    parser.add_argument("--threshold-config", type=Path, help="calibrated packet-rate and packet-size thresholds")
    parser.add_argument("--capture", choices=("control", "links"), help="save a Mininet-only packet capture")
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
