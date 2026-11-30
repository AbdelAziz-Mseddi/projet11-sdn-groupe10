"""RTE-01 to RTE-05: cost, guardrails, failure and reconciliation.

All inputs are synthetic and taken from the analytical examples of the design
document (p. 22-26).  Arc costs and risks are produced by Kallel's modules
(``controller.qos.qos_cost``, ``controller.risk.aggregate``) and pass through
the routing adapter ``window_from_view``.  They check the computation, not
emulated performance.
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator

from controller.qos import qos_cost as kallel_qos_cost
from controller.risk.aggregate import aggregate
from controller.risk.service import RiskQosView
from controller.risk.strategy import strategy
from controller.routing import (
    RoutingConfig,
    RoutingEngine,
    RoutingWindow,
    arc_index,
    branch_cost,
    build_branches,
    down_links,
    relative_gain,
    window_from_view,
)

ROOT = Path(__file__).resolve().parents[2]
TOPOLOGY = json.loads((ROOT / "config" / "topology.json").read_text(encoding="utf-8"))
BRANCHES = build_branches(TOPOLOGY)
DECISION_SCHEMA = Draft202012Validator(
    json.loads((ROOT / "contracts" / "RouteDecision.schema.json").read_text(encoding="utf-8"))
)
INSTALL_SCHEMA = Draft202012Validator(
    json.loads((ROOT / "contracts" / "InstallResult.schema.json").read_text(encoding="utf-8"))
)
CAP = 10_000_000
NOMINAL_DELAY = {"L12": 2, "L24": 2, "L13": 5, "L34": 5}
ARCS = arc_index(TOPOLOGY)  # "s2->s4" -> "L24:s2>s4"
ALL_ARCS = list(ARCS.values())
RUN, HASH = "test-run", "sha256:test"


def qos_cost(data_bps, flow_bps, capacity_bps, delay_ms, loss_ratio) -> float:
    return kallel_qos_cost(
        data_bps=data_bps, flow_bps=flow_bps, capacity_bps=capacity_bps,
        delay_ms=delay_ms, loss_ratio=loss_ratio,
    ).q


def _arc(key: str) -> str:
    """``L24_s2_s4`` -> ``L24:s2>s4``."""

    return key.replace("_", ":", 1).replace("_", ">")


def _link_snapshot(entity: str, risk: float | None) -> dict:
    return {
        "schema_version": "collective-1.1", "run_id": RUN, "config_hash": HASH,
        "entity_id": entity, "entity_type": "link", "t_monotonic_s": 0.0,
        "risk": risk, "last_alert_time": None, "half_life_s": 30.0,
        "memory_mode": "decay", "valid": risk is not None, "stale": False,
    }


def make_view(t: float, qos: dict, risk_links: dict, down=()) -> RiskQosView:
    """A RiskQosView as Kallel's service returns it, from per-arc values."""

    entity_of = {arc: entity for entity, arc in ARCS.items()}
    qos_records = {
        entity_of[arc]: {
            "q": None if arc in down else q,
            "stale": False,
            "status": "DOWN" if arc in down else ("OK" if q is not None else "INCOMPLETE"),
        }
        for arc, q in qos.items()
    }
    links = [_link_snapshot(entity_of[arc], r) for arc, r in risk_links.items()]
    downs = [entity_of[arc] for arc in down]
    return RiskQosView(t, strategy("RD30"), qos_records, aggregate(links, t, down=downs))


def nominal_qos(**overrides: float | None) -> dict[str, float | None]:
    """q_e per arc with zero external load; overrides keyed by arc id with ':' / '>' replaced."""

    qos: dict[str, float | None] = {
        arc: qos_cost(0, 0, CAP, NOMINAL_DELAY[arc.split(":")[0]], 0) for arc in ALL_ARCS
    }
    for key, value in overrides.items():
        qos[_arc(key)] = value
    return qos


F6 = qos_cost(0.6 * CAP, 0, CAP, 3, 0)
F12 = qos_cost(CAP, 0, CAP, 18, 0.15)


