"""RSK-05 · Risk and return traces for Q / R / RD-30 and the H variants.

SYNTHÈSE ANALYTIQUE — PAS UNE MESURE RÉSEAU.  The windows fed to the modules
follow the analytic profiles of the design report (N, B, F6, F12, I, D between
60 and 120 s; F6 = 3 ms and 60 % external load on s2->s4; F12 = 18 ms, full
external load and 15 % loss), not an emulation.  What *is* real is the code
path: ``controller.detector.DetectionService`` (threshold, DET-03) produces the
AnomalySnapshots, ``controller.risk.RiskQosService`` (RSK-01..04) produces the
costs, risks and weights.

The branch choice uses ``ReferenceGuards``: the RTE-01/RTE-02 rules of the
report (joint cost J = aller + retour, gain >= 10 %, two consecutive valid
windows, 10 s hold, immediate switch on a cut, readmission after two valid
windows, ties keep the current branch).  It exists only to produce these
traces until ``controller/routing`` (Seifeddine) is integrated; ``--router``
is the hook to replay the same windows through the real router.  Installation
is assumed immediate (no Flow Manager in the loop).

    python tests/integration/rsk05_traces.py --out results/rsk-05

The 0.15 threshold is *only* measured (score recovery).  The guards never read
it: the return to A follows the cost.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from controller.detector import DetectionService  # noqa: E402
from controller.qos import path_cost  # noqa: E402
from controller.risk import RiskQosService  # noqa: E402

CAP = 10_000_000.0
WINDOW = 2.0
RUN_S = 300.0
EVENT = (60.0, 120.0)
RECOVERY_INDICATOR = 0.15
LINK = {"s1->s2": "L12", "s2->s1": "L12", "s2->s4": "L24", "s4->s2": "L24",
        "s1->s3": "L13", "s3->s1": "L13", "s3->s4": "L34", "s4->s3": "L34"}
NOMINAL_DELAY = {"L12": 2.0, "L24": 2.0, "L13": 5.0, "L34": 5.0}
BRANCHES = {
    "A": (["s1->s2", "s2->s4"], ["s4->s2", "s2->s1"]),
    "B": (["s1->s3", "s3->s4"], ["s4->s3", "s3->s1"]),
}
EXPOSED = "s2->s4"

# Service h1->h2: UDP 2 Mbit/s, 1200-byte payload (1242-byte frames) + ping 5/s.
SERVICE_BPS, SERVICE_FRAME = 2_000_000.0, 1242.0
PING_BPS, PING_PPS = 5 * 98 * 8.0, 5.0
# Perturbation h3->h4 on s2->s4: analytic values of the report.
PROFILE_EFFECT = {
    "B": {"u_ext": 0.6, "delay": 3.0, "loss": 0.0, "frame": 1242.0},
    "F6": {"u_ext": 0.6, "delay": 3.0, "loss": 0.0, "frame": 170.0},
    "F12": {"u_ext": 1.0, "delay": 18.0, "loss": 0.15, "frame": 170.0},
    "I": {"u_ext": 1.0, "delay": 18.0, "loss": 0.15, "frame": 170.0},
}
INTERMITTENT = ((60.0, 70.0), (80.0, 90.0), (100.0, 110.0))
B1 = [(p, s) for p in ("N", "B", "F6", "F12", "I", "D") for s in ("Q", "R", "RD30")]
B3 = [(p, s) for p in ("F6", "F12", "I") for s in ("RD15", "RD60")]


def perturbed(profile: str, t: float) -> bool:
    """Window (t-2, t] lies entirely inside an injection interval."""

    lo = t - WINDOW
    if profile in {"B", "F6", "F12"}:
        return EVENT[0] <= lo and t <= EVENT[1]
    if profile == "I":
        return any(a <= lo and t <= b for a, b in INTERMITTENT)
    return False


def l24_down(profile: str, t: float) -> bool:
    return profile == "D" and EVENT[0] < t <= EVENT[1] + 1e-9


def windows_for(profile: str, t: float, branch: str, run_id: str, config_hash: str) -> list[dict]:
    aller, retour = BRANCHES[branch]
    records = []
    for entity, link in LINK.items():
        src, dst = entity.split("->")
        flags: list[str] = []
        data_bps, pps, delay, loss = 0.0, 0.0, NOMINAL_DELAY[link], 0.0
        flow_bps = 0.0
        if entity in aller:
            data_bps, pps = SERVICE_BPS + PING_BPS, SERVICE_BPS / 8 / SERVICE_FRAME + PING_PPS
        elif entity in retour:
            data_bps, pps = PING_BPS, PING_PPS
        flow_bps = data_bps
        if entity == EXPOSED and perturbed(profile, t):
            effect = PROFILE_EFFECT[profile]
            extra = effect["u_ext"] * CAP
            data_bps += extra
            pps += extra / 8 / effect["frame"]
            delay, loss = effect["delay"], effect["loss"]
        down = link == "L24" and l24_down(profile, t)
        if down:
            flags.append("link_down")
        elif data_bps == 0:
            flags.append("empty_window")
        rec = {
            "schema_version": "collective-1.1", "run_id": run_id, "config_hash": config_hash,
            "entity_id": entity, "link_id": link, "direction": f"{src}>{dst}",
            "t_monotonic_s": t, "window_s": WINDOW,
            "data_bps": None if down else data_bps,
            "data_pps": None if down else pps,
            "mean_packet_bytes": None if down or pps == 0 else data_bps / 8 / pps,
            "flow_bps": None if down else flow_bps,
            "delay_ms": None if down else delay,
            "utilization": None if down else min(data_bps / CAP, 1.0),
            "loss_ratio": None if down else loss,
            "data_valid": not down, "qos_valid": not down, "valid": not down,
            "quality_flags": flags,
        }
        records.append(rec)
    return records


class ReferenceGuards:
    """Minimal RTE-01/RTE-02 reference for the traces — NOT controller/routing."""

    def __init__(self, gain_min: float = 0.10, windows: int = 2, hold_s: float = 10.0):
        self.gain_min, self.windows, self.hold_s = gain_min, windows, hold_s
        self.branch = "A"  # INIT: A preferred at start
        self.candidate: str | None = None
        self.count = 0
        self.last_switch = -math.inf
        self.valid_streak = {arc: 2 for arc in LINK}

    @staticmethod
    def joint(weights: dict, branch: str) -> float | None:
        aller, retour = BRANCHES[branch]
        a, r = path_cost(aller, weights), path_cost(retour, weights)
        return None if a is None or r is None else round(a + r, 6)

    def usable(self, branch: str) -> bool:
        aller, retour = BRANCHES[branch]
        return all(self.valid_streak[a] >= self.windows for a in aller + retour)

    def step(self, t: float, view) -> tuple[str | None, float | None, float | None]:
        down = set(view.down_arcs())
        for arc in LINK:
            self.valid_streak[arc] = 0 if arc in down else self.valid_streak[arc] + 1
        weights = view.weights()
        ja, jb = self.joint(weights, "A"), self.joint(weights, "B")
        other = "B" if self.branch == "A" else "A"
        if not self.usable(self.branch):
            self.count, self.candidate = 0, None
            if self.usable(other):
                return self._switch(t, other, "PHYS_FAILURE"), ja, jb
            return None, ja, jb
        j_cur = ja if self.branch == "A" else jb
        j_oth = jb if self.branch == "A" else ja
        if j_cur is None or j_oth is None or not self.usable(other) or view.incomplete_arcs():
            self.count, self.candidate = 0, None
            return None, ja, jb
        gain = (j_cur - j_oth) / j_cur if j_cur > 0 else 0.0
        if gain >= self.gain_min - 1e-9:
            self.count = self.count + 1 if self.candidate == other else 1
            self.candidate = other
            if self.count >= self.windows and t - self.last_switch >= self.hold_s:
                return self._switch(t, other, "OPTIM_GAIN"), ja, jb
        else:
            self.count, self.candidate = 0, None
        return None, ja, jb

    def _switch(self, t: float, branch: str, reason: str) -> str:
        self.branch, self.last_switch = branch, t
        self.count, self.candidate = 0, None
        return reason


def run_trace(profile: str, strategy: str, router_factory=ReferenceGuards) -> dict:
    run_id = f"synthetic-RSK05-{profile}-{strategy}"
    service = RiskQosService(strategy, run_id=run_id)
    detector = DetectionService()
    router = router_factory()
    rows, switches = [], []
    t = WINDOW
    while t <= RUN_S + 1e-9:
        branch_used = router.branch
        for rec in windows_for(profile, t, branch_used, run_id, service.config_hash):
            service.on_metric(rec, t)
            service.on_anomaly(detector.process(rec, t).active, t)
        view = service.tick(t)
        reason, ja, jb = router.step(t, view)
        if reason:
            switches.append({"t": t, "to": router.branch, "reason": reason})
        link = view.risk.links[EXPOSED]
        rows.append({
            "t": t, "branch": branch_used, "perturbed": perturbed(profile, t), "l24_down": l24_down(profile, t),
            "R_s2_s4": link["risk"], "R_node_s2": view.risk.nodes["node:s2"]["risk"],
            "last_alert_time": link["last_alert_time"], "q_s2_s4": view.qos[EXPOSED]["q"],
            "J_A": ja, "J_B": jb, "decision": reason,
        })
        t = round(t + WINDOW, 6)
    return {"profile": profile, "strategy": strategy, "run_id": run_id,
            "rows": rows, "switches": switches, "summary": summarize(profile, strategy, rows, switches)}


def summarize(profile: str, strategy: str, rows: list[dict], switches: list[dict]) -> dict:
    alerts = sorted({r["last_alert_time"] for r in rows if r["last_alert_time"] is not None})
    first_alert = alerts[0] if alerts else None
    last_alert = alerts[-1] if alerts else None
    recovery = None
    if last_alert is not None:
        recovery = next((r["t"] for r in rows if r["t"] > last_alert and r["R_s2_s4"] is not None
                         and r["R_s2_s4"] < RECOVERY_INDICATOR), None)
    event_end = INTERMITTENT[-1][1] if profile == "I" else EVENT[1]
    leave = next((s for s in switches if s["to"] == "B"), None)
    back = next((s for s in switches if s["to"] == "A" and s["t"] >= event_end), None)
    at_back = next((r for r in rows if back and r["t"] == back["t"]), None)
    before_back = next((r for r in rows if back and r["t"] == back["t"] - WINDOW), None)
    return {
        "event_end_t": event_end,
        "first_confirmed_alert_t": first_alert,
        "detection_s": None if first_alert is None else first_alert - EVENT[0],
        "last_confirmed_alert_t": last_alert,
        "leave_A_t": leave and leave["t"],
        "leave_reason": leave and leave["reason"],
        "return_to_A_t": back and back["t"],
        "R_at_return": at_back and at_back["R_s2_s4"],
        "R_one_window_before_return": before_back and before_back["R_s2_s4"],
        "J_A_at_return": at_back and at_back["J_A"],
        "J_B_at_return": at_back and at_back["J_B"],
        "score_below_0_15_t": recovery,
        "return_minus_score_recovery_s": None if back is None or recovery is None else back["t"] - recovery,
        "switches_excluding_init": len(switches),
        "final_branch": rows[-1]["branch"] if not switches or switches[-1]["t"] < rows[-1]["t"] else switches[-1]["to"],
    }


def git_revision() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RSK-05 synthetic traces")
    parser.add_argument("--out", default=str(ROOT / "results" / "rsk-05"))
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    traces = [run_trace(p, s) for p, s in B1 + B3]
    summary = {
        "status": "synthetic_analytic_not_network_measurement",
        "task": "RSK-05",
        "git_revision_before_commit": git_revision(),
        "command": "python tests/integration/rsk05_traces.py --out results/rsk-05",
        "python": sys.version.split()[0],
        "inputs": "analytic profiles of the design report (N, B, F6, F12, I, D), windows of 2 s, 300 s",
        "real_code": ["controller.detector.DetectionService (threshold)", "controller.risk.RiskQosService"],
        "router": "ReferenceGuards in this file (RTE-02 rules of the report), to be replaced by controller/routing",
        "installation": "assumed immediate; no Flow Manager in the loop",
        "analytic_return_threshold_R": round((0.9 * 0.404 - 0.164) / 1.5, 6),
        "traces": {f"{t['profile']}-{t['strategy']}": t["summary"] for t in traces},
    }
    (out / "resume-traces.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with open(out / "traces-F6-F12-I.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["profile", "strategy", "t", "branch", "perturbed", "R_s2_s4", "R_node_s2", "J_A", "J_B", "decision"])
        for trace in traces:
            if trace["profile"] not in {"F6", "F12", "I"}:
                continue
            for r in trace["rows"]:
                writer.writerow([trace["profile"], trace["strategy"], r["t"], r["branch"], int(r["perturbed"]),
                                 r["R_s2_s4"], r["R_node_s2"], r["J_A"], r["J_B"], r["decision"] or ""])
    for key, s in summary["traces"].items():
        print(f"{key:10s} leave={s['leave_A_t']} return={s['return_to_A_t']} "
              f"R@return={s['R_at_return']} R<0.15@{s['score_below_0_15_t']} switches={s['switches_excluding_init']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
