"""OS-Ken application of the collector (CTL-01 to CTL-04).

* CTL-01 — accepts OpenFlow 1.3 connections, reads the port descriptions of
  the four switches and compares them with ``config/topology.json``.
* CTL-02 — polls port and flow counters every window.
* CTL-03 — installs one probe rule per arc on the destination switch, sends
  probes on every arc and measures echo round trips.
* CTL-04 — publishes one ``MetricSnapshot`` per arc every window (JSONL file
  and ``EventMetricSnapshots`` for the other OS-Ken apps).

Launch: ``python -m controller.collector.run`` (see the module README).
Settings come from environment variables so the runner (EVA-02) can set them
per run without touching the code.
"""

from __future__ import annotations

import itertools
import json
import logging
import os
import random
import time
from pathlib import Path

from os_ken.base import app_manager
from os_ken.controller import event, ofp_event
from os_ken.controller.handler import CONFIG_DISPATCHER, DEAD_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from os_ken.lib import hub
from os_ken.ofproto import ofproto_v1_3

from .catalog import load_catalog
from .clock import ENV_T0, resolve_t0
from .counters import FlowSample, PortSample, arc_flow_baseline, entries_for_arc, is_service_flow
from .inventory import SwitchSeen, compare_inventory
from .probes import (
    PROBE_DST_MAC,
    PROBE_ETH_TYPE,
    PROBE_PRIORITY,
    PROBE_SRC_MAC,
    EchoTracker,
    ProbeFormatError,
    ProbeTracker,
    decode_payload,
)
from .snapshot import WINDOW_S, JsonlSink, SnapshotBuilder

LOG = logging.getLogger("p11.collector")
REPO_ROOT = Path(__file__).resolve().parents[2]

# Cookie of the probe rules.  Category 0x3 = probes; to align with the cookie
# layout chosen by FM-02/FM-03 so that FM-04 never removes them.
PROBE_COOKIE = 0x5031_0000_0000_0003
PROBE_COOKIE_MASK = 0xFFFF_0000_0000_00FF


class EventMetricSnapshots(event.EventBase):
    """One window of MetricSnapshot records (list of dicts, one per arc)."""

    def __init__(self, records: list[dict]):
        super().__init__()
        self.records = records


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


def _load_offsets(value: str | None) -> dict[str, float]:
    """``P11_PROBE_OFFSETS_MS``: a JSON object, or the path of a calibration
    file (CTL-03) whose ``offsets_ms`` key holds the per-arc residuals."""

    if not value:
        return {}
    path = Path(value)
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else json.loads(value)
    return {str(k): float(v) for k, v in data.get("offsets_ms", data).items()}


def _mac(text: str) -> bytes:
    return bytes(int(x, 16) for x in text.split(":"))


