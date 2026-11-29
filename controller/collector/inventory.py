"""CTL-01 · Compare the switches and ports seen over OpenFlow with the catalogue.

The OS-Ken application feeds ``SwitchSeen`` records built from
``EventOFPSwitchFeatures`` and ``OFPPortDescStatsReply``.  This module decides
whether the observed inventory matches ``config/topology.json``; it never
guesses a port that was not observed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .catalog import Catalog

OFP13_VERSION = 0x04
OFPP_MAX = 0xFFFFFF00  # ports above this value are reserved (LOCAL, CONTROLLER...)


@dataclass
class SwitchSeen:
    dpid: int
    ofp_version: int
    ports: dict[int, dict] = field(default_factory=dict)  # port_no -> {name, hw_addr, link_down, admin_down}
    port_desc_received: bool = False


@dataclass(frozen=True)
class InventoryReport:
    ok: bool
    connected: tuple[str, ...]
    missing_switches: tuple[str, ...]
    unknown_dpids: tuple[int, ...]
    wrong_version: tuple[str, ...]
    awaiting_port_desc: tuple[str, ...]
    missing_ports: dict[str, tuple[int, ...]]
    unexpected_ports: dict[str, tuple[int, ...]]
    ports_down: dict[str, tuple[int, ...]]

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "connected": list(self.connected),
            "missing_switches": list(self.missing_switches),
            "unknown_dpids": [f"{d:016x}" for d in self.unknown_dpids],
            "wrong_version": list(self.wrong_version),
            "awaiting_port_desc": list(self.awaiting_port_desc),
            "missing_ports": {k: list(v) for k, v in self.missing_ports.items()},
            "unexpected_ports": {k: list(v) for k, v in self.unexpected_ports.items()},
            "ports_down": {k: list(v) for k, v in self.ports_down.items()},
        }


def compare_inventory(catalog: Catalog, seen: dict[int, SwitchSeen]) -> InventoryReport:
    names = {dpid: name for name, dpid in catalog.switch_dpids.items()}
    connected, missing, wrong, awaiting = [], [], [], []
    missing_ports: dict[str, tuple[int, ...]] = {}
    unexpected_ports: dict[str, tuple[int, ...]] = {}
    ports_down: dict[str, tuple[int, ...]] = {}

    for name, dpid in sorted(catalog.switch_dpids.items()):
        sw = seen.get(dpid)
        if sw is None:
            missing.append(name)
            continue
        connected.append(name)
        if sw.ofp_version != OFP13_VERSION:
            wrong.append(name)
        if not sw.port_desc_received:
            awaiting.append(name)
            continue
        physical = {p for p in sw.ports if p < OFPP_MAX}
        expected = set(catalog.expected_ports[dpid])
        if expected - physical:
            missing_ports[name] = tuple(sorted(expected - physical))
        if physical - expected:
            unexpected_ports[name] = tuple(sorted(physical - expected))
        down = tuple(sorted(p for p in expected & physical if sw.ports[p].get("link_down") or sw.ports[p].get("admin_down")))
        if down:
            ports_down[name] = down

    unknown = tuple(sorted(d for d in seen if d not in names))
    ok = not (missing or unknown or wrong or awaiting or missing_ports or unexpected_ports or ports_down)
    return InventoryReport(
        ok=ok,
        connected=tuple(connected),
        missing_switches=tuple(missing),
        unknown_dpids=unknown,
        wrong_version=tuple(wrong),
        awaiting_port_desc=tuple(awaiting),
        missing_ports=missing_ports,
        unexpected_ports=unexpected_ports,
        ports_down=ports_down,
    )
