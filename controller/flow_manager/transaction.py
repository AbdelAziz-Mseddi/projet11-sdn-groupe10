"""Coordinated generation plans for FM-03.

This module translates a valid RouteDecision into a transaction that can be
tested without OS-Ken: prepare downstream service rules, wait for barriers,
activate the two service entries, then create InstallResult SUCCESS.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Mapping

from .openflow import OpenFlowRule, encode_rule
from .rules import FlowPlanError, RuleSpec, build_reference_plan


SCHEMA_VERSION = "collective-1.1"
FLOW_ID = "h1-h2"
_MAX_GENERATION = (1 << 48) - 1


class TransactionPhase(str, Enum):
    PREPARE = "prepare"
    ACTIVATE = "activate"
    COMPLETE = "complete"


@dataclass(frozen=True)
class GenerationOperation:
    """One service FlowMod, independent from OS-Ken message objects."""

    switch: str
    rule: OpenFlowRule
    command: str


@dataclass(frozen=True)
class GenerationPlan:
    """All operations and contract data for one service generation."""

    decision: Mapping[str, object]
    branch: str
    prepare: tuple[GenerationOperation, ...]
    activate: tuple[GenerationOperation, ...]

    @property
    def generation(self) -> int:
        return int(self.decision["generation"])

    @property
    def active_paths(self) -> Mapping[str, object]:
        return self.decision["new_path"]  # type: ignore[return-value]


class GenerationTransaction:
    """Barrier-gated FM-03 state for one RouteDecision.

    The OS-Ken adapter sends ``operations()``, waits for all switch barriers,
    then calls ``barriers_confirmed()``.  A SUCCESS result is unavailable until
    both phases have completed.
    """

    def __init__(self, plan: GenerationPlan, start_time: float) -> None:
        self.plan = plan
        self.start_time = float(start_time)
        self.phase = TransactionPhase.PREPARE

    @classmethod
    def from_decision(
        cls, decision: Mapping[str, object], topology: Mapping[str, object], start_time: float
    ) -> "GenerationTransaction":
        return cls(compile_generation(decision, topology), start_time)

    def operations(self) -> tuple[GenerationOperation, ...]:
        if self.phase is TransactionPhase.PREPARE:
            return self.plan.prepare
        if self.phase is TransactionPhase.ACTIVATE:
            return self.plan.activate
        return ()

    def affected_switches(self) -> tuple[str, ...]:
        return tuple(sorted({operation.switch for operation in self.operations()}))

    def barriers_confirmed(self) -> TransactionPhase:
        if self.phase is TransactionPhase.PREPARE:
            self.phase = TransactionPhase.ACTIVATE
        elif self.phase is TransactionPhase.ACTIVATE:
            self.phase = TransactionPhase.COMPLETE
        else:
            raise FlowPlanError("Generation transaction is already complete.")
        return self.phase

    def success_result(self, end_time: float) -> dict[str, object]:
        if self.phase is not TransactionPhase.COMPLETE:
            raise FlowPlanError("Activation barriers must complete before reporting SUCCESS.")
        return _result(
            self.plan.decision,
            status="SUCCESS",
            start_time=self.start_time,
            end_time=end_time,
            active_generation=self.plan.generation,
            active_paths=self.plan.active_paths,
            installed_switches=tuple(
                sorted({operation.switch for operation in self.plan.prepare + self.plan.activate})
            ),
            verification_status="PASSED",
        )


def compile_generation(decision: Mapping[str, object], topology: Mapping[str, object]) -> GenerationPlan:
    """Compile a non-NO_PATH RouteDecision into prepare then activate rules."""

    _validate_decision(decision)
    if decision["reason"] == "NO_PATH":
        raise FlowPlanError("NO_PATH has no rules to install; use unavailable_result().")

    branch = _branch_for_paths(decision["new_path"], topology)
    generation = int(decision["generation"])
    reference = build_reference_plan(topology, branch)
    service = tuple(rule for rule in reference.rules if rule.cookie_category == "service")
    prepare: list[GenerationOperation] = []
    activate: list[GenerationOperation] = []
    for rule in service:
        operation = GenerationOperation(
            switch=rule.switch,
            rule=_generation_rule(rule, generation),
            command="modify_strict" if _is_service_entry(rule) else "add",
        )
        (activate if _is_service_entry(rule) else prepare).append(operation)
    if not prepare or not activate:
        raise FlowPlanError("A service generation needs preparation and both service entries.")
    return GenerationPlan(dict(decision), branch, tuple(prepare), tuple(activate))


def unavailable_result(decision: Mapping[str, object], start_time: float, end_time: float) -> dict[str, object]:
    """Acknowledge NO_PATH without modifying a switch."""

    _validate_decision(decision)
    if decision["reason"] != "NO_PATH":
        raise FlowPlanError("UNAVAILABLE is only valid for a NO_PATH decision.")
    return _result(
        decision,
        status="UNAVAILABLE",
        start_time=start_time,
        end_time=end_time,
        active_generation=None,
        active_paths=None,
        installed_switches=(),
        verification_status="PASSED",
    )


def rolled_back_result(
    decision: Mapping[str, object],
    start_time: float,
    end_time: float,
    *,
    active_generation: int,
    active_paths: Mapping[str, object],
    error_code: str,
    error_message: str,
) -> dict[str, object]:
    """Report a failed generation only after its previous entries were restored.

    ``installed_switches`` is empty because the requested generation never
    became active.  The explicitly reported active path is the generation
    that rollback preserved for the routing engine to reconcile.
    """

    _validate_decision(decision)
    if not error_code or not error_message:
        raise FlowPlanError("A rollback result needs an error code and message.")
    return {
        **_result(
            decision,
            status="ROLLED_BACK",
            start_time=start_time,
            end_time=end_time,
            active_generation=active_generation,
            active_paths=active_paths,
            installed_switches=(),
            verification_status="FAILED",
        ),
        "error_code": error_code,
        "error_message": error_message,
        "rollback_performed": True,
    }


def generation_cookie(category_cookie: int, generation: int) -> int:
    """Use 48 high bits for a generation and keep the category in 16 low bits."""

    if not isinstance(generation, int) or not 1 <= generation <= _MAX_GENERATION:
        raise FlowPlanError("Generation must fit in the 48 bits reserved by the cookie format.")
    if not isinstance(category_cookie, int) or not 0 <= category_cookie <= 0xFFFF:
        raise FlowPlanError("The category cookie must fit in 16 bits.")
    return (generation << 16) | category_cookie


def _generation_rule(rule: RuleSpec, generation: int) -> OpenFlowRule:
    encoded = encode_rule(rule)
    return OpenFlowRule(
        cookie=generation_cookie(encoded.cookie, generation),
        priority=encoded.priority,
        match=encoded.match,
        out_port=encoded.out_port,
    )


def _is_service_entry(rule: RuleSpec) -> bool:
    return (
        rule.switch == "s1" and rule.in_port == 1 and rule.match.get("ipv4_src") == "10.11.0.11"
    ) or (
        rule.switch == "s4" and rule.in_port == 3 and rule.match.get("ipv4_src") == "10.11.0.12"
    )


def _branch_for_paths(paths: object, topology: Mapping[str, object]) -> str:
    if not isinstance(paths, Mapping):
        raise FlowPlanError("RouteDecision new_path must be an object.")
    forward, reverse = paths.get("aller"), paths.get("retour")
    if not isinstance(forward, list) or not isinstance(reverse, list):
        raise FlowPlanError("RouteDecision paths must contain aller and retour lists.")
    catalogue_paths = topology.get("paths")
    if not isinstance(catalogue_paths, Mapping):
        raise FlowPlanError("Topology has no valid paths catalogue.")
    for branch in ("A", "B"):
        expected = catalogue_paths.get(branch)
        if isinstance(expected, list) and forward == expected and reverse == list(reversed(expected)):
            return branch
    raise FlowPlanError("RouteDecision paths do not describe catalogue branch A or B.")


def _validate_decision(decision: Mapping[str, object]) -> None:
    required = {"schema_version", "run_id", "config_hash", "flow_id", "generation", "reason", "new_path"}
    missing = sorted(required - set(decision))
    if missing:
        raise FlowPlanError(f"RouteDecision is missing {', '.join(missing)}.")
    if decision["schema_version"] != SCHEMA_VERSION:
        raise FlowPlanError("RouteDecision has an unsupported schema version.")
    if decision["flow_id"] != FLOW_ID:
        raise FlowPlanError("Flow Manager only installs the h1-h2 service.")
    if not isinstance(decision["run_id"], str) or not decision["run_id"]:
        raise FlowPlanError("RouteDecision run_id must be non-empty.")
    if not isinstance(decision["config_hash"], str) or not decision["config_hash"]:
        raise FlowPlanError("RouteDecision config_hash must be non-empty.")
    if not isinstance(decision["generation"], int):
        raise FlowPlanError("RouteDecision generation must be an integer.")
    generation_cookie(0x1101, decision["generation"])


def _result(
    decision: Mapping[str, object],
    *,
    status: str,
    start_time: float,
    end_time: float,
    active_generation: int | None,
    active_paths: Mapping[str, object] | None,
    installed_switches: tuple[str, ...],
    verification_status: str,
) -> dict[str, object]:
    if end_time < start_time:
        raise FlowPlanError("Installation end time cannot precede start time.")
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": decision["run_id"],
        "config_hash": decision["config_hash"],
        "flow_id": FLOW_ID,
        "generation": decision["generation"],
        "status": status,
        "start_time": float(start_time),
        "end_time": float(end_time),
        "active_generation": active_generation,
        "active_paths": active_paths,
        "installed_switches": list(installed_switches),
        "verification_status": verification_status,
        "error_code": None,
        "error_message": None,
        "rollback_performed": False,
    }
