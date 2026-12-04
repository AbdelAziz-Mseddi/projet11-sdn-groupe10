"""Compute service goodput, RTT and install rates from run receipts."""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
from statistics import median

from evaluation.datasets.prepare import read_jsonl


def service_metrics(run: Path, nominal_bps: float | None = None) -> dict:
    raw = run / "raw"
    server_path = raw / "iperf-server.log"
    clock_path = raw / "service-clock.json"
    if not clock_path.is_file():
        return {}
    clock = json.loads(clock_path.read_text(encoding="utf-8"))
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    end = manifest["duration_s"]
    phases = {"reference": (30, 60), "event": (60, 120), "recovery": (120, end)}
    report = {}
    observed_seconds = available_seconds = 0.0
    ping = (raw / "service-ping.log").read_text(encoding="utf-8")
    replies = [
        (float(stamp) - clock["wall_t0_s"], float(rtt)) for stamp, rtt in
        re.findall(r"^\[([\d.]+)\].*icmp_seq=\d+.*time[=<]([\d.]+) ms", ping, re.MULTILINE)
    ]
    try:
        server = json.loads(server_path.read_text(encoding="utf-8"))
        intervals = [item["sum"] for item in server["intervals"]] if not server.get("error") else []
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError):
        intervals = []
    report["receiver_intervals_usable"] = bool(intervals)
    try:
        client = json.loads((raw / "iperf-client.json").read_text(encoding="utf-8"))
        received = client.get("end", {}).get("sum_received", {}) if not client.get("error") else {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        received = {}
    report["whole_run_service_goodput_bps"] = received.get("bits_per_second")
    packets = received.get("packets")
    lost = received.get("lost_packets")
    report["whole_run_udp_loss_ratio"] = lost / packets if packets and lost is not None else None
    for name, (begin, upper) in phases.items():
        selected = [
            row for row in intervals
            if begin <= row["start"] + clock["t_launch_s"]
            and row["end"] + clock["t_launch_s"] <= upper
        ]
        seconds = sum(row["seconds"] for row in selected)
        packets = sum(row["packets"] for row in selected)
        rtt = sorted(ms for stamp, ms in replies if begin <= stamp < upper)
        report.update({
            f"{name}_service_goodput_bps": sum(row["bytes"] for row in selected) * 8 / seconds if seconds else None,
            f"{name}_service_observed_s": seconds,
            f"{name}_udp_loss_ratio": sum(row["lost_packets"] for row in selected) / packets if packets else None,
            f"{name}_icmp_replies": len(rtt),
            f"{name}_rtt_median_ms": median(rtt) if rtt else None,
            f"{name}_rtt_p95_ms": rtt[math.ceil(len(rtt) * .95) - 1] if rtt else None,
        })
        observed_seconds += seconds
        if nominal_bps is not None:
            available_seconds += sum(row["seconds"] for row in selected if row["bits_per_second"] >= .9 * nominal_bps)
    report["availability_observed_s"] = observed_seconds
    report["availability_fraction"] = available_seconds / observed_seconds if nominal_bps and observed_seconds else None
    counters = re.search(r"(\d+) packets transmitted, (\d+) received", ping)
    report["icmp_sent_whole_run"] = int(counters[1]) if counters else None
    report["icmp_received_whole_run"] = int(counters[2]) if counters else None
    report["icmp_loss_ratio_whole_run"] = (
        1 - int(counters[2]) / int(counters[1]) if counters and int(counters[1]) else None
    )

    decisions = read_jsonl(raw / "route-decisions.jsonl")
    reasons = {row["generation"]: row for row in decisions}
    installs = read_jsonl(raw / "install-results.jsonl")
    switches = [
        row for row in installs if row["status"] == "SUCCESS" and row["generation"] in reasons
        and reasons[row["generation"]]["old_path"] is not None
        and reasons[row["generation"]]["old_path"] != row["active_paths"]
    ]
    report["confirmed_branch_changes"] = len(switches)
    report["confirmed_changes_per_minute"] = len(switches) * 60 / end
    return report
