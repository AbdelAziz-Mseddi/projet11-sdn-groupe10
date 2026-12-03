"""Summarize OpenFlow message accounting and process usage from one capture."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import re
from statistics import mean
import subprocess

from evaluation.analysis.analyze import read_jsonl


def summarize(run: Path) -> dict:
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    if manifest["status"] != "completed":
        raise ValueError("a completed run is required")
    raw = run / "raw"
    capture = raw / "control.pcap"
    capture_log = (raw / "control-capture.log").read_text(encoding="utf-8")
    drops = re.search(r"^(\d+) packets? dropped by kernel", capture_log, re.MULTILINE)
    if drops is None or int(drops.group(1)):
        raise ValueError("capture closed without reporting zero kernel drops")
    origin = json.loads((raw / "service-clock.json").read_text())["wall_t0_s"]
    end = manifest["duration_s"]
    fields = ["frame.time_epoch", "openflow_v4.length"]
    decoded = subprocess.run(
        ["tshark", "-n", "-2", "-r", str(capture), "-Y", "openflow_v4",
         "-T", "fields", *[arg for field in fields for arg in ("-e", field)]],
        check=True, text=True, capture_output=True,
    )
    sizes = []
    for line in decoded.stdout.splitlines():
        stamp, lengths = line.split("\t")
        if 30 <= float(stamp) - origin < end:
            sizes.extend(int(length) for length in lengths.split(",") if length)
    if not sizes:
        raise ValueError("no OpenFlow 1.3 messages decoded in the measured interval")
    ticks = [row for row in read_jsonl(raw / "controller-timings.jsonl") if 30 <= row["t_monotonic_s"] < end]
    if len(ticks) < 2:
        raise ValueError("not enough timed controller windows")
    measured_s = end - 30
    first, last = ticks[0], ticks[-1]
    sampled_s = last["t_monotonic_s"] - first["t_monotonic_s"]
    return {
        "run_id": manifest["run_id"], "observed_s": measured_s,
        "openflow_messages": len(sizes), "openflow_bytes": sum(sizes),
        "openflow_messages_per_s": len(sizes) / measured_s,
        "openflow_bytes_per_s": sum(sizes) / measured_s,
        "controller_mean_loop_ms": mean(row["loop_ms"] for row in ticks),
        "controller_cpu_sampled_s": sampled_s,
        "controller_cpu_percent": 100 * sum(last[key] - first[key] for key in ("cpu_user_s", "cpu_system_s")) / sampled_s,
        "controller_peak_rss_kib": max(row["peak_rss_kib"] for row in ticks),
        "controller_windows": len(ticks),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = [summarize(run) for run in args.run]
    with args.output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
