"""Install the reference plan and coordinate service generations in OS-Ken."""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Mapping

from os_ken.base import app_manager
from os_ken.controller import ofp_event
from os_ken.controller.handler import DEAD_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from os_ken.lib import hub
from os_ken.ofproto import ofproto_v1_3

from .openflow import encode_rule
from .events import EventInstallResult
from .rules import FlowPlanError, RuleSpec, build_reference_plan, load_topology, reference_cookie
from .transaction import (
    GenerationTransaction,
    TransactionPhase,
    generation_cookie,
    rolled_back_result,
    unavailable_result,
)


LOG = logging.getLogger("p11.flow_manager")
REPO_ROOT = Path(__file__).resolve().parents[2]


class FlowManagerApp(app_manager.OSKenApp):
    """Install the requested baseline plan and wait for its barriers.

    Start it alongside the collector with ``--extra-app
    controller.flow_manager.app``.  The collector remains responsible for
    observing and validating the switch inventory.
    """

    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]
    _EVENTS = [EventInstallResult]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        topology_path = os.environ.get("P11_TOPOLOGY", str(REPO_ROOT / "config" / "topology.json"))
        self.topology = load_topology(topology_path)
        branch = os.environ.get("P11_REFERENCE_BRANCH", "A")
        self.plan = build_reference_plan(self.topology, branch)
        self.dpids = {item["id"]: int(item["dpid"], 16) for item in self.topology["switches"]}
        self.datapaths = {}
        self.pending_barriers: set[tuple[int, int]] = set()
        self.reference_ready = False
        self.generation_transaction: GenerationTransaction | None = None
        self.generation_barriers: set[tuple[int, int]] = set()
        self.rollback_barriers: set[tuple[int, int]] = set()
        self.cleanup_barriers: set[tuple[int, int]] = set()
        self.rollback_context: dict[str, object] | None = None
        self.install_results: list[dict[str, object]] = []
        self.active_branch = branch
        self.active_generation = 0
        self.active_service_cookie = reference_cookie("service")
        self.generation_previous: tuple[str, int, int] | None = None
        self.started = False
        self.start_time = time.monotonic()
        LOG.info("reference branch=%s awaiting switches=%s", branch, sorted(self.dpids))

    @set_ev_cls(ofp_event.EventOFPStateChange, [MAIN_DISPATCHER, DEAD_DISPATCHER])
    def datapath_state(self, event):
        """Collect the expected datapaths without acting on unknown switches."""

        datapath = event.datapath
        if event.state == MAIN_DISPATCHER and datapath.id in self.dpids.values():
            self.datapaths[datapath.id] = datapath
            self._start_when_ready()
        elif self.datapaths.get(datapath.id) is datapath:
            self.datapaths.pop(datapath.id, None)
            self.reference_ready = False
            LOG.warning("switch disconnected dpid=%016x", datapath.id)

    @set_ev_cls(ofp_event.EventOFPBarrierReply, MAIN_DISPATCHER)
    def barrier_reply(self, event):
        """Advance either the baseline or the current FM-03 transaction."""

        key = (event.msg.datapath.id, event.msg.xid)
        if key in self.pending_barriers:
            self.pending_barriers.remove(key)
            if not self.pending_barriers:
                self.reference_ready = True
                LOG.info("reference plan branch=%s accepted by all switch barriers", self.plan.branch)
            return
        if key in self.generation_barriers:
            self.generation_barriers.remove(key)
            if not self.generation_barriers:
                self._advance_generation_transaction()
            return
        if key in self.rollback_barriers:
            self.rollback_barriers.remove(key)
            if not self.rollback_barriers:
                self._advance_rollback()
            return
        if key in self.cleanup_barriers:
            self.cleanup_barriers.remove(key)
            if not self.cleanup_barriers:
                LOG.info("obsolete service generation cleanup accepted by all barriers")

    @set_ev_cls(ofp_event.EventOFPErrorMsg, MAIN_DISPATCHER)
    def flow_error(self, event):
        """Report an explicit OpenFlow error; never present it as success."""

        message = event.msg
        LOG.error(
            "reference plan error dpid=%016x xid=%d type=%d code=%d",
            message.datapath.id,
            message.xid,
            message.type,
            message.code,
        )
        if self.generation_transaction is not None:
            self._begin_rollback(
                "OPENFLOW_ERROR",
                f"OpenFlow error type={message.type} code={message.code}",
            )

    def _start_when_ready(self) -> None:
        expected = set(self.dpids.values())
        if self.started or set(self.datapaths) != expected:
            return
        self.started = True
        hub.spawn(self._install_reference_plan)

    def _install_reference_plan(self) -> None:
        """Send FlowMods, then one barrier per switch, without a route change."""

        for switch, dpid in self.dpids.items():
            datapath = self.datapaths[dpid]
            ofproto, parser = datapath.ofproto, datapath.ofproto_parser
            for rule in self.plan.rules:
                if rule.switch != switch:
                    continue
                encoded = encode_rule(rule)
                instructions = []
                if encoded.out_port is not None:
                    instructions = [
                        parser.OFPInstructionActions(
                            ofproto.OFPIT_APPLY_ACTIONS,
                            [parser.OFPActionOutput(encoded.out_port)],
                        )
                    ]
                datapath.send_msg(
                    parser.OFPFlowMod(
                        datapath,
                        cookie=encoded.cookie,
                        priority=encoded.priority,
                        match=parser.OFPMatch(**encoded.match),
                        instructions=instructions,
                    )
                )
            barrier = parser.OFPBarrierRequest(datapath)
            datapath.set_xid(barrier)
            self.pending_barriers.add((datapath.id, barrier.xid))
            datapath.send_msg(barrier)

        LOG.info(
            "reference plan branch=%s sent; waiting for %d barriers",
            self.plan.branch,
            len(self.pending_barriers),
        )

    def submit_route_decision(self, decision: Mapping[str, object]) -> dict[str, object] | None:
        """Accept one RTE-04 decision once the reference installation is ready.

        FM-05 will supply decisions from the shared controller loop.  Keeping
        this entry point explicit prevents the OS-Ken app from inventing a
        router or claiming that an unobserved decision was installed.
        """

        if self.generation_transaction is not None or self.rollback_context is not None:
            raise FlowPlanError("A generation is already awaiting its barriers.")
        if not self.reference_ready or self.pending_barriers:
            raise FlowPlanError("The reference plan must finish before a new generation.")
        if set(self.datapaths) != set(self.dpids.values()):
            raise FlowPlanError("All expected switches must be connected before installation.")

        started = self._run_time()
        if decision.get("reason") == "NO_PATH":
            return self._record_install_result(unavailable_result(decision, started, self._run_time()))

        self.generation_transaction = GenerationTransaction.from_decision(
            decision, self.topology, started
        )
        self.generation_previous = (
            self.active_branch,
            self.active_generation,
            self.active_service_cookie,
        )
        self._send_generation_phase()
        hub.spawn_after(2.0, self._generation_timeout, int(decision["generation"]))
        return None

    def _send_generation_phase(self) -> None:
        transaction = self.generation_transaction
        if transaction is None:
            raise FlowPlanError("No generation transaction is active.")
        operations = transaction.operations()
        if not operations:
            raise FlowPlanError("The active generation phase has no FlowMods.")

        affected = transaction.affected_switches()
        for switch in affected:
            datapath = self.datapaths[self.dpids[switch]]
            parser = datapath.ofproto_parser
            for operation in (item for item in operations if item.switch == switch):
                self._add_service_rule(datapath, operation.rule)
            barrier = parser.OFPBarrierRequest(datapath)
            datapath.set_xid(barrier)
            self.generation_barriers.add((datapath.id, barrier.xid))
            datapath.send_msg(barrier)
        LOG.info(
            "generation=%d phase=%s sent; waiting for %d barriers",
            transaction.plan.generation,
            transaction.phase.value,
            len(self.generation_barriers),
        )

    def _advance_generation_transaction(self) -> None:
        transaction = self.generation_transaction
        if transaction is None:
            return
        phase = transaction.barriers_confirmed()
        if phase is TransactionPhase.ACTIVATE:
            self._send_generation_phase()
            return
        result = transaction.success_result(self._run_time())
        previous = self.generation_previous
        self.active_branch = transaction.plan.branch
        self.active_generation = transaction.plan.generation
        self.active_service_cookie = generation_cookie(reference_cookie("service"), self.active_generation)
        self.generation_transaction = None
        self.generation_previous = None
        self._record_install_result(result)
        if previous is not None and previous[2] != self.active_service_cookie:
            self._send_targeted_cleanup(previous[2])

    def _generation_timeout(self, generation: int) -> None:
        transaction = self.generation_transaction
        if transaction is not None and transaction.plan.generation == generation:
            self._begin_rollback("BARRIER_TIMEOUT", "Timed out waiting for OpenFlow barriers")

    def _begin_rollback(self, error_code: str, error_message: str) -> None:
        """Restore the old path before removing the failed service cookie."""

        transaction = self.generation_transaction
        previous = self.generation_previous
        if transaction is None or previous is None or self.rollback_context is not None:
            return
        self.generation_transaction = None
        self.generation_previous = None
        self.generation_barriers.clear()
        self.rollback_context = {
            "decision": transaction.plan.decision,
            "start_time": transaction.start_time,
            "previous": previous,
            "error_code": error_code,
            "error_message": error_message,
            "phase": TransactionPhase.PREPARE,
            "failed_cookie": generation_cookie(reference_cookie("service"), transaction.plan.generation),
        }
        # An ADD on the same match and priority may have replaced the old
        # downstream rule even when the new generation never activated.
        self._restore_previous_rules(previous[0], previous[2], entries=False)
        self._send_rollback_barriers()
        LOG.warning("generation=%d rollback started: %s", transaction.plan.generation, error_code)

    def _restore_previous_rules(self, branch: str, cookie: int, *, entries: bool) -> None:
        for spec in build_reference_plan(self.topology, branch).rules_for("service"):
            if self._is_service_entry(spec) != entries:
                continue
            datapath = self.datapaths[self.dpids[spec.switch]]
            encoded = encode_rule(spec)
            restored = encoded.__class__(cookie, encoded.priority, encoded.match, encoded.out_port)
            self._add_service_rule(datapath, restored)

    def _delete_service_cookie(self, cookie: int) -> None:
        for datapath in self.datapaths.values():
            ofproto, parser = datapath.ofproto, datapath.ofproto_parser
            datapath.send_msg(
                parser.OFPFlowMod(
                    datapath,
                    command=ofproto.OFPFC_DELETE,
                    cookie=cookie,
                    cookie_mask=0xFFFFFFFFFFFFFFFF,
                    out_port=ofproto.OFPP_ANY,
                    out_group=ofproto.OFPG_ANY,
                    match=parser.OFPMatch(),
                )
            )

    def _send_rollback_barriers(self) -> None:
        for datapath in self.datapaths.values():
            barrier = datapath.ofproto_parser.OFPBarrierRequest(datapath)
            datapath.set_xid(barrier)
            self.rollback_barriers.add((datapath.id, barrier.xid))
            datapath.send_msg(barrier)

    def _advance_rollback(self) -> None:
        context = self.rollback_context
        if context is None:
            return
        branch, generation, cookie = context["previous"]  # type: ignore[misc]
        if context["phase"] is TransactionPhase.PREPARE:
            context["phase"] = TransactionPhase.ACTIVATE
            self._restore_previous_rules(branch, cookie, entries=True)
            self._delete_service_cookie(int(context["failed_cookie"]))
            self._send_rollback_barriers()
            return
        result = rolled_back_result(
            context["decision"],  # type: ignore[arg-type]
            float(context["start_time"]),
            self._run_time(),
            active_generation=generation,
            active_paths=self._paths_for_branch(branch),
            error_code=str(context["error_code"]),
            error_message=str(context["error_message"]),
        )
        self.rollback_context = None
        self._record_install_result(result)

    def _send_targeted_cleanup(self, obsolete_cookie: int) -> None:
        """Remove only the superseded service generation after success."""

        self._delete_service_cookie(obsolete_cookie)
        for datapath in self.datapaths.values():
            barrier = datapath.ofproto_parser.OFPBarrierRequest(datapath)
            datapath.set_xid(barrier)
            self.cleanup_barriers.add((datapath.id, barrier.xid))
            datapath.send_msg(barrier)

    def _add_service_rule(self, datapath, rule) -> None:
        # Replacing an exact match with ADD also installs the new cookie.
        # MODIFY_STRICT leaves the installed cookie behind for cleanup to delete.
        ofproto, parser = datapath.ofproto, datapath.ofproto_parser
        instructions = [
            parser.OFPInstructionActions(
                ofproto.OFPIT_APPLY_ACTIONS,
                [parser.OFPActionOutput(rule.out_port)],
            )
        ]
        datapath.send_msg(
            parser.OFPFlowMod(
                datapath,
                command=ofproto.OFPFC_ADD,
                cookie=rule.cookie,
                priority=rule.priority,
                match=parser.OFPMatch(**rule.match),
                instructions=instructions,
            )
        )

    def _run_time(self) -> float:
        collector = app_manager.lookup_service_brick("CollectorApp")
        return time.monotonic() - getattr(collector, "t0", self.start_time)

    @staticmethod
    def _is_service_entry(rule: RuleSpec) -> bool:
        return (
            rule.switch == "s1" and rule.in_port == 1 and rule.match.get("ipv4_src") == "10.11.0.11"
        ) or (
            rule.switch == "s4" and rule.in_port == 3 and rule.match.get("ipv4_src") == "10.11.0.12"
        )

    def _paths_for_branch(self, branch: str) -> dict[str, list[str]]:
        forward = self.topology["paths"][branch]
        return {"aller": list(forward), "retour": list(reversed(forward))}

    def _record_install_result(self, result: dict[str, object]) -> dict[str, object]:
        """Keep a contract result for the FM-05 router-to-manager adapter."""

        self.install_results.append(result)
        LOG.info("install result=%s", result)
        self.send_event_to_observers(EventInstallResult(result))
        return result
