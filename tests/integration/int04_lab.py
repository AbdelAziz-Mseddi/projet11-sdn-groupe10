"""Validate the matched Q, R and RD30 Mininet F12 runs from their raw receipts."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path

from controller.qos.cost import cost_from_metric
from controller.risk.strategy import strategy
from controller.routing.cost import branch_cost, relative_gain
from controller.routing.topology import arc_index, build_branches, load_topology
from evaluation.datasets.prepare import read_jsonl

ROOT = Path(__file__).resolve().parents[2]
EXPOSED_ARC = "s2->s4"
EXPECTED_PATHS = {"Q": ["A", "B", "A"], "R": ["A", "B"], "RD30": ["A", "B", "A"]}


def require(condition, detail: str) -> None:
    if not condition:
        raise ValueError(detail)


def verify(run: Path, name: str, topology: dict) -> dict:
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    raw = run / "raw"
    owner = json.loads((raw / "mininet-adapter-status.json").read_text(encoding="utf-8"))
    require(manifest["status"] == owner["status"] == "completed", f"{run}: incomplete run")
    require((manifest["strategy"], manifest["profile"], manifest["duration_s"], manifest["traffic_mode"])
            == (name, "F12", 300, "campaign_udp"), f"{run}: wrong strategy, profile, duration or mode")
    run_id, config_hash = manifest["run_id"], manifest["config_hash"]

    def stream(file: str) -> list[dict]:
        rows = read_jsonl(raw / file)
        require(bool(rows), f"{run}: empty {file}")
        require(all((row["run_id"], row["config_hash"]) == (run_id, config_hash) for row in rows),
                f"{run}: mixed identity in {file}")
        return rows

    injection, = read_jsonl(raw / "traffic-events.jsonl")
    start, end = injection["t_start_s"], injection["t_end_s"]
    offered = 8 * injection["sent_packets"] * injection["payload_bytes"] / (end - start)
    require(injection["profile"] == "F12" and injection["payload_bytes"] == 128 and abs(start - 60) < 1
            and abs(end - 120) < 1 and abs(offered / 12_000_000 - 1) < .10, f"{run}: invalid injection")

    alerts = [row for row in stream("anomalies.jsonl") if row["entity_id"] == EXPOSED_ARC
              and row["role"] == "active" and row["detector_id"] == "threshold"]
    confirmed = [row for row in alerts if row["valid"] and row["confirmed"]]
    require(bool(confirmed), f"{run}: no confirmed alert")
    first_alert, last_alert = (confirmed[index]["t_monotonic_s"] for index in (0, -1))
    first_index = alerts.index(confirmed[0])
    require(first_index > 0 and start <= first_alert <= end, f"{run}: alert outside injection")
    preceding, first = alerts[first_index-1:first_index+1]
    require(0 < first_alert - preceding["t_monotonic_s"] < 2.5
            and all(row["valid"] and row["normalized_score"] > .6 for row in (preceding, first)),
            f"{run}: confirmation lacks two scores above threshold")

    windows = defaultdict(dict)
    for row in stream("metrics.jsonl"):
        windows[row["t_monotonic_s"]][row["entity_id"]] = row
    risk = defaultdict(dict)
    for row in stream("risk.jsonl"):
        if row["entity_type"] == "link":
            risk[row["t_monotonic_s"]][row["entity_id"]] = row
    model = strategy(name)
    active_arc = [(stamp, window[EXPOSED_ARC]) for stamp, window in sorted(risk.items()) if EXPOSED_ARC in window]
    at_first = risk[first_alert][EXPOSED_ARC]
    at_last = risk[last_alert][EXPOSED_ARC]
    require(at_first["last_alert_time"] == first_alert and at_first["valid"]
            and math.isclose(at_first["risk"], confirmed[0]["normalized_score"], abs_tol=1e-6),
            f"{run}: alert did not enter the memory")
    after_alert = [(stamp, row["risk"]) for stamp, row in active_arc if stamp > last_alert and row["valid"]
                   and row["risk"] is not None]
    require(bool(after_alert), f"{run}: no recovery observation")
    after_30s = next((row for row in after_alert if row[0] >= last_alert + 29.9), None)
    require(after_30s is not None, f"{run}: missing 30-second memory observation")
    crossing = next((stamp for stamp, value in after_alert if value < .15), None)
    if model.half_life_s is None:
        require(all(value == at_last["risk"] for _, value in after_alert) and crossing is None,
                f"{run}: persistent memory unexpectedly decayed")
    else:
        require(at_last["half_life_s"] == 30 and abs(after_30s[1] / at_last["risk"] - .5) < .04
                and crossing is not None, f"{run}: 30-second decay not observed")

    branches = build_branches(topology)
    arc_ids = arc_index(topology)
    capacities = {
        f"{arc['source']}->{arc['destination']}": arc["capacity_bps"]
        for link in topology["links"] if link["kind"] == "transit" for arc in link["directions"]
    }
    decisions = stream("route-decisions.jsonl")
    installs = {row["generation"]: row for row in stream("install-results.jsonl")}
    path_to_branch = {tuple(branch.paths()["aller"]): label for label, branch in branches.items()}
    transitions = []
    for decision in decisions:
        if decision["reason"] == "NO_PATH" and decision["decision_time"] >= manifest["duration_s"]:
            continue
        generation = decision["generation"]
        install = installs[generation]
        old_path, new_path = decision["old_path"], decision["new_path"]
        new = path_to_branch[tuple(new_path["aller"])]
        old = path_to_branch[tuple(old_path["aller"])] if old_path is not None else None
        require(install["status"] == "SUCCESS" and install["verification_status"] == "PASSED"
                and install["active_paths"] == new_path and install["active_generation"] == generation
                and decision["decision_time"] <= install["start_time"] <= install["end_time"],
                f"{run}: generation {generation} is not verified in both directions")
        transition = {"generation": generation, "reason": decision["reason"], "old": old, "new": new,
                      "decision_s": decision["decision_time"], "success_s": install["end_time"]}
        next_arc = f"{new_path['aller'][2]}->s4"
        traffic = next(
            (window[next_arc] for stamp, window in sorted(windows.items())
             if install["end_time"] + 2 <= stamp <= install["end_time"] + 8 and next_arc in window
             and window[next_arc]["data_valid"] and (window[next_arc]["flow_bps"] or 0) > 0), None,
        )
        require(traffic is not None, f"{run}: no service flow observed after generation {generation}")
        transition["observed_service"] = {key: traffic[key] for key in ("entity_id", "t_monotonic_s", "flow_bps")}
        if old is not None:
            stamp = decision["snapshot_time_s"]
            qos = {arc_ids[arc]: cost_from_metric(metric, capacities[arc]).q
                   for arc, metric in windows[stamp].items()}
            weights = {arc_ids[arc]: row["risk"] if row["valid"] and not row["stale"] else None
                       for arc, row in risk[stamp].items()}
            before = branch_cost(branches[old], qos, weights, model.lam)
            after = branch_cost(branches[new], qos, weights, model.lam)
            require(before and after and abs(before.total - decision["old_total_cost"]) < 1e-5
                    and abs(after.total - decision["total_cost"]) < 1e-5
                    and abs(relative_gain(before.total, after.total) - decision["gain"]) < 1e-5,
                    f"{run}: generation {generation} cannot be reproduced from the recorded costs")
            transition.update({"old_qos": before.qos_cost, "old_weighted_risk": before.risk_cost,
                               "new_qos": after.qos_cost, "new_weighted_risk": after.risk_cost,
                               "exposed_arc_risk": risk[stamp][EXPOSED_ARC]["risk"], "gain": decision["gain"]})
        transitions.append(transition)

    require([row["new"] for row in transitions] == EXPECTED_PATHS[name],
            f"{run}: unexpected sequence of installed paths")
    require(first_alert <= transitions[1]["decision_s"] <= end, f"{run}: no verified switch during injection")
    if len(transitions) == 3:
        require(transitions[2]["decision_s"] > end, f"{run}: return before the injection stopped")
    return {
        "strategy": name, "run_id": run_id, "revision": manifest["repository_revision"], "config_hash": config_hash,
        "plan_hash": manifest["plan_hash"], "comparison_key": manifest["comparison_key"],
        "lambda": model.lam, "memory_mode": model.memory_mode, "half_life_s": model.half_life_s,
        "injection_start_s": start, "injection_end_s": end, "offered_mbps": offered / 1e6,
        "first_alert_s": first_alert, "detection_delay_s": first_alert - start, "last_alert_s": last_alert,
        "confirmation_windows": [{key: row[key] for key in ("t_monotonic_s", "normalized_score", "confirmed")}
                                 for row in (preceding, first)],
        "risk_at_first_alert": at_first["risk"], "risk_at_last_alert": at_last["risk"],
        "risk_about_30s_later": {"at_s": after_30s[0], "value": after_30s[1]},
        "risk_at_end": after_alert[-1][1], "risk_below_015_s": crossing,
        "transitions": transitions,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True, help="directory with the three F12 run folders")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    topology = load_topology(ROOT / "config/topology.json")
    runs = [verify(args.results / f"B1-{name}-F12-r01", name, topology) for name in EXPECTED_PATHS]
    require(len({(row["revision"], row["config_hash"], row["plan_hash"], row["comparison_key"])
                 for row in runs}) == 1, "runs were not collected under the same revision, plan, topology and comparison")
    result = {"scope": "matched 300-second Mininet F12 validation outside the final campaign",
              "status": "verified", "runs": runs}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("INT-04 verified for Q, R and RD30")


if __name__ == "__main__":
    main()
