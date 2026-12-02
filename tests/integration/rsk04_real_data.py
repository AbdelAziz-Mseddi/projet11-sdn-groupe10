"""RSK-04 · Real lab measurements through the detector and the QoS/risk service.

Proof required by the task card: « les données réelles reproduisent les
conventions des exemples ».  Inputs are the MetricSnapshot files recorded by
the collector in the Mininet/OVS lab (CTL-02/03 and CTL-05, Oussema):

* ``results/ctl-05/metrics.jsonl``            run ctl05-reel-01, calibrated probes,
                                              L24 cut at 41.29 s, restored at 66.12 s;
* ``results/ctl-02-03/metrics-A-extrait.jsonl`` run ctl0203-A-01, iperf3 5 Mbit/s on A
                                              (probes before the echo correction);
* ``results/ctl-02-03/metrics-A-calib.jsonl``   run ctl0203-A-02, idle, probes not yet
                                              offset-corrected.

Each window of 8 records goes through ``DetectionService`` (threshold, active)
and ``RiskQosService`` exactly as ``controller.integration.ControllerLoop`` does,
and the resulting view is converted with the router's own adapter
(``controller.routing.window_from_view``).

    python tests/integration/rsk04_real_data.py --out results/rsk-04
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import logging
from pathlib import Path
import statistics
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jsonschema import Draft202012Validator  # noqa: E402

from controller.detector import DetectionService  # noqa: E402
from controller.qos import STATUS_DOWN, STATUS_OK, load_topology, qos_cost, transit_arcs  # noqa: E402
from controller.risk import RiskQosService  # noqa: E402
from controller.risk.replay import read_jsonl  # noqa: E402
from controller.routing import arc_index, down_links, window_from_view  # noqa: E402

CTL05 = ROOT / "results" / "ctl-05" / "metrics.jsonl"
IPERF = ROOT / "results" / "ctl-02-03" / "metrics-A-extrait.jsonl"
CALIB = ROOT / "results" / "ctl-02-03" / "metrics-A-calib.jsonl"
CUT_S, RESTORE_S = 41.292341, 66.12  # results/ctl-05/README.md (events.jsonl)
IPERF_STEADY = (86.0, 112.5)  # ctl02-resume: iperf3 between 84 and 114 s
IDLE_COST_TOLERANCE = 0.01  # probe dispersion p10-p90 ±0.7 ms -> ±0.014 on q
L24 = {"s2->s4", "s4->s2"}
RISK_SCHEMA = Draft202012Validator(
    json.loads((ROOT / "contracts" / "RiskSnapshot.schema.json").read_text(encoding="utf-8"))
)
# Keep the historical allowance scoped to this ordered migration pair.
HISTORICAL_CONFIG_HASH_MIGRATIONS = frozenset({
    ("sha256:cd731d891fcf6c09", "sha256:083f0d0cbb9c6c44"),
})


def windows(records: list[dict]) -> list[tuple[float, list[dict]]]:
    by_t: dict[float, list[dict]] = defaultdict(list)
    for record in records:
        by_t[float(record["t_monotonic_s"])].append(record)
    return sorted(by_t.items())


def run(path: Path, strategy: str = "RD30") -> dict:
    """Replay one real trace window by window, like ControllerLoop."""

    records = read_jsonl(path)
    topology, catalogue_hash = load_topology()
    first = records[0]
    service = RiskQosService(strategy, run_id=first["run_id"], config_hash=first["config_hash"])
    detector = DetectionService()
    index = arc_index(topology)
    steps = []
    schema_errors = 0
    for t, batch in windows(records):
        anomalies = []
        for record in batch:
            service.on_metric(record, t)
            result = detector.process(record, t)
            anomalies.append(result.active)
            service.on_anomaly(result.active, t)
        view = service.tick(t)
        for snap in view.risk.records():
            schema_errors += sum(1 for _ in RISK_SCHEMA.iter_errors(snap))
        steps.append({
            "t": t,
            "records": {r["entity_id"]: r for r in batch},
            "anomalies": {a["entity_id"]: a for a in anomalies},
            "view": view,
            "routing": window_from_view(view, index),
            "down_links": sorted(down_links(view, index)),
        })
    return {
        "path": path, "records": records, "steps": steps, "service": service,
        "catalogue_hash": catalogue_hash, "schema_errors": schema_errors,
    }


def contract_summary(r: dict) -> dict:
    service = r["service"]
    confirmed = sum(a["confirmed"] for s in r["steps"] for a in s["anomalies"].values())
    record_hash = r["records"][0]["config_hash"]
    catalogue_hash = r["catalogue_hash"]
    exact_hash_match = record_hash == catalogue_hash
    historically_compatible = (record_hash, catalogue_hash) in HISTORICAL_CONFIG_HASH_MIGRATIONS
    return {
        "run_id": r["records"][0]["run_id"],
        "file": str(r["path"].relative_to(ROOT)).replace("\\", "/"),
        "records": len(r["records"]),
        "windows": len(r["steps"]),
        "config_hash_records": record_hash,
        "config_hash_catalogue": catalogue_hash,
        "config_hash_match": exact_hash_match,
        "config_hash_compatible": exact_hash_match or historically_compatible,
        "contract_errors": 0,  # a ContractError would have stopped the replay
        "metric_rejections": len(service.metric_rejections),
        "risk_rejections": len(service.memory.rejections),
        "risk_snapshots_checked": sum(len(s["view"].risk.records()) for s in r["steps"]),
        "risk_snapshot_schema_errors": r["schema_errors"],
        "confirmed_alerts": confirmed,
        "final_link_risk": {e: st.risk for e, st in service.memory.states.items()},
        "cost_status": dict(Counter(q["status"] for s in r["steps"] for q in s["view"].qos.values())),
    }


def analytic_idle_cost(arc_delay_ms: float) -> float:
    return qos_cost(data_bps=0, flow_bps=0, capacity_bps=1e7, delay_ms=arc_delay_ms, loss_ratio=0).q


def check_ctl05(r: dict) -> dict:
    topology, _ = load_topology()
    profile = {a.entity_id: d["delay_ms"] for link in topology["links"] if link["kind"] == "transit"
               for d in link["directions"] for a in [transit_arcs(topology)[f"{d['source']}->{d['destination']}"]]}
    steps = r["steps"]

    # 1. Idle cost on calibrated probes vs the analytic examples (before the cut).
    idle = [s for s in steps if s["t"] < CUT_S and all(q["status"] == STATUS_OK for q in s["view"].qos.values())]
    idle_cost = {}
    for arc in profile:
        values = [s["view"].qos[arc]["q"] for s in idle]
        expected = analytic_idle_cost(profile[arc])
        median = statistics.median(values)
        idle_cost[arc] = {
            "profile_delay_ms": profile[arc], "analytic_q": expected, "median_q": round(median, 6),
            "p10_q": round(statistics.quantiles(values, n=10)[0], 6),
            "p90_q": round(statistics.quantiles(values, n=10)[-1], 6),
            "windows": len(values), "within_tolerance": abs(median - expected) <= IDLE_COST_TOLERANCE,
        }

    # 2. Cut: DOWN is not missing; the six other arcs stay usable; routing sees L24 down.
    cut = [s for s in steps if CUT_S + 2.0 <= s["t"] <= RESTORE_S]
    cut_checks = {
        "windows": len(cut),
        "l24_down_records": sum(s["view"].qos[a]["status"] == STATUS_DOWN for s in cut for a in L24),
        "l24_records": 2 * len(cut),
        "other_arcs_usable": sum(
            s["routing"].qos[s_arc] is not None and s["routing"].risk[s_arc] is not None
            for s in cut for e, s_arc in arc_index(load_topology()[0]).items() if e not in L24
        ),
        "other_arcs_total": 6 * len(cut),
        "router_sees_l24_down": all(s["down_links"] == ["L24"] for s in cut),
        "router_l24_cost_unknown": all(
            s["routing"].qos[arc] is None for s in cut for arc in ("L24:s2>s4", "L24:s4>s2")
        ),
        "incomplete_arcs_during_cut": sorted({a for s in cut for a in s["view"].incomplete_arcs()}),
        "node_s2_stale_during_cut": any(s["view"].risk.nodes["node:s2"]["stale"] for s in cut),
        "node_s3_stale_during_cut": any(s["view"].risk.nodes["node:s3"]["stale"] for s in cut),
        "l24_risk_during_cut": sorted({s["view"].risk.links[a]["risk"] for s in cut for a in L24}),
        "l24_invalid_detector_windows": sum(not s["anomalies"][a]["valid"] for s in cut for a in L24),
    }

    # 3. Restore: first window where L24 is usable again by the router.
    after = [s for s in steps if s["t"] > RESTORE_S]
    back = next((s["t"] for s in after if all(s["routing"].qos[a] is not None
                                             for a in ("L24:s2>s4", "L24:s4>s2"))), None)

    # 4. Start of run: switches not connected yet -> unknown, never zero.
    start = [s for s in steps if any("switch_disconnected" in r["quality_flags"] for r in s["records"].values())]
    start_checks = {
        "windows": len(start),
        "statuses": sorted({q["status"] for s in start for q in s["view"].qos.values()}),
        "any_cost_value": any(q["q"] is not None for s in start for q in s["view"].qos.values()),
        "any_risk_value": any(v is not None for s in start for v in s["view"].risk.risks().values()),
        "first_window_fully_usable_t": next(
            (s["t"] for s in steps if not s["view"].incomplete_arcs() and not s["view"].down_arcs()), None),
    }

    # 5. Collector windows with data_valid but not qos_valid: what the detector does.
    split = [
        {"t": s["t"], "arc": e, "flags": r["quality_flags"], "detector_valid": s["anomalies"][e]["valid"]}
        for s in steps for e, r in s["records"].items() if r["data_valid"] and not r["qos_valid"]
    ]
    return {"idle_cost_vs_examples": idle_cost, "cut": cut_checks, "l24_usable_again_t": back,
            "start": start_checks, "data_valid_without_qos": split}


def check_iperf(r: dict) -> dict:
    steady = [s for s in r["steps"] if IPERF_STEADY[0] <= s["t"] <= IPERF_STEADY[1]]
    service_arcs = ("s1->s2", "s2->s4")
    util, uext, statuses = [], [], Counter()
    for s in steady:
        for arc in service_arcs:
            rec = s["records"][arc]
            q = s["view"].qos[arc]
            statuses[q["status"]] += 1
            util.append(rec["utilization"])
    clipped = inconsistent = 0
    inconsistent_t = []
    excess = []
    for s in r["steps"]:
        for arc, rec in s["records"].items():
            if rec["data_valid"] and rec["flow_bps"] is not None and rec["flow_bps"] > rec["data_bps"]:
                rel = (rec["flow_bps"] - rec["data_bps"]) / max(rec["data_bps"], rec["flow_bps"])
                excess.append((s["t"], arc, rel))
                flags = s["view"].qos[arc]["flags"]
                if "flow_exceeds_data" in flags:
                    inconsistent += 1
                    inconsistent_t.append(s["t"])
                elif "flow_above_data_clipped" in flags:
                    clipped += 1
    for s in steady:
        for arc in service_arcs:
            rec = s["records"][arc]
            if rec["data_valid"] and rec["flow_bps"] is not None:
                uext.append(max(rec["data_bps"] - rec["flow_bps"], 0.0) / 1e7)
    steady_excess = [x for t, _, x in excess if IPERF_STEADY[0] <= t <= IPERF_STEADY[1]]
    return {
        "steady_windows": len(steady),
        "service_arc_utilization_median": round(statistics.median(util), 4),
        "service_arc_u_ext_median": round(statistics.median(uext), 4),
        "service_arc_u_ext_max": round(max(uext), 4),
        "service_arc_cost_status": dict(statuses),
        "flow_above_data_windows": len(excess),
        "flow_above_data_clipped": clipped,
        "flow_above_data_inconsistent": inconsistent,
        "inconsistent_window_times": sorted(set(inconsistent_t)),
        "steady_state_max_excess": round(max(steady_excess), 4) if steady_excess else None,
        "max_excess": round(max(x for _, _, x in excess), 4) if excess else None,
    }


def verify() -> dict:
    logging.disable(logging.WARNING)
    try:
        ctl05, iperf, calib = run(CTL05), run(IPERF), run(CALIB)
    finally:
        logging.disable(logging.NOTSET)
    return {
        "status": "real_lab_measurements_replayed_offline",
        "task": "RSK-04",
        "contracts": [contract_summary(x) for x in (ctl05, iperf, calib)],
        "ctl05_cut_and_freshness": check_ctl05(ctl05),
        "iperf_service_removal": check_iperf(iperf),
        "calib_run_note": "ctl0203-A-02: probes before offset correction (+1.05..+1.49 ms); costs reported, not compared",
        "calib_run_median_q": {
            arc: round(statistics.median([s["view"].qos[arc]["q"] for s in calib["steps"]
                                          if s["view"].qos[arc]["q"] is not None]), 6)
            for arc in calib["steps"][0]["view"].qos
        },
    }


def git_revision() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RSK-04 verification on real lab measurements")
    parser.add_argument("--out", default=str(ROOT / "results" / "rsk-04"))
    args = parser.parse_args(argv)
    result = verify()
    result["git_revision"] = git_revision()
    result["command"] = "python tests/integration/rsk04_real_data.py --out results/rsk-04"
    result["python"] = sys.version.split()[0]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "verification-donnees-reelles.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