def zero_risk(**overrides: float | None) -> dict[str, float | None]:
    """Effective r_e per arc (RSK-03 aggregation), as the router receives it."""

    risk = {arc: 0.0 for arc in ALL_ARCS}
    for key, value in overrides.items():
        risk[_arc(key)] = value
    return window_from_view(make_view(0.0, nominal_qos(), risk), ARCS).risk


def window(t: float, qos=None, risk=None) -> RoutingWindow:
    return RoutingWindow(t, qos or nominal_qos(), risk if risk is not None else zero_risk())


def install_result(decision: dict, status: str = "SUCCESS", **overrides) -> dict:
    ok = status == "SUCCESS"
    result = {
        "schema_version": "collective-1.1",
        "run_id": RUN,
        "config_hash": HASH,
        "flow_id": "h1-h2",
        "generation": decision["generation"],
        "status": status,
        "start_time": decision["decision_time"],
        "end_time": decision["decision_time"] + 0.5,
        "active_generation": decision["generation"] if ok else None,
        "active_paths": decision["new_path"] if ok else None,
        "installed_switches": ["s1", "s2", "s3", "s4"] if ok else [],
        "verification_status": "PASSED" if ok else "FAILED",
        "error_code": None if ok else "TEST",
        "error_message": None if ok else "synthetic failure",
        "rollback_performed": not ok,
    }
    result.update(overrides)
    INSTALL_SCHEMA.validate(result)
    return result


class EngineCase(unittest.TestCase):
    lam = 0.5

    def setUp(self) -> None:
        self.engine = RoutingEngine(
            BRANCHES, RoutingConfig.from_topology(TOPOLOGY, self.lam), RUN, HASH
        )

    def step(self, w: RoutingWindow) -> dict | None:
        decision = self.engine.on_window(w).decision
        if decision is not None:
            DECISION_SCHEMA.validate(decision)
        return decision

    def confirm(self, decision: dict, now: float, **kw) -> None:
        self.engine.on_install_result(install_result(decision, **kw), now)

    def start_on_a(self) -> None:
        decision = self.step(window(0))
        self.assertEqual(decision["reason"], "INIT")
        self.assertEqual(decision["new_path"]["aller"], ["h1", "s1", "s2", "s4", "h2"])
        self.confirm(decision, 0.5)
        self.assertEqual(self.engine.active, "A")


class TopologyTests(unittest.TestCase):
    def test_branches_use_transit_arcs_in_both_directions(self) -> None:
        a = BRANCHES["A"]
        self.assertEqual(a.aller_arcs, ("L12:s1>s2", "L24:s2>s4"))
        self.assertEqual(a.retour_arcs, ("L24:s4>s2", "L12:s2>s1"))
        self.assertEqual(a.retour, tuple(reversed(a.aller)))
        self.assertEqual(BRANCHES["B"].links, frozenset({"L13", "L34"}))


