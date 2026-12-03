"""Label complete windows offline using the recorded Mininet injection intervals."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from evaluation.datasets.prepare import read_jsonl
from evaluation.runner.scenario import PROFILES, TRAFFIC, intervals

POSITIVE_PROFILES = {"F6", "F12", "I"}


def annotate(run: Path) -> int:
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    if manifest["status"] != "completed" or manifest.get("traffic_mode") != "campaign_udp":
        raise ValueError(f"{run.name}: a completed campaign-mode run is required")
    run_id, profile = manifest["run_id"], manifest["profile"]
    if profile not in PROFILES:
        raise ValueError(f"{run.name}: unrecognized profile {profile}")
    raw = run / "raw"
    receipts = read_jsonl(raw / "traffic-events.jsonl")
    event_start, event_end = 60, 120
    expected = intervals(profile, event_start, event_end)
    if len(receipts) != len(expected):
        raise ValueError(f"{run.name}: missing or unexpected injection receipts")
    observed = []
    for receipt, (planned_start, planned_end) in zip(receipts, expected, strict=True):
        start, end = receipt["t_start_s"], receipt["t_end_s"]
        offered = 8 * receipt["sent_packets"] * receipt["payload_bytes"] / max(end - start, 1e-9)
        target_bps, size = TRAFFIC[profile]
        if (receipt["profile"] != profile or receipt["payload_bytes"] != size
                or abs(start - planned_start) > 1 or abs(end - planned_end) > 1
                or abs(offered / target_bps - 1) > .10):
            raise ValueError(f"{run.name}: injection receipt does not match the design")
        observed.append((start, end))
    metrics = read_jsonl(raw / "metrics.jsonl")
    if not metrics:
        raise ValueError(f"{run.name}: no metrics to annotate")
    annotations = []
    keys = set()
    for metric in metrics:
        if metric["run_id"] != run_id or metric["config_hash"] != manifest["config_hash"]:
            raise ValueError(f"{run.name}: metrics from another run or topology")
        stamp = metric["t_monotonic_s"]
        arc = metric["entity_id"]
        window_start = stamp - metric["window_s"]
        label = "normal"
        if window_start < 30 or stamp > manifest["duration_s"] or not metric["data_valid"]:
            label = "unscorable"
        elif profile in POSITIVE_PROFILES and arc == "s2->s4":
            for start, end in observed:
                if window_start >= start and stamp <= end:
                    label = "anomaly"
                elif window_start < end and stamp > start:
                    label = "unscorable"
        key = (arc, stamp)
        if key in keys:
            raise ValueError(f"{run.name}: duplicate arc and timestamp {key}")
        keys.add(key)
        annotations.append({"run_id": run_id, "entity_id": arc, "t_start_s": stamp,
                            "t_end_s": stamp, "label": label})
    path = raw / "ground-truth.jsonl"
    temporary = path.with_suffix(".tmp")
    temporary.write_text("".join(json.dumps(row) + "\n" for row in annotations), encoding="utf-8")
    temporary.replace(path)
    return len(annotations)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, nargs="+")
    args = parser.parse_args()
    for run in args.run:
        print(f"{run.name}: {annotate(run)} observations annotated")


if __name__ == "__main__":
    main()
