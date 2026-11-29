"""OS-Ken application of the collector — CTL-01 step.

Accepts OpenFlow 1.3 connections, reads the port descriptions of the four
switches and compares them with ``config/topology.json``.  Counters, probes and
MetricSnapshot publication are added by CTL-02 to CTL-04.

Launch: ``python -m controller.collector.run`` (see the module README).
"""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

from os_ken.base import app_manager
from os_ken.controller import ofp_event
from os_ken.controller.handler import CONFIG_DISPATCHER, DEAD_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from os_ken.ofproto import ofproto_v1_3

from .catalog import load_catalog
from .inventory import SwitchSeen, compare_inventory

LOG = logging.getLogger("p11.collector")
REPO_ROOT = Path(__file__).resolve().parents[2]


class CollectorApp(app_manager.OSKenApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        topology = os.environ.get("P11_TOPOLOGY", str(REPO_ROOT / "config" / "topology.json"))
        self.catalog = load_catalog(topology)
        self.run_id = os.environ.get("P11_RUN_ID", time.strftime("dev-%Y%m%dT%H%M%S"))
        self.inventory_out = os.environ.get("P11_INVENTORY_OUT")
        self.t0 = time.monotonic()
        self.seen: dict[int, SwitchSeen] = {}
        self._inventory_logged = False
        LOG.info("collector run_id=%s config_hash=%s", self.run_id, self.catalog.config_hash)

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def _features(self, ev):
        dp = ev.msg.datapath
        name = self.catalog.switch_name(dp.id) or "unknown"
        LOG.info("switch connected dpid=%016x (%s) OpenFlow version=0x%02x", dp.id, name, dp.ofproto.OFP_VERSION)
        self.seen[dp.id] = SwitchSeen(dpid=dp.id, ofp_version=dp.ofproto.OFP_VERSION)
        # No explicit OFPPortDescStatsRequest: os_ken's ofp_handler already sends
        # one for OpenFlow >= 1.3 and its reply reaches _port_desc below.

    @set_ev_cls(ofp_event.EventOFPStateChange, [MAIN_DISPATCHER, DEAD_DISPATCHER])
    def _state_change(self, ev):
        dp = ev.datapath
        if dp.id is not None and ev.state == DEAD_DISPATCHER:
            LOG.warning("switch disconnected dpid=%016x", dp.id)
            self.seen.pop(dp.id, None)
            self._inventory_logged = False

    @set_ev_cls(ofp_event.EventOFPPortDescStatsReply, [CONFIG_DISPATCHER, MAIN_DISPATCHER])
    def _port_desc(self, ev):
        dp = ev.msg.datapath
        ofp = dp.ofproto
        sw = self.seen.setdefault(dp.id, SwitchSeen(dpid=dp.id, ofp_version=ofp.OFP_VERSION))
        for p in ev.msg.body:
            name = p.name.decode() if isinstance(p.name, bytes) else p.name
            sw.ports[p.port_no] = {
                "name": name,
                "hw_addr": p.hw_addr,
                "link_down": bool(p.state & ofp.OFPPS_LINK_DOWN),
                "admin_down": bool(p.config & ofp.OFPPC_PORT_DOWN),
            }
        if not ev.msg.flags & ofp.OFPMPF_REPLY_MORE:
            sw.port_desc_received = True
            LOG.info("port description dpid=%016x ports=%s", dp.id,
                     {n: v["name"] for n, v in sorted(sw.ports.items()) if n < ofp.OFPP_MAX})
            self._report_inventory()

    @set_ev_cls(ofp_event.EventOFPPortStatus, MAIN_DISPATCHER)
    def _port_status(self, ev):
        msg = ev.msg
        ofp, desc = msg.datapath.ofproto, msg.desc
        down = msg.reason == ofp.OFPPR_DELETE or bool(desc.state & ofp.OFPPS_LINK_DOWN) or bool(desc.config & ofp.OFPPC_PORT_DOWN)
        LOG.info("port status dpid=%016x port=%d reason=%d down=%s", msg.datapath.id, desc.port_no, msg.reason, down)

    def _report_inventory(self):
        report = compare_inventory(self.catalog, self.seen)
        if report.missing_switches or report.awaiting_port_desc or self._inventory_logged:
            return
        self._inventory_logged = True
        record = {"run_id": self.run_id, "config_hash": self.catalog.config_hash,
                  "t_monotonic_s": round(time.monotonic() - self.t0, 3), **report.as_dict()}
        (LOG.info if report.ok else LOG.error)("inventory %s", json.dumps(record))
        if self.inventory_out:
            Path(self.inventory_out).parent.mkdir(parents=True, exist_ok=True)
            Path(self.inventory_out).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
