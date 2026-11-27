"""CTL-05 · Check a MetricSnapshot trace recorded around a cut of L24.

Usage (from the repository root):

    python tests/integration/ctl05_check.py metrics.jsonl --cut-at 60 --restore-at 120

``--cut-at``/``--restore-at`` are run-relative seconds (``t_monotonic_s``),
taken from the INF-04 event receipts.  Verdicts:

* ``expected_failure``  — the cut link is flagged ``link_down`` during the cut
  while the other arcs keep a valid collection: the failure is the link's;
* ``global_collection_failure`` — the other arcs are invalid too (silence,
  disconnection...): the collector itself is failing, not the link;
* ``failure_not_seen``  — the cut link was not flagged;
* ``not_recovered``     — the link is not valid again after the restore.

Exit code 0 only for ``expected_failure``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

GLOBAL_FLAGS = {"stats_silent", "stale", "switch_disconnected"}


def load(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def evaluate(
    records: list[dict],
    cut_at: float,
    restore_at: float,
    link_id: str = "L24",
    window_s: float = 2.0,
    min_other_valid: float = 0.9,
    recovery_windows: int = 3,
) -> dict:
    # A window ending at t covers (t - window, t]: keep windows fully inside the cut,
    # with one extra window of margin for the port-status notification.
    inside = [r for r in records if cut_at + 2 * window_s <= r["t_monotonic_s"] <= restore_at]
    after = [r for r in records if restore_at + window_s < r["t_monotonic_s"] <= restore_at + (recovery_windows + 1) * window_s]

    cut = [r for r in inside if r["link_id"] == link_id]
    others = [r for r in inside if r["link_id"] != link_id]
    cut_flagged = sum("link_down" in r["quality_flags"] and not r["valid"] for r in cut)
    others_valid = sum(r["valid"] for r in others)
    others_global = sum(bool(GLOBAL_FLAGS & set(r["quality_flags"])) for r in others)
    recovered = [r for r in after if r["link_id"] == link_id]

    summary = {
        "link_id": link_id,
        "windows_in_cut": len({r["t_monotonic_s"] for r in inside}),
        "cut_link_records": len(cut),
        "cut_link_flagged_link_down": cut_flagged,
        "other_records": len(others),
        "other_valid": others_valid,
        "other_valid_ratio": round(others_valid / len(others), 3) if others else None,
        "other_with_global_flags": others_global,
        "recovered_valid": sum(r["valid"] for r in recovered),
        "recovery_records": len(recovered),
    }
    if not cut or not others:
        verdict = "insufficient_trace"
    elif summary["other_valid_ratio"] < min_other_valid:
        verdict = "global_collection_failure"
    elif cut_flagged < len(cut):
        verdict = "failure_not_seen"
    elif not recovered or not all(r["valid"] for r in recovered[-2:]):
        verdict = "not_recovered"
    else:
        verdict = "expected_failure"
    summary["verdict"] = verdict
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CTL-05 trace check")
    parser.add_argument("metrics")
    parser.add_argument("--cut-at", type=float, required=True)
    parser.add_argument("--restore-at", type=float, required=True)
    parser.add_argument("--link", default="L24")
    args = parser.parse_args(argv)
    summary = evaluate(load(args.metrics), args.cut_at, args.restore_at, args.link)
    print(json.dumps(summary, indent=2))
    return 0 if summary["verdict"] == "expected_failure" else 1


if __name__ == "__main__":
    sys.exit(main())
