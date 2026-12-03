"""Recompute anomaly metrics from raw JSONL logs without inventing missing values."""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

from evaluation.analysis.service import service_metrics


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{path}:{line_no}: JSON invalide: {exc}") from exc
    return rows


def analyze_run(directory: Path, nominal_bps: float | None = None) -> dict | None:
    manifest_path = directory / "manifest.json"
    if not manifest_path.exists():
        return None
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status") != "completed":
        return {"run_id": manifest.get("run_id"), "status": manifest.get("status"),
                "valid_anomaly_windows": None, "tp": None, "fp": None, "fn": None,
                "precision": None, "recall": None, "f1": None,
                "false_positives_per_normal_window": None, "recovery_time_s": None}
    events = read_jsonl(directory / "runner-events.jsonl")
    end = next((r.get("t_run_s", r.get("t_runner_s")) for r in events if r.get("event") == "injection_end"), None)
    anomaly_path = directory / "raw" / "anomalies.jsonl"
    rows = read_jsonl(anomaly_path)
    annotations = read_jsonl(directory / "raw" / "ground-truth.jsonl")
    run_id = manifest.get("run_id")
    for source_name, records in (("anomalies", rows), ("ground-truth", annotations)):
        if any(record.get("run_id") != run_id for record in records):
            raise ValueError(f"{source_name}: run_id différent du manifeste {run_id}")

    def label_for(record: dict) -> str | None:
        t = record.get("t_monotonic_s", -1)
        matches = [a for a in annotations
                   if a.get("run_id") == manifest.get("run_id")
                   and a.get("entity_id") == record.get("entity_id")
                   and isinstance(a.get("t_start_s"), (int, float))
                   and isinstance(a.get("t_end_s"), (int, float))
                   and a["t_start_s"] <= t <= a["t_end_s"]]
        labels = {a.get("label") for a in matches}
        if len(labels) > 1:
            raise ValueError(f"Ground truth overlaps for {manifest['run_id']} {record.get('entity_id')} t={t}")
        label = next(iter(labels), None)
        return label if label in {"normal", "anomaly"} else None

    def detector_scores(records: list[dict]) -> list[dict]:
        grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for record in records:
            if record.get("valid") is not True or record.get("normalized_score") is None:
                continue
            role, detector_id = record.get("role"), record.get("detector_id")
            if role not in {"active", "observation"} or not isinstance(detector_id, str):
                continue
            grouped[(role, detector_id)].append(record)
        results = []
        for (role, detector_id), group in sorted(grouped.items()):
            scored = [(record, label_for(record)) for record in group]
            scored = [(record, label) for record, label in scored if label is not None]
            tp = sum(label == "anomaly" and record.get("confirmed") is True for record, label in scored)
            fn = sum(label == "anomaly" and record.get("confirmed") is not True for record, label in scored)
            fp = sum(label == "normal" and record.get("confirmed") is True for record, label in scored)
            tn = sum(label == "normal" and record.get("confirmed") is not True for record, label in scored)
            precision = tp / (tp + fp) if tp + fp else None
            recall = tp / (tp + fn) if tp + fn else None
            f1 = (2 * precision * recall / (precision + recall)
                  if precision is not None and recall is not None and precision + recall else None)
            normal_n = fp + tn
            raw_tp = sum(label == "anomaly" and record["normalized_score"] > .6 for record, label in scored)
            raw_fp = sum(label == "normal" and record["normalized_score"] > .6 for record, label in scored)
            raw_fn = tp + fn - raw_tp
            raw_tn = normal_n - raw_fp
            results.append({
                "role": role, "detector_id": detector_id,
                "valid_anomaly_windows": len(group), "ground_truth_windows": len(scored),
                "normal_windows": normal_n if scored else None,
                "tp": tp if scored else None, "fp": fp if scored else None,
                "fn": fn if scored else None, "tn": tn if scored else None,
                "precision": precision, "recall": recall, "f1": f1,
                "false_positive_rate": fp / normal_n if scored and normal_n else None,
                "raw_tp": raw_tp if scored else None, "raw_fp": raw_fp if scored else None,
                "raw_fn": raw_fn if scored else None, "raw_tn": raw_tn if scored else None,
                "raw_precision": raw_tp / (raw_tp + raw_fp) if raw_tp + raw_fp else None,
                "raw_recall": raw_tp / (raw_tp + raw_fn) if raw_tp + raw_fn else None,
                "raw_f1": 2 * raw_tp / (2 * raw_tp + raw_fp + raw_fn) if raw_tp + raw_fp + raw_fn else None,
                "raw_false_positive_rate": raw_fp / normal_n if normal_n else None,
            })
        return results

    per_detector = detector_scores(rows)
    active = [result for result in per_detector if result["role"] == "active"]
    primary = active[0] if len(active) == 1 else {}
    has_scored_windows = any(result["ground_truth_windows"] for result in per_detector)

    # DEC-04's 0.15 is the risk-memory recovery threshold. Do not substitute
    # the detector's AnomalySnapshot score for the separate RiskSnapshot.
    all_risk_rows = read_jsonl(directory / "raw" / "risk.jsonl")
    if any(record.get("run_id") != run_id for record in all_risk_rows):
        raise ValueError(f"risk: run_id différent du manifeste {run_id}")
    risk_rows = [r for r in all_risk_rows
                 if r.get("valid") is True and isinstance(r.get("risk"), (int, float))
                 and not isinstance(r.get("risk"), bool)]
    recovery = None
    detection_delays = []
    if manifest.get("traffic_mode") == "campaign_udp":
        target = "s2->s4"
        if manifest.get("profile") in {"F6", "F12", "I"}:
            observed_injections = read_jsonl(directory / "raw" / "traffic-events.jsonl")
            alerts = sorted(row["t_monotonic_s"] for row in rows
                            if row.get("role") == "active" and row.get("entity_id") == target
                            and row.get("valid") is True and row.get("confirmed") is True)
            for event in observed_injections:
                start, stop = event["t_start_s"], event["t_end_s"]
                first = next((stamp for stamp in alerts if start <= stamp <= stop), None)
                detection_delays.append(first - start if first is not None else None)
            last_alert = max(alerts, default=None)
            if last_alert is not None:
                recovered = min(
                    (row["t_monotonic_s"] for row in risk_rows if row.get("entity_id") == target
                     and row["t_monotonic_s"] > last_alert and row["risk"] < .15), default=None,
                )
                recovery = recovered - last_alert if recovered is not None else None
    elif end is not None and risk_rows:
        by_time: dict[float, list[dict]] = defaultdict(list)
        for record in risk_rows:
            by_time[float(record["t_monotonic_s"])].append(record)
        for t, group in sorted(by_time.items()):
            if t > end and group and all(r["risk"] <= .15 for r in group):
                recovery = t - end
                break
    metrics = read_jsonl(directory / "raw" / "metrics.jsonl")
    valid_qos = [r for r in metrics if r.get("qos_valid") is True
                 and r.get("delay_ms") is not None and r.get("loss_ratio") is not None]
    if any(record.get("run_id") != run_id for record in metrics):
        raise ValueError(f"metrics: run_id différent du manifeste {run_id}")
    valid_data = [r for r in metrics if r.get("data_valid") is True]
    return {"run_id": run_id, "batch": manifest.get("batch"),
            **service_metrics(directory, nominal_bps),
            "strategy": manifest.get("strategy"), "profile": manifest.get("profile"),
            "repetition": manifest.get("repetition"),
            "status": "analyzed" if has_scored_windows else "metrics_only_missing_anomaly_or_labels",
            "anomaly_log_present": anomaly_path.exists(),
            "active_detector_id": primary.get("detector_id"),
            "ground_truth_windows": primary.get("ground_truth_windows"),
            "valid_anomaly_windows": primary.get("valid_anomaly_windows"),
            "normal_windows": primary.get("normal_windows"),
            "tp": primary.get("tp"), "fp": primary.get("fp"),
            "fn": primary.get("fn"), "tn": primary.get("tn"),
            "precision": primary.get("precision"), "recall": primary.get("recall"),
            "f1": primary.get("f1"),
            "false_positives_per_normal_window": primary.get("false_positive_rate"),
            "false_positive_rate": primary.get("false_positive_rate"),
            "detector_metrics": per_detector,
            "recovery_time_s": recovery,
            "first_detection_s": detection_delays[0] if detection_delays else None,
            "detected_injections": sum(delay is not None for delay in detection_delays) if detection_delays else None,
            "scored_injections": len(detection_delays) if detection_delays else None,
            "valid_risk_windows": len(risk_rows),
            "metric_records": len(metrics), "valid_data_windows": len(valid_data),
            "valid_qos_windows": len(valid_qos),
            "mean_delay_ms": sum(r["delay_ms"] for r in valid_qos) / len(valid_qos) if valid_qos else None,
            "mean_loss_ratio": sum(r["loss_ratio"] for r in valid_qos) / len(valid_qos) if valid_qos else None,
            "mean_flow_bps": sum(r["flow_bps"] for r in valid_data if isinstance(r.get("flow_bps"), (int, float))) / sum(isinstance(r.get("flow_bps"), (int, float)) for r in valid_data) if any(isinstance(r.get("flow_bps"), (int, float)) for r in valid_data) else None}