class CostTests(unittest.TestCase):
    """Table p. 24 of the design document."""

    def cost(self, qos, risk=None, lam=0.0):
        return {
            name: branch_cost(b, qos, risk or zero_risk(), lam).total
            for name, b in BRANCHES.items()
        }

    def test_normal_costs(self) -> None:
        self.assertEqual(self.cost(nominal_qos()), {"A": 0.164, "B": 0.404})
        forward = sum(nominal_qos()[arc] for arc in BRANCHES["A"].aller_arcs)
        self.assertAlmostEqual(forward, 0.082)

    def test_f6_keeps_a_because_the_cost_is_joint(self) -> None:
        costs = self.cost(nominal_qos(L24_s2_s4=F6))
        self.assertEqual(costs, {"A": 0.364, "B": 0.404})

    def test_f12_gain(self) -> None:
        costs = self.cost(nominal_qos(L24_s2_s4=F12))
        self.assertEqual(costs["A"], 1.084)
        self.assertAlmostEqual(relative_gain(costs["A"], costs["B"]), 0.627, places=3)

    def test_f6_with_risk_and_transit_node(self) -> None:
        risk = zero_risk(L24_s2_s4=0.8)
        self.assertEqual(risk["L12:s1>s2"], 0.8)  # enters s2
        self.assertEqual(risk["L24:s4>s2"], 0.8)  # enters s2
        self.assertEqual(risk["L12:s2>s1"], 0.0)  # leaves s2 towards s1
        costs = self.cost(nominal_qos(L24_s2_s4=F6), risk, lam=0.5)
        self.assertEqual(costs, {"A": 1.564, "B": 0.404})
        self.assertAlmostEqual(relative_gain(1.564, 0.404), 0.742, places=3)

    def test_return_to_a_requires_r_below_about_0_133(self) -> None:
        for r, expected in ((0.133, True), (0.134, False)):
            a = self.cost(nominal_qos(), zero_risk(L24_s2_s4=r), lam=0.5)["A"]
            self.assertAlmostEqual(a, 0.164 + 1.5 * r, places=6)
            self.assertEqual(relative_gain(0.404, a) >= 0.10, expected, r)

    def test_missing_values_are_not_zero(self) -> None:
        qos = nominal_qos(L24_s2_s4=None)
        self.assertIsNone(branch_cost(BRANCHES["A"], qos, zero_risk(), 0.0))
        self.assertIsNotNone(branch_cost(BRANCHES["B"], qos, zero_risk(), 0.0))
        risk = zero_risk(L34_s3_s4=None)
        self.assertIsNone(risk["L34:s3>s4"])
        self.assertIsNone(branch_cost(BRANCHES["B"], nominal_qos(), risk, 0.5))
        self.assertIsNotNone(branch_cost(BRANCHES["B"], nominal_qos(), risk, 0.0))

    def test_unknown_risk_on_a_transit_arc_blocks_its_branch(self) -> None:
        # s1->s3 unknown: node s3 becomes stale, so both arcs entering s3 are unusable.
        risk = zero_risk(L13_s1_s3=None)
        self.assertIsNone(risk["L13:s1>s3"])
        self.assertIsNone(risk["L34:s4>s3"])
        self.assertEqual(risk["L12:s1>s2"], 0.0)


class ChoiceTests(EngineCase):
    """RTE-01 and RTE-04."""

    def test_init_picks_best_branch_and_waits_for_install(self) -> None:
        decision = self.step(window(0))
        self.assertEqual(decision["reason"], "INIT")
        self.assertEqual(decision["generation"], 1)
        self.assertEqual(decision["total_cost"], 0.164)
        self.assertIsNone(decision["old_path"])
        self.assertEqual(
            decision["new_path"]["retour"], list(reversed(decision["new_path"]["aller"]))
        )
        self.assertIsNone(self.engine.active)  # not a success before InstallResult
        self.assertIsNone(self.step(window(2)))  # one pending generation only
        self.assertEqual(self.engine.routing_log[-1]["action"], "wait_install")
        self.confirm(decision, 2.5)
        self.assertEqual(self.engine.active, "A")

    def test_init_without_measurements_prefers_a_degraded(self) -> None:
        decision = self.step(window(0, qos=nominal_qos(L12_s1_s2=None, L34_s4_s3=None)))
        self.assertEqual(decision["reason"], "INIT")
        self.assertTrue(decision["degraded"])
        self.assertIsNone(decision["total_cost"])
        self.assertEqual(decision["new_path"]["aller"][2], "s2")

    def test_tie_keeps_current_branch(self) -> None:
        self.start_on_a()
        qos = nominal_qos()
        for arc in BRANCHES["A"].arcs:
            qos[arc] = qos["L13:s1>s3"]
        for t in range(2, 30, 2):
            self.assertIsNone(self.step(window(t, qos)))
        self.assertEqual(self.engine.routing_log[-1]["action"], "current_is_best")


