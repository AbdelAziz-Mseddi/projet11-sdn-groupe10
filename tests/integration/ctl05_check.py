"""CTL-05 · Check a MetricSnapshot trace recorded around a cut of L24.

Usage (from the repository root):

    python tests/integration/ctl05_check.py metrics.jsonl --events events.jsonl
    python tests/integration/ctl05_check.py metrics.jsonl --cut-at 60 --restore-at 120

Times are ``t_monotonic_s`` of the run.  With ``--events`` (``P11_EVENTS_OUT``
of the collector, same time base) the cut is the first ``down`` port event of
the link and the restore the moment every port of the link is up again.  With the EVA-02
runner, both files share ``P11_T0_MONOTONIC_S``.

A window counts only if it is **complete**: it contains both directions of the
cut link and every other monitored arc.  A truncated trace is
``insufficient_trace``, never a success.  Verdicts:

* ``expected_failure``  — both directions of the link are ``link_down`` and
  invalid in every window of the cut, the other arcs keep a valid collection,
  and both directions are valid again after the restore;
* ``global_collection_failure`` — the other arcs lose their measurements too;
* ``failure_not_seen``  — a direction of the cut link was not flagged;
* ``not_recovered``     — a direction is not valid again after the restore;
* ``insufficient_trace`` — missing windows, arcs or directions.

Exit code 0 only for ``expected_failure``.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from controller.collector.catalog import load_catalog  # noqa: E402

GLOBAL_FLAGS = {"stats_silent", "stale", "switch_disconnected"}


def load(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def monitored_entities(topology: str | Path = ROOT / "config" / "topology.json") -> dict[str, str]:
    """``entity_id -> link_id`` for the eight monitored arcs."""

    return {arc.entity_id: arc.link_id for arc in load_catalog(topology).arcs}


def times_from_events(events: list[dict], link_id: str = "L24") -> tuple[float, float]:
    """Cut and restore of a link from its ports' ``port_status`` events.

    The state is kept per port (switch, port): the link is down as soon as one
    of its ports is down, and restored only when every port seen down is up
    again.  OVS can send a brief ``up`` then ``down`` on each port when an
    interface goes down; a per-port state keeps that from looking like a
    restore.
    """

    prefix = f"{link_id}:"
    on_link = sorted(
        (e for e in events if e.get("event") == "port_status" and any(a.startswith(prefix) for a in e.get("arcs", []))),
        key=lambda e: e["t_monotonic_s"],
    )
    down_ports: set[tuple] = set()
    cut = restore = None
    for e in on_link:
        port = (e.get("switch") or e.get("dpid"), e.get("port_no"))
        if e["down"]:
            down_ports.add(port)
            if cut is None:
                cut = e["t_monotonic_s"]
        else:
            down_ports.discard(port)
            if cut is not None and not down_ports:
                restore = e["t_monotonic_s"]
                break
    if cut is None:
        raise ValueError(f"no down event for {link_id} in the events file")
    if restore is None:
        raise ValueError(f"no restore event for {link_id} after t={cut}")
    return cut, restore


def _windows(records: list[dict], lo: float, hi: float) -> dict[float, dict[str, dict]]:
    by_t: dict[float, dict[str, dict]] = defaultdict(dict)
    for r in records:
        if lo <= r["t_monotonic_s"] <= hi:
            by_t[r["t_monotonic_s"]][r["entity_id"]] = r
    return dict(sorted(by_t.items()))


def _gaps(windows: dict[float, dict[str, dict]], window_s: float) -> list[list[float]]:
    instants = list(windows)
    # Allow scheduling jitter while still detecting a missing publication.
    return [[left, right] for left, right in zip(instants, instants[1:])
            if right - left > 1.5 * window_s]


def _trace_identity(records: list[dict]) -> tuple[str, str]:
    identities = {(record.get("run_id"), record.get("config_hash")) for record in records}
    if len(identities) != 1:
        raise ValueError("the trace must identify exactly one run and configuration")
    run_id, config_hash = identities.pop()
    if not isinstance(run_id, str) or not run_id or not isinstance(config_hash, str) or not config_hash:
        raise ValueError("the trace is missing its run_id or config_hash")
    return run_id, config_hash


def evaluate(
    records: list[dict],
    cut_at: float,
    restore_at: float,
    link_id: str = "L24",
    window_s: float = 2.0,
    min_other_valid: float = 0.9,
    recovery_windows: int = 3,
    entities: dict[str, str] | None = None,
) -> dict:
    entities = entities or monitored_entities()
    cut_entities = sorted(e for e, link in entities.items() if link == link_id)
    other_entities = sorted(e for e, link in entities.items() if link != link_id)

    # A window ending at t covers (t - window, t]; keep windows fully inside the
    # cut, with one extra window of margin for the port-status notification.
    inside = _windows(records, cut_at + 2 * window_s, restore_at)
    after = _windows(records, restore_at + window_s + 1e-9, restore_at + (recovery_windows + 1) * window_s)

    complete_inside = {t: w for t, w in inside.items() if set(entities) <= set(w)}
    complete_after = {t: w for t, w in after.items() if set(cut_entities) <= set(w)}
    cut = [w[e] for w in complete_inside.values() for e in cut_entities]
    others = [w[e] for w in complete_inside.values() for e in other_entities]
    recovered = [w[e] for w in complete_after.values() for e in cut_entities]

    cut_flagged = sum("link_down" in r["quality_flags"] and not r["valid"] for r in cut)
    others_valid = sum(r["valid"] for r in others)
    others_global = sum(bool(GLOBAL_FLAGS & set(r["quality_flags"])) for r in others)
    last_after = list(complete_after.values())[-2:]
    gaps_inside = _gaps(inside, window_s)
    gaps_after = _gaps(after, window_s)

    summary = {
        "link_id": link_id,
        "cut_at_s": cut_at,
        "restore_at_s": restore_at,
        "cut_link_directions": cut_entities,
        "other_arcs": len(other_entities),
        "windows_in_cut": len(inside),
        "complete_windows_in_cut": len(complete_inside),
        "incomplete_windows_in_cut": sorted(t for t in inside if t not in complete_inside),
        "publication_gaps_in_cut": gaps_inside,
        "publication_gaps_in_recovery": gaps_after,
        "cut_link_records": len(cut),
        "cut_link_flagged_link_down": cut_flagged,
        "other_records": len(others),
        "other_valid": others_valid,
        "other_valid_ratio": round(others_valid / len(others), 3) if others else None,
        "other_with_global_flags": others_global,
        "recovery_windows": len(complete_after),
        "recovered_valid": sum(r["valid"] for r in recovered),
        "recovery_records": len(recovered),
    }
    if not complete_inside or len(complete_inside) < len(inside) or gaps_inside or gaps_after:
        verdict = "insufficient_trace"
    elif summary["other_valid_ratio"] < min_other_valid:
        verdict = "global_collection_failure"
    elif cut_flagged < len(cut):
        verdict = "failure_not_seen"
    elif len(complete_after) < 2:
        verdict = "insufficient_trace"  # restore not observed long enough
    elif not all(w[e]["valid"] for w in last_after for e in cut_entities):
        verdict = "not_recovered"
    else:
        verdict = "expected_failure"
    summary["verdict"] = verdict
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CTL-05 trace check")
    parser.add_argument("metrics")
    parser.add_argument("--events", help="P11_EVENTS_OUT file of the same run (gives the cut and restore times)")
    parser.add_argument("--cut-at", type=float)
    parser.add_argument("--restore-at", type=float)
    parser.add_argument("--link", default="L24")
    parser.add_argument("--summary-out", help="write the JSON summary to this file")
    args = parser.parse_args(argv)
    records = load(args.metrics)
    if args.events:
        events = load(args.events)
        try:
            if _trace_identity(records) != _trace_identity(events):
                raise ValueError("metrics and events come from different runs or configurations")
            cut_at, restore_at = times_from_events(events, args.link)
        except ValueError as exc:
            parser.error(str(exc))
    elif args.cut_at is not None and args.restore_at is not None:
        cut_at, restore_at = args.cut_at, args.restore_at
    else:
        parser.error("give --events, or both --cut-at and --restore-at")
    summary = evaluate(records, cut_at, restore_at, args.link)
    text = json.dumps(summary, indent=2)
    print(text)
    if args.summary_out:
        Path(args.summary_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.summary_out).write_text(text + "\n", encoding="utf-8")
    return 0 if summary["verdict"] == "expected_failure" else 1


if __name__ == "__main__":
    sys.exit(main())