def svg_bar(rows: list[dict], key: str, field: str, output: Path) -> None:
    grouped: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        value = row.get(field)
        if value is not None and isinstance(value, (float, int)) and math.isfinite(value):
            grouped[str(row.get(key, "unknown"))].append(float(value))
    if not grouped:
        return
    width, height = 720, 400
    max_value = max((sum(v) / len(v) for v in grouped.values()), default=1) or 1
    bars = []
    for i, (label, values) in enumerate(sorted(grouped.items())):
        mean = sum(values) / len(values)
        bar_h = 280 * mean / max_value
        x = 100 + i * (560 / max(1, len(grouped)))
        bars.append(f'<rect x="{x:.1f}" y="{330-bar_h:.1f}" width="48" height="{bar_h:.1f}" fill="#3973ac"/><text x="{x+24:.1f}" y="350" text-anchor="middle" font-size="12">{label}</text><text x="{x+24:.1f}" y="{320-bar_h:.1f}" text-anchor="middle" font-size="11">{mean:.3g}</text>')
    output.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"><rect width="100%" height="100%" fill="white"/><text x="360" y="28" text-anchor="middle" font-family="sans-serif" font-size="18">{field} par {key} (moyenne des essais valides)</text><line x1="70" y1="330" x2="670" y2="330" stroke="#333"/>' + ''.join(bars) + '</svg>\n', encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("results/raw-runs"))
    parser.add_argument("--output", type=Path, default=Path("results/analysis"))
    parser.add_argument("--nominal-service-bps", type=float, help="frozen goodput reference for availability")
    args = parser.parse_args()
    rows = [row for path in sorted(args.results.glob("*/manifest.json"))
            if (row := analyze_run(path.parent, args.nominal_service_bps)) is not None]
    if not rows:
        raise SystemExit("Aucun manifeste d’essai : aucune métrique ou figure produite.")
    args.output.mkdir(parents=True, exist_ok=True)
    detector_rows = []
    for row in rows:
        for detector in row.get("detector_metrics", []):
            detector_rows.append({
                "run_id": row["run_id"], "batch": row.get("batch"),
                "strategy": row.get("strategy"), "profile": row.get("profile"),
                "repetition": row.get("repetition"), **detector,
                "detector_series": f"{detector['role']}:{detector['detector_id']}",
            })
    run_rows = [{key: value for key, value in row.items() if key != "detector_metrics"}
                for row in rows]
    fields = sorted({key for row in run_rows for key in row})
    with (args.output / "run_metrics.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(run_rows)
    detector_fields = sorted({key for row in detector_rows for key in row})
    with (args.output / "classification_metrics.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=detector_fields or ["run_id", "role", "detector_id"])
        writer.writeheader()
        writer.writerows(detector_rows)
    summary = {"schema_version": "analysis-summary-1.0", "status": "recomputed_from_manifests_and_raw_logs",
               "runs_seen": len(rows), "completed_and_analyzed": sum(r["status"] == "analyzed" for r in rows),
               "metrics_only": sum(r["status"] == "metrics_only_missing_anomaly_or_labels" for r in rows),
               "classification_groups": len(detector_rows),
               "classification_roles": sorted({r["role"] for r in detector_rows}),
               "excluded_or_incomplete": sum(r["status"] not in {"analyzed", "metrics_only_missing_anomaly_or_labels"} for r in rows),
               "note": "Les valeurs nulles indiquent un dénominateur nul, des données absentes ou une fenêtre non atteinte."}
    (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    svg_bar(rows, "strategy", "f1", args.output / "f1_by_strategy.svg")
    svg_bar(detector_rows, "detector_series", "f1", args.output / "f1_by_detector_role.svg")
    svg_bar(rows, "strategy", "recovery_time_s", args.output / "recovery_by_strategy.svg")
    print(f"Analyse écrite : {len(rows)} essais recensés, {summary['completed_and_analyzed']} terminés.")


if __name__ == "__main__":
    main()