class GuardrailTests(EngineCase):
    """RTE-02."""

    def test_switch_needs_two_windows_and_hold(self) -> None:
        self.start_on_a()  # installed at t=0.5 -> hold until 10.5
        f12 = nominal_qos(L24_s2_s4=F12)
        self.assertIsNone(self.step(window(6, f12)))
        self.assertEqual(self.engine.routing_log[-1]["action"], "confirming")
        self.assertIsNone(self.step(window(8, f12)))
        self.assertEqual(self.engine.routing_log[-1]["action"], "hold")
        self.assertIsNone(self.step(window(10, f12)))
        decision = self.step(window(12, f12))
        self.assertEqual(decision["reason"], "OPTIM_GAIN")
        self.assertEqual(decision["old_total_cost"], 1.084)
        self.assertEqual(decision["total_cost"], 0.404)
        self.assertAlmostEqual(decision["gain"], 0.627, places=3)
        self.assertEqual(decision["old_path"]["aller"][2], "s2")
        self.assertEqual(decision["new_path"]["aller"][2], "s3")

    def test_fluctuations_do_not_switch(self) -> None:
        self.start_on_a()
        f12 = nominal_qos(L24_s2_s4=F12)
        for t in range(20, 80, 4):
            self.assertIsNone(self.step(window(t, f12)))
            self.assertIsNone(self.step(window(t + 2)))
        self.assertEqual(self.engine.active, "A")

    def test_invalid_window_resets_confirmation(self) -> None:
        self.start_on_a()
        f12 = nominal_qos(L24_s2_s4=F12)
        self.assertIsNone(self.step(window(20, f12)))
        self.assertIsNone(self.step(window(22, nominal_qos(L24_s2_s4=None))))
        self.assertEqual(self.engine.routing_log[-1]["action"], "incomplete_measurements")
        self.assertIsNone(self.step(window(24, f12)))
        self.assertIsNotNone(self.step(window(26, f12)))

    def test_missing_window_breaks_consecutiveness(self) -> None:
        self.start_on_a()
        f12 = nominal_qos(L24_s2_s4=F12)
        self.assertIsNone(self.step(window(20, f12)))
        self.assertIsNone(self.step(window(26, f12)))  # 6 s gap: count restarts
        self.assertIsNotNone(self.step(window(28, f12)))

    def test_stale_risk_blocks_normal_routing(self) -> None:
        self.start_on_a()
        f12 = nominal_qos(L24_s2_s4=F12)
        stale = zero_risk(L13_s1_s3=None)
        for t in (20, 22, 24):
            self.assertIsNone(self.step(window(t, f12, stale)))
        self.assertTrue(self.engine.degraded)

    def test_gain_below_ten_percent(self) -> None:
        self.start_on_a()
        qos = nominal_qos()
        # J(A) = 0.404 / 0.92 -> gain of B = 8 %
        qos["L24:s2>s4"] += 0.404 / 0.92 - 0.164
        for t in range(20, 40, 2):
            self.assertIsNone(self.step(window(t, qos)))
        self.assertEqual(self.engine.routing_log[-1]["action"], "gain_below_min")


class QStrategyTests(EngineCase):
    lam = 0.0

    def test_q_ignores_risk(self) -> None:
        self.start_on_a()
        risk = zero_risk(L24_s2_s4=1.0)
        for t in range(20, 40, 2):
            self.assertIsNone(self.step(window(t, nominal_qos(), risk)))
        self.assertEqual(self.engine.active, "A")


