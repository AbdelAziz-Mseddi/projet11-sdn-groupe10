"""CTL-04 · Build one ``MetricSnapshot`` per monitored arc every window (2 s).

The states that must never be confused, and how they appear in a snapshot:

=====================  ============================================  ==========================
Situation              Values                                        Flags / validity
=====================  ============================================  ==========================
empty window           data_bps = 0, data_pps = 0, mean = null       ``empty_window``, data valid
counter replaced       data fields null                              ``counter_replaced``, invalid
silence (no reply)     data fields null                              ``stats_silent``, invalid
stale reply            data fields null                              ``stale``, invalid
expected link failure  data and QoS null                             ``link_down``, invalid
no probe answer        delay null, loss = 1                          ``probes_all_lost``, QoS invalid
=====================  ============================================  ==========================

A zero is only ever a measured zero.  ``valid = data_valid and qos_valid``.
``utilization`` is ``data_bps / capacity_bps`` clipped to [0, 1]; removing the
service's own share (``flow_bps``) is left to the QoS cost (RSK-01), which the
catalogue defines as ``clip((data_bps-flow_bps)/capacity_bps,0,1)``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Callable, Mapping

from .catalog import Arc, Catalog
from .counters import FlowSample, PortSample, ProbeLedger, flow_rate, port_rate
from .probes import ProbeTracker

SCHEMA_VERSION = "collective-1.1"
WINDOW_S = 2.0


@dataclass
class _PortState:
    previous: PortSample | None = None
    current: PortSample | None = None
    flows_previous: dict[tuple, FlowSample] | None = None
    flows_current: dict[tuple, FlowSample] | None = None


@dataclass
class SnapshotBuilder:
    """Holds the latest counters and turns them into contract records.

    Time is injected (controller monotonic seconds, ``t0`` = run start) so the
    same code runs in the OS-Ken app and in synthetic tests.
    """

    catalog: Catalog
    probes: ProbeTracker
    run_id: str
    t0: float
    window_s: float = WINDOW_S
    stale_after_s: float = 1.5 * WINDOW_S
    ledger: ProbeLedger = field(default_factory=ProbeLedger)
    _ports: dict[str, _PortState] = field(default_factory=dict)
    _down: dict[str, set[str]] = field(default_factory=dict)  # arc_id -> reasons
    _connected: set[int] = field(default_factory=set)

    # ---- inputs ---------------------------------------------------------
    def switch_connected(self, dpid: int, up: bool) -> None:
        (self._connected.add if up else self._connected.discard)(dpid)

    def port_status(self, dpid: int, port_no: int, link_down: bool) -> None:
        """Record OFPPortStatus / port description state for both arc directions."""

        for arc in self.catalog.arcs_on_port(dpid, port_no):
            reasons = self._down.setdefault(arc.arc_id, set())
            tag = f"{dpid}:{port_no}"
            if link_down:
                reasons.add(tag)
            else:
                reasons.discard(tag)

    def port_sample(self, arc_id: str, sample: PortSample) -> None:
        state = self._ports.setdefault(arc_id, _PortState())
        state.previous, state.current = state.current, sample

    def flow_samples(
        self,
        arc_id: str,
        entries: Mapping[tuple, FlowSample],
        previous: Mapping[tuple, FlowSample] | None | object = ...,
    ) -> None:
        """Record the arc's service entries.  ``previous`` overrides the arc's
        own last sample (see ``counters.arc_flow_baseline``)."""

        state = self._ports.setdefault(arc_id, _PortState())
        prev = state.flows_current if previous is ... else (None if previous is None else dict(previous))
        state.flows_previous, state.flows_current = prev, dict(entries)

    # ---- output ---------------------------------------------------------
    def build(self, now: float) -> list[dict]:
        t_rel = max(now - self.t0, 0.0)
        return [self._arc_snapshot(arc, now, t_rel) for arc in self.catalog.arcs]

    def _arc_snapshot(self, arc: Arc, now: float, t_rel: float) -> dict:
        flags: list[str] = []
        data_bps = data_pps = mean = flow_bps = utilization = None
        delay_ms = loss_ratio = None
        data_valid = qos_valid = False

        if self._down.get(arc.arc_id):
            flags.append("link_down")
        elif arc.src_dpid not in self._connected:
            flags.append("switch_disconnected")
        else:
            state = self._ports.get(arc.arc_id)
            if state is None or state.current is None:
                flags.append("stats_silent")
            elif now - state.current.t_rx > self.stale_after_s:
                flags.append("stats_silent" if now - state.current.t_rx > 2 * self.window_s else "stale")
            else:
                prev, cur = state.previous, state.current
                probe_b, probe_p = (0, 0)
                if prev is not None:
                    probe_b, probe_p = self.ledger.between(arc.src_dpid, arc.src_port, prev.t_rx, cur.t_rx)
                rate = port_rate(prev, cur, probe_b, probe_p)
                flags.extend(rate.flags)
                if rate.valid:
                    data_bps, data_pps, mean = rate.data_bps, rate.data_pps, rate.mean_packet_bytes
                    utilization = min(max(data_bps / arc.capacity_bps, 0.0), 1.0)
                    data_valid = True
                    if state.flows_current is None:
                        flags.append("flow_stats_silent")
                    else:
                        fr = flow_rate(state.flows_previous, state.flows_current, rate.interval_s)
                        flags.extend(fr.flags)
                        flow_bps = fr.flow_bps
                    if flow_bps is None:
                        data_valid = False

            win = self.probes.window(arc.arc_id, now - self.window_s, now)
            flags.extend(win.flags)
            loss_ratio = win.loss_ratio
            delay_ms = win.delay_ms
            qos_valid = delay_ms is not None and loss_ratio is not None

        return {
            "schema_version": SCHEMA_VERSION,
            "run_id": self.run_id,
            "config_hash": self.catalog.config_hash,
            "entity_id": arc.entity_id,
            "link_id": arc.link_id,
            "direction": arc.direction,
            "t_monotonic_s": round(t_rel, 6),
            "window_s": self.window_s,
            "data_bps": _r(data_bps),
            "data_pps": _r(data_pps),
            "mean_packet_bytes": _r(mean),
            "flow_bps": _r(flow_bps),
            "delay_ms": _r(delay_ms),
            "utilization": _r(utilization),
            "loss_ratio": _r(loss_ratio),
            "data_valid": data_valid,
            "qos_valid": qos_valid,
            "valid": data_valid and qos_valid,
            "quality_flags": sorted(set(flags)),
        }

    def forget_before(self, t: float) -> None:
        self.ledger.forget_before(t)
        self.probes.forget_before(t)


def _r(value: float | None) -> float | None:
    return None if value is None else round(value, 6)


class JsonlSink:
    """Append snapshots to a JSON Lines file, one record per line."""

    def __init__(self, path: str):
        self._fh = open(path, "a", encoding="utf-8")

    def __call__(self, records: list[dict]) -> None:
        for rec in records:
            self._fh.write(json.dumps(rec, separators=(",", ":")) + "\n")
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()


Publisher = Callable[[list[dict]], None]
