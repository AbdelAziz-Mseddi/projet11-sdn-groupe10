"""INT-03 · Prévalidation hors ligne de la boucle QoS et de la panne.

SYNTHÈSE — PAS UNE MESURE RÉSEAU.  Aucun Mininet, aucun OVS, aucun OS-Ken.

What runs for real (repository code):
  controller.detector.DetectionService   (DET-03, threshold detector)
  controller.risk.RiskQosService         (RSK-01..04: q_e, memory, r_e)
  controller.routing.RoutingEngine       (RTE-01..05: decisions, guards, failure,
                                          InstallResult reconciliation)

What is simulated:
  * the measurement windows: analytic profiles of the design report, produced
    by ``rsk05_traces.windows_for`` (same inputs as Kallel's RSK-05 traces);
    the service traffic follows the branch reported active by the simulated
    Flow Manager, so the costs see the service where it really is;
  * the L24 PortStatus events (cut at 60 s, back at 120 s under profile D);
  * the Flow Manager: ``SimulatedFlowManager`` answers each RouteDecision with
    a contract-valid InstallResult 0.4 s later, and can be told to fail or to
    stay silent to exercise RTE-05.

For each scenario the script checks that decision, installation and the path
carried by the traffic agree (INT-03 proof criterion), and validates every
RouteDecision / InstallResult against the JSON schemas.

    python tests/integration/int03_offline.py --out results/int-03
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT, ROOT / "tests" / "integration"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from jsonschema import Draft202012Validator  # noqa: E402

from controller.detector import DetectionService  # noqa: E402
from controller.risk import RiskQosService  # noqa: E402
from controller.routing import (  # noqa: E402
    RoutingConfig,
    RoutingEngine,
    arc_index,
    branch_from_paths,
    build_branches,
    down_links,
    load_topology,
    window_from_view,
)
from rsk05_traces import EVENT, RUN_S, WINDOW, perturbed, windows_for  # noqa: E402

INSTALL_DELAY_S = 0.4
SCHEMAS = {
    name: Draft202012Validator(
        json.loads((ROOT / "contracts" / f"{name}.schema.json").read_text(encoding="utf-8"))
    )
    for name in ("RouteDecision", "InstallResult")
}

# name: (profile, strategy, flow manager behaviour, what the scenario shows)
SCENARIOS = {
    "F12-Q": ("F12", "Q", None, "Bascule QoS A→B sous F12 puis retour sur A"),
    "F6-RD30": ("F6", "RD30", None, "Bascule par le risque sous F6, retour selon le coût"),
    "I-RD30": ("I", "RD30", None, "Perturbation intermittente : stabilité"),
    "D-Q": ("D", "Q", None, "Coupure de L24 : PHYS_FAILURE puis retour après réadmission"),
    "D-RD30": ("D", "RD30", None, "Coupure de L24 avec stratégie à risque"),
    "F12-Q-echec": ("F12", "Q", "fail_first_optim",
                    "Échec d'installation : ROLLED_BACK, réconciliation, nouvel essai après 10 s"),
    "F12-Q-silence": ("F12", "Q", "silent_first_optim",
                      "Flow Manager muet : délai de 2 s, chemin inconnu, RECOVERY"),
}


class SimulatedFlowManager:
    """Stand-in for FM-03/FM-04: applies a decision and reports what is active."""

    def __init__(self, branches, run_id: str, config_hash: str, behaviour: str | None):
        self.branches = branches
        self.run_id, self.config_hash = run_id, config_hash
        self.behaviour = behaviour
        self.active_branch: str | None = None  # what the switches really carry
        self.active_generation = 0
        self.l24_up = True
        self._misbehaved = False

    def apply(self, decision: dict, now: float) -> dict | None:
        target = branch_from_paths(self.branches, decision["new_path"])
        misbehave = (
            self.behaviour is not None
            and not self._misbehaved
            and decision["reason"] == "OPTIM_GAIN"
        )
        if misbehave:
            self._misbehaved = True
            if self.behaviour == "silent_first_optim":
                return None  # no answer at all; switches unchanged
            return self._result(decision, now, "ROLLED_BACK", ok=False)
        if decision["reason"] == "NO_PATH" or target is None:
            self.active_branch, self.active_generation = None, decision["generation"]
            return self._result(decision, now, "UNAVAILABLE", ok=False)
        if target == "A" and not self.l24_up:
            return self._result(decision, now, "FAILED_PREPARATION", ok=False)
        self.active_branch, self.active_generation = target, decision["generation"]
        return self._result(decision, now, "SUCCESS", ok=True)

    def _result(self, decision: dict, now: float, status: str, ok: bool) -> dict:
        paths = self.branches[self.active_branch].paths() if self.active_branch else None
        result = {
            "schema_version": "collective-1.1",
            "run_id": self.run_id,
            "config_hash": self.config_hash,
            "flow_id": "h1-h2",
            "generation": decision["generation"],
            "status": status,
            "start_time": now,
            "end_time": round(now + INSTALL_DELAY_S, 6),
            "active_generation": self.active_generation if self.active_branch else None,
            "active_paths": paths,
            "installed_switches": ["s1", "s2", "s3", "s4"] if ok else [],
            "verification_status": "PASSED" if ok else "FAILED",
            "error_code": None if ok else f"SIMULATED_{status}",
            "error_message": None if ok else "simulated Flow Manager outcome",
            "rollback_performed": status == "ROLLED_BACK",
        }
        SCHEMAS["InstallResult"].validate(result)
        return result


def port_events(profile: str) -> list[tuple[float, str, bool]]:
    return [(EVENT[0], "L24", False), (EVENT[1], "L24", True)] if profile == "D" else []


def run_scenario(name: str) -> dict:
    profile, strategy_name, behaviour, description = SCENARIOS[name]
    run_id = f"synthetic-INT03-{name}"
    topo = load_topology(ROOT / "config" / "topology.json")
    branches, arcs = build_branches(topo), arc_index(topo)
    service = RiskQosService(strategy_name, run_id=run_id)
    detector = DetectionService()
    engine = RoutingEngine(
        branches, RoutingConfig.from_topology(topo, lam=service.strategy.lam),
        run_id, service.config_hash,
    )
    fm = SimulatedFlowManager(branches, run_id, service.config_hash, behaviour)
    events = port_events(profile)
    decisions, results, traffic = [], [], []

    def handle(decision: dict | None, now: float) -> None:
        if decision is None:
            return
        SCHEMAS["RouteDecision"].validate(decision)
        decisions.append(decision)
        result = fm.apply(decision, now)
        if result is not None:
            results.append(result)
            engine.on_install_result(result, result["end_time"])

    known_down: set[str] = set()
    t = WINDOW
    while t <= RUN_S + 1e-9:
        # A PortStatus at time e is handled before the first window ending after e:
        # the window (118, 120] still shows L24 down, the one ending at 122 does not.
        for when, link, up in [e for e in events if t - WINDOW <= e[0] < t]:
            fm.l24_up = up if link == "L24" else fm.l24_up
            (known_down.discard if up else known_down.add)(link)
            handle(engine.on_link_status(link, up, when).decision, when)

        carried = fm.active_branch  # branch the service traffic uses in this window
        traffic.append({"t": t, "branch": carried})
        for rec in windows_for(profile, t, carried or "A", run_id, service.config_hash):
            if carried is None:  # service not installed: no service bytes anywhere
                rec = {**rec, "flow_bps": 0.0 if rec["flow_bps"] is not None else None}
            service.on_metric(rec, t)
            service.on_anomaly(detector.process(rec, t).active, t)
        view = service.tick(t)
        for link in down_links(view, arcs) - known_down:
            known_down.add(link)
            handle(engine.on_link_status(link, False, t).decision, t)
        handle(engine.on_window(window_from_view(view, arcs)).decision, t)
        t = round(t + WINDOW, 6)

    checks = verify(name, profile, decisions, results, traffic, engine)
    return {
        "name": name,
        "profile": profile,
        "strategy": strategy_name,
        "flow_manager": behaviour or "nominal",
        "description": description,
        "run_id": run_id,
        "decisions": decisions,
        "install_results": results,
        "routing_log": engine.routing_log,
        "traffic": traffic,
        "summary": summarize(decisions, results, traffic, engine, profile),
        "checks": checks,
    }


def verify(name, profile, decisions, results, traffic, engine) -> dict[str, bool]:
    """INT-03 criterion: decision, installation and carried path agree."""

    by_gen = {r["generation"]: r for r in results}
    branches = engine.branches
    checks = {}

    # 1. Each SUCCESS reports exactly the path that was decided.
    checks["success_matches_decision"] = all(
        r["active_paths"] == next(d for d in decisions if d["generation"] == r["generation"])["new_path"]
        for r in results if r["status"] == "SUCCESS"
    )
    # 2. Traffic only changes branch after a SUCCESS (never on a bare decision).
    installed_at = sorted(
        (r["end_time"], branch_from_paths(branches, r["active_paths"]))
        for r in results if r["status"] == "SUCCESS"
    )
    ok = True
    for row in traffic:
        expected = None
        for when, branch in installed_at:
            if when <= row["t"]:
                expected = branch
        ok &= row["branch"] == expected
    checks["traffic_follows_confirmed_installs"] = ok
    # 3. Generations strictly increase and each has at most one answer.
    gens = [d["generation"] for d in decisions]
    checks["generations_unique_and_increasing"] = gens == sorted(set(gens))
    # 4. Router's final view equals what the switches carry.
    checks["router_agrees_with_flow_manager"] = engine.active == traffic[-1]["branch"] or (
        engine.pending is not None
    )
    # 5. No service on A while L24 is cut (beyond the window containing the cut).
    if profile == "D":
        checks["no_service_on_cut_branch"] = not any(
            row["branch"] == "A" and EVENT[0] + WINDOW <= row["t"] <= EVENT[1] for row in traffic
        )
        first = next((d for d in decisions if d["reason"] != "INIT"), None)
        checks["cut_triggers_immediate_phys_failure"] = (
            first is not None and first["reason"] == "PHYS_FAILURE"
            and first["decision_time"] == EVENT[0]
        )
    # 6. Normal switches respect the guards (gain >= 10 %).
    checks["optim_gain_respects_10_percent"] = all(
        d["gain"] is not None and d["gain"] >= 0.10 - 1e-9
        for d in decisions if d["reason"] == "OPTIM_GAIN"
    )
    # 7. Hold: two installed OPTIM_GAIN switches are at least 10 s apart.
    optim_times = [
        by_gen[d["generation"]]["end_time"] for d in decisions
        if d["reason"] == "OPTIM_GAIN" and by_gen.get(d["generation"], {}).get("status") == "SUCCESS"
    ]
    checks["hold_10s_between_optim_switches"] = all(
        b - a >= 10 - 1e-9 for a, b in zip(optim_times, optim_times[1:])
    )
    if name == "F12-Q-echec":
        failed = next(r for r in results if r["status"] == "ROLLED_BACK")
        retry = next(d for d in decisions if d["generation"] > failed["generation"])
        checks["retry_waits_10s_after_failure"] = retry["decision_time"] - failed["end_time"] >= 10 - 1e-9
    if name == "F12-Q-silence":
        checks["timeout_leads_to_recovery"] = any(d["reason"] == "RECOVERY" for d in decisions)
        checks["silent_generation_never_validated"] = all(
            r["generation"] != gens[1] for r in results
        )
    return checks


def summarize(decisions, results, traffic, engine, profile) -> dict:
    def first_t(branch, after=0.0):
        return next((r["t"] for r in traffic if r["branch"] == branch and r["t"] > after), None)

    left_a = first_t("B")
    back_a = first_t("A", after=left_a) if left_a is not None else None
    switches = [
        r for r in results
        if r["status"] == "SUCCESS"
        and next(d for d in decisions if d["generation"] == r["generation"])["reason"] != "INIT"
    ]
    return {
        "decisions": [
            {"t": d["decision_time"], "generation": d["generation"], "reason": d["reason"],
             "to": branch_from_paths(engine.branches, d["new_path"]),
             "J_old": d["old_total_cost"], "J_new": d["total_cost"], "gain": d["gain"],
             "degraded": d["degraded"]}
            for d in decisions
        ],
        "install_status": [{"generation": r["generation"], "status": r["status"]} for r in results],
        "service_first_on_B_t": left_a,
        "service_back_on_A_t": back_a,
        "installed_switches_excluding_init": len(switches),
        "windows_perturbed": sum(1 for r in traffic if perturbed(profile, r["t"])),
        "final_branch": traffic[-1]["branch"],
    }


def git_revision() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="INT-03 offline prevalidation")
    parser.add_argument("--out", default=str(ROOT / "results" / "int-03"))
    parser.add_argument(
        "--full-log", action="store_true",
        help="write every routing_log record (default: extract without routine windows)",
    )
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    runs = [run_scenario(name) for name in SCENARIOS]
    summary = {
        "status": "synthetic_offline_prevalidation_not_network_measurement",
        "task": "INT-03",
        "git_revision_before_commit": git_revision(),
        "command": "python tests/integration/int03_offline.py --out results/int-03",
        "python": sys.version.split()[0],
        "real_code": [
            "controller.detector.DetectionService (threshold)",
            "controller.risk.RiskQosService",
            "controller.routing.RoutingEngine",
        ],
        "simulated": [
            "measurement windows (rsk05_traces.windows_for, analytic profiles)",
            "L24 PortStatus events at 60 s and 120 s (profile D)",
            f"Flow Manager (InstallResult {INSTALL_DELAY_S} s after each decision)",
        ],
        "all_checks_passed": all(all(r["checks"].values()) for r in runs),
        "scenarios": {
            r["name"]: {
                "profile": r["profile"], "strategy": r["strategy"],
                "flow_manager": r["flow_manager"], "description": r["description"],
                "checks": r["checks"], **r["summary"],
            }
            for r in runs
        },
    }
    (out / "resume.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    log_name = "routing_log.jsonl" if args.full_log else "routing_log-extrait.jsonl"
    for filename, key in (
        ("decisions.jsonl", "decisions"),
        ("install_result.jsonl", "install_results"),
        (log_name, "routing_log"),
    ):
        with open(out / filename, "w", encoding="utf-8") as fh:
            for r in runs:
                for record in r[key]:
                    if (
                        key == "routing_log" and not args.full_log
                        and record["action"] == "current_is_best" and "event" not in record
                    ):
                        continue  # routine window: current branch still the best
                    fh.write(json.dumps({"scenario": r["name"], **record},
                                        ensure_ascii=False, sort_keys=True) + "\n")

    for r in runs:
        s = r["summary"]
        reasons = " ".join(f"{d['t']:g}s:{d['reason']}->{d['to']}" for d in s["decisions"])
        status = "OK " if all(r["checks"].values()) else "ÉCHEC"
        print(f"{status} {r['name']:14s} {reasons}")
        for check, passed in r["checks"].items():
            if not passed:
                print(f"      check failed: {check}")
    return 0 if summary["all_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