class RiskRecoveryTests(EngineCase):
    def test_return_to_a_follows_cost_not_0_15(self) -> None:
        self.start_on_a()
        f6 = nominal_qos(L24_s2_s4=F6)
        self.step(window(20, f6, zero_risk(L24_s2_s4=0.8)))
        decision = self.step(window(22, f6, zero_risk(L24_s2_s4=0.8)))
        self.assertEqual(decision["total_cost"], 0.404)
        self.assertEqual(decision["old_total_cost"], 1.564)
        self.confirm(decision, 22.5)
        # Risk 0.14 (< 0.15) is not yet enough: gain of A < 10 %.
        for t in (40, 42, 44):
            self.assertIsNone(self.step(window(t, nominal_qos(), zero_risk(L24_s2_s4=0.14))))
        self.step(window(46, nominal_qos(), zero_risk(L24_s2_s4=0.13)))
        back = self.step(window(48, nominal_qos(), zero_risk(L24_s2_s4=0.13)))
        self.assertEqual(back["reason"], "OPTIM_GAIN")
        self.assertEqual(back["new_path"]["aller"][2], "s2")


class FailureTests(EngineCase):
    """RTE-03."""

    def test_cut_bypasses_guardrails(self) -> None:
        self.start_on_a()
        self.step(window(2))
        result = self.engine.on_link_status("L24", False, 3.0)  # hold still active
        decision = result.decision
        DECISION_SCHEMA.validate(decision)
        self.assertEqual(decision["reason"], "PHYS_FAILURE")
        self.assertFalse(decision["degraded"])
        self.assertIsNone(decision["gain"])
        self.assertEqual(decision["new_path"]["aller"][2], "s3")

    def test_cut_without_measurements_is_stale_fallback(self) -> None:
        self.start_on_a()
        self.step(window(2, nominal_qos(L13_s1_s3=None)))
        decision = self.engine.on_link_status("L24", False, 3.0).decision
        DECISION_SCHEMA.validate(decision)
        self.assertEqual(decision["reason"], "STALE_FALLBACK")
        self.assertTrue(decision["degraded"])
        self.assertIsNone(decision["total_cost"])

    def test_no_path_then_recovery(self) -> None:
        self.start_on_a()
        self.step(window(2))
        failover = self.engine.on_link_status("L24", False, 3.0).decision
        self.confirm(failover, 3.5)
        no_path = self.engine.on_link_status("L34", False, 4.0).decision
        DECISION_SCHEMA.validate(no_path)
        self.assertEqual(no_path["reason"], "NO_PATH")
        self.assertIsNone(no_path["new_path"])
        self.engine.on_install_result(install_result(no_path, status="UNAVAILABLE"), 4.5)
        self.assertTrue(self.engine.unavailable)
        self.assertIsNone(self.step(window(6)))  # NO_PATH is not re-emitted
        self.assertIsNone(self.engine.on_link_status("L34", True, 7.0).decision)
        self.assertIsNone(self.step(window(8)))  # first valid window after return
        recovery = self.step(window(10))  # second valid window -> readmitted
        self.assertEqual(recovery["reason"], "RECOVERY")
        self.assertEqual(recovery["new_path"]["aller"][2], "s3")

    def test_returning_link_needs_two_valid_windows(self) -> None:
        self.start_on_a()
        self.step(window(2))
        self.confirm(self.engine.on_link_status("L24", False, 3.0).decision, 3.5)
        self.engine.on_link_status("L24", True, 20.0)
        self.assertIsNone(self.step(window(22)))
        self.assertEqual(self.engine.routing_log[-1]["action"], "single_branch")
        self.assertIsNone(self.step(window(24, nominal_qos(L24_s4_s2=None))))  # reset
        self.assertIsNone(self.step(window(26)))
        self.assertIsNone(self.step(window(28)))  # readmitted, first confirmation
        back = self.step(window(30))
        self.assertEqual(back["reason"], "OPTIM_GAIN")


