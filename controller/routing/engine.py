"""Routing state machine: branch choice, guardrails, failure and reconciliation.

Covers RTE-01 to RTE-05 without any OS-Ken dependency.  The engine is fed
three kinds of inputs, all stamped with the shared monotonic clock (seconds):

* ``on_window``        a 2 s measurement window (QoS cost and risk per arc);
* ``on_link_status``   a physical UP/DOWN event of a transit link;
* ``on_install_result`` an ``InstallResult`` from the Flow Manager.

It returns ``RouteDecision`` dicts (contract ``collective-1.1``) and one
``routing_log`` record per input.  A decision is never treated as active until
a matching, verified ``InstallResult`` arrives (design p. 26).

Algorithm per window or event (design p. 26)::

    1. update UP/DOWN links and their readmission
    2. installation pending          -> wait for its result
    3. no bidirectional branch        -> NO_PATH
    4. no known active branch         -> INIT / RECOVERY (best measurable, else A, else B)
    5. active branch cut              -> PHYS_FAILURE now (STALE_FALLBACK if unmeasurable)
    6. incomplete measurements        -> keep, degraded
    7. compare J(A), J(B); tie keeps the current branch
    8. gain >= 10 %, 2 consecutive windows, 10 s since last switch -> OPTIM_GAIN

"Pending" is checked before failure handling: only one generation may be
outstanding, and a failure during an installation is reported by the Flow
Manager before a new decision (design p. 26).  The install timeout (2 s)
bounds that wait.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
from pathlib import Path
from typing import Iterable, Mapping

from .cost import COMPARE_TOLERANCE, BranchCost, branch_cost, relative_gain
from .topology import BRANCHES, Branch, branch_from_paths

LOG = logging.getLogger(__name__)
SCHEMA_VERSION = "collective-1.1"
FLOW_ID = "h1-h2"


@dataclass(frozen=True)
class RoutingConfig:
    lam: float = 0.5
    gain_min: float = 0.10
    confirmation_windows: int = 2
    hold_s: float = 10.0
    max_window_gap_s: float = 3.0
    readmit_windows: int = 2
    install_timeout_s: float = 2.0
    retry_s: float = 10.0
    max_failures: int = 3

    @classmethod
    def from_topology(cls, topology: Mapping[str, object], lam: float) -> "RoutingConfig":
        """Guardrails from ``topology.json``; ``lam`` depends on the strategy (Q: 0)."""

        routing = topology.get("routing", {})  # type: ignore[union-attr]
        return cls(
            lam=lam,
            gain_min=float(routing.get("gain_min", cls.gain_min)),
            confirmation_windows=int(
                routing.get("confirmation_windows", cls.confirmation_windows)
            ),
            hold_s=float(routing.get("hold_s", cls.hold_s)),
        )


@dataclass(frozen=True)
class RoutingWindow:
    """One coherent snapshot: per-arc q_e and aggregated r_e (``None`` = unknown)."""

    t: float
    qos: Mapping[str, float | None]
    risk: Mapping[str, float | None] = field(default_factory=dict)


@dataclass(frozen=True)
class StepResult:
    decision: dict | None
    log: dict


@dataclass
class _Pending:
    generation: int
    target: str | None
    reason: str
    degraded: bool
    sent_t: float


def window_from_view(view: object, arcs: Mapping[str, str]) -> RoutingWindow:
    """Turn a ``controller.risk.RiskQosView`` into a routing window.

    ``arcs`` maps contract entity ids (``s2->s4``) to catalogue arc ids
    (``L24:s2>s4``), see ``topology.arc_index``.  A QoS cost that is stale, or
    a risk that is invalid or stale, is unknown for the router: normal routing
    is then blocked on the branch concerned (design p. 21 and 25).
    """

    qos: dict[str, float | None] = {}
    risk: dict[str, float | None] = {}
    for entity, arc in arcs.items():
        record = view.qos.get(entity)  # type: ignore[attr-defined]
        usable_q = record is not None and record["q"] is not None and not record["stale"]
        qos[arc] = float(record["q"]) if usable_q else None
        snap = view.risk.arcs.get(entity)  # type: ignore[attr-defined]
        usable_r = (
            snap is not None and snap["valid"] and not snap["stale"] and snap["risk"] is not None
        )
        risk[arc] = float(snap["risk"]) if usable_r else None
    return RoutingWindow(float(view.t), qos, risk)  # type: ignore[attr-defined]


def down_links(view: object, arcs: Mapping[str, str]) -> set[str]:
    """Links with an arc declared DOWN by the collector (``link_down`` flag).

    The controller forwards them to ``RoutingEngine.on_link_status`` alongside
    the OpenFlow PortStatus events.
    """

    return {arcs[entity].split(":")[0] for entity in view.down_arcs()}  # type: ignore[attr-defined]


class RoutingEngine:
    def __init__(
        self,
        branches: Mapping[str, Branch],
        config: RoutingConfig,
        run_id: str,
        config_hash: str,
    ) -> None:
        if set(branches) != set(BRANCHES):
            raise ValueError("branches must contain exactly A and B")
        self.branches = dict(branches)
        self.config = config
        self.run_id = run_id
        self.config_hash = config_hash

        self.active: str | None = None
        self.active_generation = 0
        self.generation = 0
        self.pending: _Pending | None = None
        self.last_switch_t: float | None = None
        self.started = False
        self.unavailable = False
        self.degraded = False
        self.failures = 0
        self.retry_after: float | None = None
        self.error = False

        self.candidate: str | None = None
        self.confirmations = 0
        self._prev_window_t: float | None = None
        self.last_window: RoutingWindow | None = None

        links = set().union(*(b.links for b in self.branches.values()))
        self.link_up = {link: True for link in links}
        self.readmit: dict[str, int] = {}

        self.decisions: list[dict] = []
        self.routing_log: list[dict] = []

    # ------------------------------------------------------------------ inputs
    def on_window(self, window: RoutingWindow) -> StepResult:
        if self._prev_window_t is not None and window.t <= self._prev_window_t:
            record = self._record(window.t, "window", "ignored_non_increasing_time")
            return StepResult(None, record)
        self.check_timeout(window.t)
        self._update_readmission(window)
        self.last_window = window
        result = self._decide(window.t, window)
        self._prev_window_t = window.t
        return result

    def on_link_status(self, link_id: str, up: bool, now: float) -> StepResult:
        if link_id not in self.link_up:
            return StepResult(None, self._record(now, "link_event", "ignored_unknown_link"))
        self.check_timeout(now)
        was_up = self.link_up[link_id]
        self.link_up[link_id] = up
        if not up:
            self.readmit.pop(link_id, None)
        elif not was_up:
            self.readmit[link_id] = 0
        return self._decide(now, None, event=f"{link_id}:{'UP' if up else 'DOWN'}")

    def on_install_result(self, result: Mapping[str, object], now: float) -> dict:
        gen = result.get("generation")
        if (
            result.get("run_id") != self.run_id
            or result.get("config_hash") != self.config_hash
            or result.get("flow_id") != FLOW_ID
        ):
            return self._record(now, "install_result", "rejected_foreign_result", generation=gen)
        if gen != self.generation:
            # An answer to an older attempt never validates the current one.
            return self._record(now, "install_result", "ignored_stale_generation", generation=gen)

        pending = self.pending
        verified = self._is_verified_success(result)
        if pending is None or pending.generation != gen:
            # Late answer to the latest generation after its timeout: it tells
            # the real state, so reconcile, but there is nothing to retry.
            self._reconcile(result)
            if verified:
                self._clear_failures()
                self.last_switch_t = now
            return self._record(now, "install_result", "late_result_reconciled", generation=gen)

        self.pending = None
        if pending.target is None:
            ok = result.get("status") == "UNAVAILABLE"
        else:
            ok = verified and branch_from_paths(
                self.branches, result.get("active_paths")  # type: ignore[arg-type]
            ) == pending.target

        if ok:
            self.active = pending.target
            self.active_generation = int(gen)  # type: ignore[arg-type]
            self.unavailable = pending.target is None
            self.degraded = pending.degraded or self.unavailable
            if pending.target is not None:
                self.last_switch_t = now
            self._clear_failures()
            action = "install_confirmed"
        else:
            self._register_failure(now)
            self._reconcile(result)
            action = "install_failed"
        return self._record(
            now, "install_result", action, generation=gen, status=result.get("status")
        )

    def check_timeout(self, now: float) -> dict | None:
        pending = self.pending
        if pending is None or now - pending.sent_t <= self.config.install_timeout_s:
            return None
        self.pending = None
        # Do not assume the previous path is still active (design p. 26).
        self.active = None
        self._register_failure(now)
        return self._record(now, "timeout", "install_timeout", generation=pending.generation)

    def reset_error(self) -> None:
        """Operator action after the error state (3 consecutive failures)."""

        self._clear_failures()

    # ---------------------------------------------------------------- decision
    def _decide(self, now: float, window: RoutingWindow | None, event: str | None = None) -> StepResult:
        kind = "window" if window else "link_event"
        costs = self._costs(window or self.last_window)
        available = [b for b in BRANCHES if self._available(b)]
        extra = {"costs": _costs_log(costs), "available": available}
        if event:
            extra["event"] = event

        if self.pending is not None:
            self._reset_confirmation()
            return self._no_change(now, kind, "wait_install", extra)
        if self.error:
            return self._no_change(now, kind, "error_hold", extra)

        if not available:
            self._reset_confirmation()
            if self.unavailable:
                return self._no_change(now, kind, "no_path_kept", extra)
            return self._emit(now, kind, "NO_PATH", None, None, None, True, extra)

        if self.active is None or self.unavailable:
            if self.retry_after is not None and now < self.retry_after:
                return self._no_change(now, kind, "wait_retry", extra)
            reason = "RECOVERY" if self.started else "INIT"
            measurable = [costs[b] for b in available if costs.get(b) is not None]
            if measurable:
                best = min(measurable, key=lambda c: (c.total, BRANCHES.index(c.branch)))
                return self._emit(now, kind, reason, best.branch, best, None, False, extra)
            target = "A" if "A" in available else "B"
            return self._emit(now, kind, reason, target, None, None, True, extra)

        if self.active not in available:
            # Physical failure bypasses gain, confirmation and hold (design p. 25).
            target = available[0]
            cost = costs.get(target)
            reason = "PHYS_FAILURE" if cost is not None else "STALE_FALLBACK"
            return self._emit(now, kind, reason, target, cost, None, cost is None, extra)

        if window is None:
            return self._no_change(now, kind, "event_no_change", extra)

        other = "B" if self.active == "A" else "A"
        if other not in available:
            self._reset_confirmation()
            return self._no_change(now, kind, "single_branch", extra)
        current, candidate = costs.get(self.active), costs.get(other)
        if current is None or candidate is None:
            self._reset_confirmation()
            self.degraded = True
            return self._no_change(now, kind, "incomplete_measurements", extra)
        self.degraded = False

        if candidate.total >= current.total - COMPARE_TOLERANCE:
            self._reset_confirmation()
            return self._no_change(now, kind, "current_is_best", extra)
        gain = relative_gain(current.total, candidate.total)
        extra["gain"] = gain
        extra["candidate"] = other
        if gain is None or gain < self.config.gain_min - COMPARE_TOLERANCE:
            self._reset_confirmation()
            return self._no_change(now, kind, "gain_below_min", extra)

        contiguous = (
            self._prev_window_t is not None
            and window.t - self._prev_window_t <= self.config.max_window_gap_s
        )
        if self.candidate == other and contiguous:
            self.confirmations += 1
        else:
            self.candidate, self.confirmations = other, 1
        if self.confirmations < self.config.confirmation_windows:
            return self._no_change(now, kind, "confirming", extra)
        if self.last_switch_t is not None and now - self.last_switch_t < self.config.hold_s:
            extra["hold_remaining_s"] = self.config.hold_s - (now - self.last_switch_t)
            return self._no_change(now, kind, "hold", extra)
        if self.retry_after is not None and now < self.retry_after:
            return self._no_change(now, kind, "wait_retry", extra)
        return self._emit(now, kind, "OPTIM_GAIN", other, candidate, current, False, extra)

    def _emit(
        self,
        now: float,
        kind: str,
        reason: str,
        target: str | None,
        cost: BranchCost | None,
        old_cost: BranchCost | None,
        degraded: bool,
        extra: dict,
    ) -> StepResult:
        self.generation += 1
        gain = relative_gain(old_cost.total, cost.total) if (cost and old_cost) else None
        snapshot_t = self.last_window.t if self.last_window is not None else now
        decision = {
            "schema_version": SCHEMA_VERSION,
            "run_id": self.run_id,
            "config_hash": self.config_hash,
            "flow_id": FLOW_ID,
            "direction": "aller_retour",
            "old_path": self.branches[self.active].paths() if self.active else None,
            "new_path": self.branches[target].paths() if target else None,
            "qos_cost": cost.qos_cost if cost else None,
            "risk_cost": cost.risk_cost if cost else None,
            "total_cost": cost.total if cost else None,
            "old_total_cost": old_cost.total if old_cost else None,
            "gain": round(gain, 6) if gain is not None else None,
            "snapshot_time_s": snapshot_t,
            "decision_time": now,
            "reason": reason,
            "degraded": degraded,
            "generation": self.generation,
        }
        self.pending = _Pending(self.generation, target, reason, degraded, now)
        self.started = True
        self._reset_confirmation()
        self.decisions.append(decision)
        LOG.info(
            "route_decision run_id=%s generation=%d reason=%s target=%s",
            self.run_id, self.generation, reason, target,
        )
        record = self._record(
            now, kind, "emit", reason=reason, target=target, generation=self.generation, **extra
        )
        return StepResult(decision, record)

    # ----------------------------------------------------------------- helpers
    def _no_change(self, now: float, kind: str, action: str, extra: dict) -> StepResult:
        return StepResult(None, self._record(now, kind, action, **extra))

    def _record(self, now: float, kind: str, action: str, **extra: object) -> dict:
        record = {
            "run_id": self.run_id,
            "t_monotonic_s": now,
            "kind": kind,
            "action": action,
            "active": self.active,
            "active_generation": self.active_generation,
            "pending_generation": self.pending.generation if self.pending else None,
            "candidate": self.candidate,
            "confirmations": self.confirmations,
            "degraded": self.degraded,
            "failures": self.failures,
            "error": self.error,
            **extra,
        }
        self.routing_log.append(record)
        return record

    def _costs(self, window: RoutingWindow | None) -> dict[str, BranchCost | None]:
        if window is None:
            return {b: None for b in BRANCHES}
        return {
            name: branch_cost(branch, window.qos, window.risk, self.config.lam)
            for name, branch in self.branches.items()
        }

    def _available(self, name: str) -> bool:
        return all(
            self.link_up[link] and link not in self.readmit
            for link in self.branches[name].links
        )

    def _update_readmission(self, window: RoutingWindow) -> None:
        for link in list(self.readmit):
            arcs = [
                arc
                for branch in self.branches.values()
                for arc in branch.arcs
                if arc.startswith(f"{link}:")
            ]
            if arcs and all(window.qos.get(arc) is not None for arc in arcs):
                self.readmit[link] += 1
            else:
                self.readmit[link] = 0
            if self.readmit[link] >= self.config.readmit_windows:
                del self.readmit[link]

    def _reset_confirmation(self) -> None:
        self.candidate = None
        self.confirmations = 0

    def _is_verified_success(self, result: Mapping[str, object]) -> bool:
        return (
            result.get("status") == "SUCCESS"
            and result.get("verification_status") == "PASSED"
            and result.get("active_generation") == result.get("generation")
        )

    def _reconcile(self, result: Mapping[str, object]) -> None:
        branch = branch_from_paths(self.branches, result.get("active_paths"))  # type: ignore[arg-type]
        self.active = branch
        active_gen = result.get("active_generation")
        self.active_generation = int(active_gen) if isinstance(active_gen, int) else 0  # type: ignore[arg-type]
        if branch is None:
            self.degraded = True

    def _register_failure(self, now: float) -> None:
        self.failures += 1
        self.retry_after = now + self.config.retry_s
        self.degraded = True
        if self.failures >= self.config.max_failures:
            self.error = True
            LOG.error("routing_error run_id=%s failures=%d", self.run_id, self.failures)

    def _clear_failures(self) -> None:
        self.failures = 0
        self.retry_after = None
        self.error = False


def _costs_log(costs: Mapping[str, BranchCost | None]) -> dict:
    return {
        name: (
            {"qos": c.qos_cost, "risk": c.risk_cost, "total": c.total} if c is not None else None
        )
        for name, c in costs.items()
    }


def write_jsonl(path: str | Path, records: Iterable[Mapping[str, object]]) -> None:
    """Write ``routing_log.jsonl`` or ``decisions`` records, one JSON per line."""

    with Path(path).open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