class CollectorApp(app_manager.OSKenApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]
    _EVENTS = [EventMetricSnapshots]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        topology = os.environ.get("P11_TOPOLOGY", str(REPO_ROOT / "config" / "topology.json"))
        self.catalog = load_catalog(topology)
        self.run_id = os.environ.get("P11_RUN_ID", time.strftime("dev-%Y%m%dT%H%M%S"))
        self.window_s = float(os.environ.get("P11_WINDOW_S", WINDOW_S))
        self.probes_per_window = int(os.environ.get("P11_PROBES_PER_WINDOW", "4"))
        self.probes_enabled = _env_bool("P11_PROBES", True)
        self.collect_enabled = _env_bool("P11_COLLECT", True)
        self.inventory_out = os.environ.get("P11_INVENTORY_OUT")
        offsets = os.environ.get("P11_PROBE_OFFSETS_MS")  # JSON {"L12:s1>s2": 0.3, ...}

        # Shared origin with the EVA-02 runner (see clock.py); own start otherwise.
        self.t0, self.t0_origin = resolve_t0(os.environ.get(ENV_T0), time.monotonic())
        self.datapaths: dict[int, object] = {}
        self.seen: dict[int, SwitchSeen] = {}
        self.echo = EchoTracker()
        self._echo_token = itertools.count(1)
        self.probes = ProbeTracker(
            arc_ids=tuple(a.arc_id for a in self.catalog.arcs),
            nonce=random.getrandbits(32),
            offsets_ms=_load_offsets(offsets),
        )
        self.builder = SnapshotBuilder(self.catalog, self.probes, self.run_id, self.t0, window_s=self.window_s)
        self.is_service = is_service_flow(self.catalog.service_ips)
        self._flow_parts: dict[int, list] = {}
        self._flow_switch_prev: dict[int, dict] = {}  # dpid -> service entries of the last reply
        self._arc_flow_keys: dict[str, set] = {}
        self._inventory_logged = False

        self.publishers = []
        out = os.environ.get("P11_METRICS_OUT")
        if out:
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            self.publishers.append(JsonlSink(out))

        self.events_out = None
        events = os.environ.get("P11_EVENTS_OUT")
        if events:
            Path(events).parent.mkdir(parents=True, exist_ok=True)
            self.events_out = open(events, "a", encoding="utf-8")

        LOG.info(
            "collector run_id=%s config_hash=%s arcs=%d window=%.1fs probes=%s t0=%.6f (%s)",
            self.run_id, self.catalog.config_hash, len(self.catalog.arcs), self.window_s, self.probes_enabled,
            self.t0, self.t0_origin,
        )
        if self.collect_enabled:
            self._thread = hub.spawn(self._loop)

    # ------------------------------------------------------------------ CTL-01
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
        if dp.id is None:
            return
        if ev.state == MAIN_DISPATCHER:
            self.datapaths[dp.id] = dp
            self.builder.switch_connected(dp.id, True)
            if self.probes_enabled:
                self._install_probe_rules(dp)
        elif ev.state == DEAD_DISPATCHER:
            LOG.warning("switch disconnected dpid=%016x", dp.id)
            self.datapaths.pop(dp.id, None)
            self.seen.pop(dp.id, None)
            self.builder.switch_connected(dp.id, False)
            self._inventory_logged = False

    @set_ev_cls(ofp_event.EventOFPPortDescStatsReply, [CONFIG_DISPATCHER, MAIN_DISPATCHER])
    def _port_desc(self, ev):
        dp = ev.msg.datapath
        ofp = dp.ofproto
        sw = self.seen.setdefault(dp.id, SwitchSeen(dpid=dp.id, ofp_version=ofp.OFP_VERSION))
        for p in ev.msg.body:
            link_down = bool(p.state & ofp.OFPPS_LINK_DOWN)
            admin_down = bool(p.config & ofp.OFPPC_PORT_DOWN)
            name = p.name.decode() if isinstance(p.name, bytes) else p.name
            sw.ports[p.port_no] = {"name": name, "hw_addr": p.hw_addr, "link_down": link_down, "admin_down": admin_down}
            if p.port_no < ofp.OFPP_MAX:
                self.builder.port_status(dp.id, p.port_no, link_down or admin_down)
        if not ev.msg.flags & ofp.OFPMPF_REPLY_MORE:
            sw.port_desc_received = True
            LOG.info("port description dpid=%016x ports=%s", dp.id,
                     {n: v["name"] for n, v in sorted(sw.ports.items()) if n < ofp.OFPP_MAX})
            self._report_inventory()

    def _report_inventory(self):
        report = compare_inventory(self.catalog, self.seen)
        complete = not report.missing_switches and not report.awaiting_port_desc
        if not complete or self._inventory_logged:
            return
        self._inventory_logged = True
        record = {"run_id": self.run_id, "config_hash": self.catalog.config_hash,
                  "t_monotonic_s": round(time.monotonic() - self.t0, 3), **report.as_dict()}
        (LOG.info if report.ok else LOG.error)("inventory %s", json.dumps(record))
        if self.inventory_out:
            Path(self.inventory_out).parent.mkdir(parents=True, exist_ok=True)
            Path(self.inventory_out).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    @set_ev_cls(ofp_event.EventOFPPortStatus, MAIN_DISPATCHER)
    def _port_status(self, ev):
        msg = ev.msg
        dp, ofp, desc = msg.datapath, msg.datapath.ofproto, msg.desc
        down = msg.reason == ofp.OFPPR_DELETE or bool(desc.state & ofp.OFPPS_LINK_DOWN) or bool(desc.config & ofp.OFPPC_PORT_DOWN)
        LOG.info("port status dpid=%016x port=%d reason=%d down=%s", dp.id, desc.port_no, msg.reason, down)
        self.builder.port_status(dp.id, desc.port_no, down)
        self._record_event({
            "event": "port_status",
            "switch": self.catalog.switch_name(dp.id),
            "dpid": f"{dp.id:016x}",
            "port_no": desc.port_no,
            "down": down,
            "reason": msg.reason,
            "arcs": [arc.arc_id for arc in self.catalog.arcs_on_port(dp.id, desc.port_no)],
        })
        sw = self.seen.get(dp.id)
        if sw is not None and desc.port_no in sw.ports:
            sw.ports[desc.port_no]["link_down"] = down

    def _record_event(self, fields: dict) -> None:
        """Append one event to ``P11_EVENTS_OUT`` with the snapshots' time base."""

        if self.events_out is None:
            return
        record = {
            "run_id": self.run_id,
            "config_hash": self.catalog.config_hash,
            "t_monotonic_s": round(max(time.monotonic() - self.t0, 0.0), 6),
            **fields,
        }
        self.events_out.write(json.dumps(record, separators=(",", ":")) + "\n")
        self.events_out.flush()

    # ------------------------------------------------------------------ CTL-03
    def _install_probe_rules(self, dp):
        parser, ofp = dp.ofproto_parser, dp.ofproto
        for arc in self.catalog.arcs:
            if arc.dst_dpid != dp.id:
                continue
            match = parser.OFPMatch(in_port=arc.dst_port, eth_type=PROBE_ETH_TYPE)
            actions = [parser.OFPActionOutput(ofp.OFPP_CONTROLLER, ofp.OFPCML_NO_BUFFER)]
            inst = [parser.OFPInstructionActions(ofp.OFPIT_APPLY_ACTIONS, actions)]
            dp.send_msg(parser.OFPFlowMod(dp, cookie=PROBE_COOKIE, priority=PROBE_PRIORITY, match=match, instructions=inst))
            LOG.info("probe rule installed on %s in_port=%d for %s", arc.dst, arc.dst_port, arc.arc_id)

    def _send_probes(self):
        for arc in self.catalog.arcs:
            dp = self.datapaths.get(arc.src_dpid)
            if dp is None:
                continue
            parser, ofp = dp.ofproto_parser, dp.ofproto
            now = time.monotonic()
            _, payload = self.probes.next_probe(arc.arc_id, now)
            frame = _mac(PROBE_DST_MAC) + _mac(PROBE_SRC_MAC) + PROBE_ETH_TYPE.to_bytes(2, "big") + payload
            out = parser.OFPPacketOut(dp, buffer_id=ofp.OFP_NO_BUFFER, in_port=ofp.OFPP_CONTROLLER,
                                      actions=[parser.OFPActionOutput(arc.src_port)], data=frame)
            dp.send_msg(out)
            self.builder.ledger.record(arc.src_dpid, arc.src_port, now, len(frame))

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def _packet_in(self, ev):
        t_recv = time.monotonic()
        data = ev.msg.data
        if len(data) < 14 or int.from_bytes(data[12:14], "big") != PROBE_ETH_TYPE:
            return
        # Find the arc first to pick the right echo RTTs, then record.
        try:
            index, _, _ = decode_payload(data[14:])
            arc = self.catalog.arcs[index]
        except (ProbeFormatError, IndexError):
            self.probes.ignored += 1
            return
        arc_id = self.probes.on_packet_in(
            data[14:], t_recv, self.echo.rtt(arc.src_dpid, t_recv), self.echo.rtt(arc.dst_dpid, t_recv)
        )
        if arc_id is not None and ev.msg.datapath.id != arc.dst_dpid:
            LOG.warning("probe for %s received on unexpected switch %016x", arc_id, ev.msg.datapath.id)

    @set_ev_cls(ofp_event.EventOFPEchoReply, [CONFIG_DISPATCHER, MAIN_DISPATCHER])
    def _echo_reply(self, ev):
        try:
            token = int.from_bytes(ev.msg.data, "big")
        except (TypeError, ValueError):
            return
        self.echo.received(ev.msg.datapath.id, token, time.monotonic())

    # ------------------------------------------------------------------ CTL-02
    @set_ev_cls(ofp_event.EventOFPPortStatsReply, MAIN_DISPATCHER)
    def _port_stats(self, ev):
        t_rx = time.monotonic()
        dpid = ev.msg.datapath.id
        for stat in ev.msg.body:
            for arc in self.catalog.arcs:
                if arc.src_dpid == dpid and arc.src_port == stat.port_no:
                    self.builder.port_sample(arc.arc_id, PortSample(
                        t_rx=t_rx, tx_bytes=stat.tx_bytes, tx_packets=stat.tx_packets,
                        duration_s=stat.duration_sec + stat.duration_nsec * 1e-9))

    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def _flow_stats(self, ev):
        msg = ev.msg
        dp = msg.datapath
        parts = self._flow_parts.setdefault(dp.id, [])
        for stat in msg.body:
            match = dict(stat.match.items())
            out_port = None
            for inst in stat.instructions:
                for action in getattr(inst, "actions", []):
                    if getattr(action, "port", None) is not None:
                        out_port = action.port
            # No cookie in the identity: the Flow Manager re-adds the same rule with
            # a new generation cookie, and OVS keeps its byte counter (OF1.3 ADD
            # without RESET_COUNTS).  Table + priority + match is unique in OVS.
            key = (stat.table_id, stat.priority, tuple(sorted((k, str(v)) for k, v in match.items())))
            parts.append((match, out_port, FlowSample(key, stat.byte_count, stat.packet_count,
                                                      stat.duration_sec + stat.duration_nsec * 1e-9)))
        if msg.flags & dp.ofproto.OFPMPF_REPLY_MORE:
            return
        flows = self._flow_parts.pop(dp.id, [])
        switch_service = {sample.key: sample for match, _, sample in flows if self.is_service(match)}
        switch_prev = self._flow_switch_prev.get(dp.id)
        for arc in self.catalog.arcs:
            if arc.src_dpid == dp.id:
                current = entries_for_arc(flows, arc.src_port, self.is_service)
                previous = arc_flow_baseline(switch_prev, self._arc_flow_keys.get(arc.arc_id, set()), current)
                self.builder.flow_samples(arc.arc_id, current, previous=previous)
                self._arc_flow_keys[arc.arc_id] = set(current)
        self._flow_switch_prev[dp.id] = switch_service

    # ------------------------------------------------------------------ loop / CTL-04
    def _send_echoes(self):
        """Echo requests sent with the probes, away from the stats requests,
        so the measured controller legs are not inflated by stats replies."""

        for dp in list(self.datapaths.values()):
            token = next(self._echo_token)
            self.echo.sent(dp.id, token, time.monotonic())
            dp.send_msg(dp.ofproto_parser.OFPEchoRequest(dp, data=token.to_bytes(8, "big")))

    def _request_stats(self):
        for dp in list(self.datapaths.values()):
            parser, ofp = dp.ofproto_parser, dp.ofproto
            dp.send_msg(parser.OFPPortStatsRequest(dp, 0, ofp.OFPP_ANY))
            dp.send_msg(parser.OFPFlowStatsRequest(dp, 0, ofp.OFPTT_ALL, ofp.OFPP_ANY, ofp.OFPG_ANY))

    def _loop(self):
        """Every window: probes spread over the window, then counters, then publish.

        Sleeps target absolute times so the 2 s period does not drift.
        """
        n = max(self.probes_per_window, 1)
        step = self.window_s / n
        settle = min(0.25, step / 2)  # time left for the stats replies
        window_start = time.monotonic()
        while True:
            for i in range(n):
                if self.probes_enabled:
                    self._send_echoes()
                    self._send_probes()
                hub.sleep(max(window_start + step * (i + 1) - time.monotonic(), 0))
            self._request_stats()
            hub.sleep(settle)
            now = time.monotonic()
            records = self.builder.build(now)
            for publish in self.publishers:
                publish(records)
            self.send_event_to_observers(EventMetricSnapshots(records))
            self.builder.forget_before(now - 10 * self.window_s)
            window_start += self.window_s
