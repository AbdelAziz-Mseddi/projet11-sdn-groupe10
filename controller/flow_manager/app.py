"""OS-Ken adapter for the FM-01/FM-02 reference rules.

The application installs one selected A or B baseline only after all four
expected OpenFlow 1.3 switches connect.  It does not make routing decisions,
change generations, or claim a verified installation result; those behaviours
belong to FM-03 and FM-04.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from os_ken.base import app_manager
from os_ken.controller import ofp_event
from os_ken.controller.handler import DEAD_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from os_ken.lib import hub
from os_ken.ofproto import ofproto_v1_3

from .openflow import encode_rule
from .rules import FlowPlanError, build_reference_plan, load_topology


LOG = logging.getLogger("p11.flow_manager")
REPO_ROOT = Path(__file__).resolve().parents[2]


class FlowManagerApp(app_manager.OSKenApp):
    """Install the requested baseline plan and wait for its barriers.

    Start it alongside the collector with ``--extra-app
    controller.flow_manager.app``.  The collector remains responsible for
    observing and validating the switch inventory.
    """

    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        topology_path = os.environ.get("P11_TOPOLOGY", str(REPO_ROOT / "config" / "topology.json"))
        self.topology = load_topology(topology_path)
        branch = os.environ.get("P11_REFERENCE_BRANCH", "A")
        self.plan = build_reference_plan(self.topology, branch)
        self.dpids = {item["id"]: int(item["dpid"], 16) for item in self.topology["switches"]}
        self.datapaths = {}
        self.pending_barriers: set[tuple[int, int]] = set()
        self.started = False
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
            LOG.warning("switch disconnected dpid=%016x", datapath.id)

    @set_ev_cls(ofp_event.EventOFPBarrierReply, MAIN_DISPATCHER)
    def barrier_reply(self, event):
        """Record processing of the baseline FlowMods on one switch."""

        key = (event.msg.datapath.id, event.msg.xid)
        if key not in self.pending_barriers:
            return
        self.pending_barriers.remove(key)
        if not self.pending_barriers:
            LOG.info("reference plan branch=%s accepted by all switch barriers", self.plan.branch)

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
