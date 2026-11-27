"""Install Nour's reference plan through OS-Ken for the isolated INT-01 test."""

import json
import logging
import os
from pathlib import Path
import time

from os_ken.base import app_manager
from os_ken.controller import ofp_event
from os_ken.controller.handler import DEAD_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from os_ken.lib import hub
from os_ken.ofproto import ofproto_v1_3

from controller.flow_manager.rules import build_reference_plan, load_topology

COOKIES = {"default": 0x1100, "service": 0x1101, "fixed": 0x1102}
PROTOCOLS = {"icmp": 1, "tcp": 6, "udp": 17}
LOG = logging.getLogger(__name__)


class Int01TestAdapter(app_manager.OSKenApp):
    """Use a temporary local file to select a branch during the VM test."""

    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.directory = Path(os.environ["P11_OSKEN_TEST_DIR"])
        self.topology = load_topology(os.environ.get("P11_TOPOLOGY", "config/topology.json"))
        self.by_name = {switch["id"]: int(switch["dpid"], 16) for switch in self.topology["switches"]}
        self.datapaths = {}
        self.errors = {}
        self.replies = set()
        self.inflight = set()

    def start(self):
        super().start()
        self.threads.append(hub.spawn(self.poll_commands))

    @set_ev_cls(ofp_event.EventOFPStateChange, [MAIN_DISPATCHER, DEAD_DISPATCHER])
    def datapath_state(self, event):
        dp = event.datapath
        if event.state == MAIN_DISPATCHER and dp.id in self.by_name.values():
            self.datapaths[dp.id] = dp
        elif self.datapaths.get(dp.id) is dp:
            self.datapaths.pop(dp.id, None)

    @set_ev_cls(ofp_event.EventOFPBarrierReply, MAIN_DISPATCHER)
    def barrier_reply(self, event):
        key = (event.msg.datapath.id, event.msg.xid)
        if key in self.inflight:
            self.replies.add(key)

    @set_ev_cls(ofp_event.EventOFPErrorMsg, MAIN_DISPATCHER)
    def flow_error(self, event):
        msg = event.msg
        key = (msg.datapath.id, msg.xid)
        if key in self.inflight:
            self.errors[key] = (msg.type, msg.code)

    def send(self, dp, message):
        key = (dp.id, dp.set_xid(message))
        self.inflight.add(key)
        if not dp.send_msg(message):
            raise RuntimeError(f"Cannot send OpenFlow message to datapath {dp.id}")
        return key

    def install(self, branch, service_only):
        plan = build_reference_plan(self.topology, branch)
        barriers = set()
        added = 0
        for switch, dpid in self.by_name.items():
            dp = self.datapaths[dpid]
            ofp, parser = dp.ofproto, dp.ofproto_parser
            if service_only:
                self.send(dp, parser.OFPFlowMod(
                    dp, cookie=COOKIES["service"], cookie_mask=0xFFFFFFFFFFFFFFFF,
                    command=ofp.OFPFC_DELETE, out_port=ofp.OFPP_ANY, out_group=ofp.OFPG_ANY,
                ))
            for rule in plan.rules:
                if rule.switch != switch or (service_only and rule.cookie_category != "service"):
                    continue
                match = {}
                instructions = []
                if rule.out_port is not None:
                    match = {
                        "in_port": rule.in_port, "eth_type": 0x0800,
                        "ip_proto": PROTOCOLS[rule.match["ip_proto"]],
                        "ipv4_src": rule.match["ipv4_src"], "ipv4_dst": rule.match["ipv4_dst"],
                    }
                    instructions = [parser.OFPInstructionActions(
                        ofp.OFPIT_APPLY_ACTIONS, [parser.OFPActionOutput(rule.out_port)],
                    )]
                self.send(dp, parser.OFPFlowMod(
                    dp, cookie=COOKIES[rule.cookie_category], priority=rule.priority,
                    match=parser.OFPMatch(**match), instructions=instructions,
                ))
                added += 1
            barriers.add(self.send(dp, parser.OFPBarrierRequest(dp)))

        deadline = time.monotonic() + 4
        while not barriers <= self.replies:
            if self.errors or time.monotonic() >= deadline:
                break
            hub.sleep(0.025)
        if self.errors:
            raise RuntimeError(f"OpenFlow errors: {self.errors}")
        if not barriers <= self.replies:
            raise RuntimeError("Missing barrier reply from one or more switches")
        return {"flow_adds": added, "barrier_replies": len(barriers)}

    def poll_commands(self):
        command = self.directory / "command.json"
        last_id = None
        while self.is_active:
            try:
                request = json.loads(command.read_text())
            except FileNotFoundError:
                hub.sleep(0.05)
                continue
            if request["id"] == last_id or set(self.datapaths) != set(self.by_name.values()):
                hub.sleep(0.05)
                continue
            last_id = request["id"]
            response = {"id": last_id, "branch": request["branch"]}
            try:
                response.update(self.install(request["branch"], request["service_only"]))
                response["ok"] = True
                LOG.info("INT-01 test installed %s", response)
            except (RuntimeError, ValueError, KeyError) as error:
                response.update(ok=False, error=str(error))
            finally:
                self.errors.clear()
                self.replies.clear()
                self.inflight.clear()
            temporary = self.directory / "reply.tmp"
            temporary.write_text(json.dumps(response))
            temporary.replace(self.directory / "reply.json")