class ReconciliationTests(EngineCase):
    """RTE-05."""

    def test_old_result_never_validates_new_generation(self) -> None:
        first = self.step(window(0))
        self.engine.check_timeout(3.0)
        self.assertIsNone(self.engine.active)
        second = self.step(window(14))
        self.assertEqual(second["reason"], "RECOVERY")
        self.assertEqual(second["generation"], 2)
        log = self.engine.on_install_result(install_result(first), 14.2)
        self.assertEqual(log["action"], "ignored_stale_generation")
        self.assertIsNone(self.engine.active)
        self.confirm(second, 14.5)
        self.assertEqual(self.engine.active_generation, 2)

    def test_failure_reconciles_and_retries_after_ten_seconds(self) -> None:
        self.start_on_a()
        f12 = nominal_qos(L24_s2_s4=F12)
        self.step(window(20, f12))
        decision = self.step(window(22, f12))
        failed = install_result(
            decision, status="ROLLED_BACK",
            active_generation=1, active_paths=BRANCHES["A"].paths(),
        )
        self.engine.on_install_result(failed, 23.0)
        self.assertEqual(self.engine.active, "A")
        self.assertEqual(self.engine.active_generation, 1)
        for t in (24, 26, 28, 30, 32):
            self.assertIsNone(self.step(window(t, f12)))
        self.assertEqual(self.engine.routing_log[-1]["action"], "wait_retry")
        self.assertEqual(self.step(window(34, f12))["generation"], 3)

    def test_timeout_does_not_assume_old_path(self) -> None:
        self.start_on_a()
        f12 = nominal_qos(L24_s2_s4=F12)
        self.step(window(20, f12))
        decision = self.step(window(22, f12))
        self.step(window(26, f12))
        self.assertIsNone(self.engine.active)
        self.assertTrue(self.engine.degraded)
        late = self.engine.on_install_result(install_result(decision), 27.0)
        self.assertEqual(late["action"], "late_result_reconciled")
        self.assertEqual(self.engine.active, "B")

    def test_three_failures_stop_in_error(self) -> None:
        t = 0.0
        for _ in range(3):
            decision = self.step(window(t))
            self.engine.on_install_result(install_result(decision, status="FAILED_PREPARATION"), t + 1)
            t += 12
        self.assertTrue(self.engine.error)
        self.assertIsNone(self.step(window(t)))
        self.assertEqual(self.engine.routing_log[-1]["action"], "error_hold")

    def test_foreign_result_rejected(self) -> None:
        decision = self.step(window(0))
        log = self.engine.on_install_result(install_result(decision, run_id="other"), 1)
        self.assertEqual(log["action"], "rejected_foreign_result")
        self.assertIsNotNone(self.engine.pending)


class AdapterTests(unittest.TestCase):
    """window_from_view / down_links on a RiskQosView (RSK-04 -> RTE-01)."""

    def test_view_becomes_window(self) -> None:
        risk = {arc: 0.0 for arc in ALL_ARCS}
        risk["L24:s2>s4"] = 0.8
        w = window_from_view(make_view(10.0, nominal_qos(), risk), ARCS)
        self.assertEqual(w.t, 10.0)
        self.assertEqual(branch_cost(BRANCHES["A"], w.qos, w.risk, 0.0).total, 0.164)
        self.assertEqual(w.risk["L12:s1>s2"], 0.8)  # node s2 carried by the entering arc
        self.assertEqual(w.risk["L12:s2>s1"], 0.0)

    def test_stale_cost_is_unknown(self) -> None:
        view = make_view(10.0, nominal_qos(), {arc: 0.0 for arc in ALL_ARCS})
        view.qos["s3->s4"]["stale"] = True
        w = window_from_view(view, ARCS)
        self.assertIsNone(w.qos["L34:s3>s4"])
        self.assertIsNone(branch_cost(BRANCHES["B"], w.qos, w.risk, 0.0))

    def test_down_arcs_become_link_events(self) -> None:
        view = make_view(
            10.0, nominal_qos(), {arc: 0.0 for arc in ALL_ARCS}, down=("L24:s2>s4", "L24:s4>s2")
        )
        self.assertEqual(down_links(view, ARCS), {"L24"})
        w = window_from_view(view, ARCS)
        self.assertIsNone(w.qos["L24:s2>s4"])
        # A down arc is not an expected risk source: B stays measurable.
        self.assertIsNotNone(branch_cost(BRANCHES["B"], w.qos, w.risk, 0.5))


if __name__ == "__main__":
    unittest.main()
