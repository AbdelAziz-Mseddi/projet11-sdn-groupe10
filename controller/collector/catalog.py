"""Read the shared topology catalogue into the objects the collector needs.

The collector only measures the eight inter-switch arcs listed in
``monitored_arcs``.  Access links are excluded, as in the contracts README.
Nothing here talks to a switch: the catalogue is the *expected* state that the
OpenFlow inventory (CTL-01) is compared with.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Mapping


class CatalogError(ValueError):
    """Raised when the topology catalogue cannot describe the monitored arcs."""


@dataclass(frozen=True)
class Arc:
    """One measured direction of a transit link, e.g. ``L24:s2>s4``."""

    arc_id: str
    link_id: str
    src: str
    dst: str
    src_dpid: int
    dst_dpid: int
    src_port: int  # egress port on ``src`` (where tc applies the profile)
    dst_port: int  # ingress port on ``dst`` (where probes arrive)
    capacity_bps: float
    profile_delay_ms: float

    @property
    def entity_id(self) -> str:
        """Contract convention: ``s2->s4``."""

        return f"{self.src}->{self.dst}"

    @property
    def direction(self) -> str:
        """Short direction label, the suffix of ``arc_id`` (``s2>s4``)."""

        return f"{self.src}>{self.dst}"


@dataclass(frozen=True)
class Catalog:
    arcs: tuple[Arc, ...]
    switch_dpids: Mapping[str, int]
    expected_ports: Mapping[int, frozenset[int]]  # dpid -> port numbers
    service_ips: tuple[str, str]
    config_hash: str

    def arc(self, arc_id: str) -> Arc:
        for arc in self.arcs:
            if arc.arc_id == arc_id:
                return arc
        raise KeyError(arc_id)

    def arcs_on_port(self, dpid: int, port_no: int) -> tuple[Arc, ...]:
        """Arcs that leave or enter ``dpid`` through ``port_no``."""

        return tuple(
            arc
            for arc in self.arcs
            if (arc.src_dpid == dpid and arc.src_port == port_no)
            or (arc.dst_dpid == dpid and arc.dst_port == port_no)
        )

    def switch_name(self, dpid: int) -> str | None:
        for name, value in self.switch_dpids.items():
            if value == dpid:
                return name
        return None


def config_hash(raw: bytes) -> str:
    """Stable short hash of the catalogue bytes, carried in every snapshot.

    Computed on LF line endings (the bytes stored in Git), like
    ``controller.qos.catalog.catalogue_hash``: a Windows checkout with CRLF
    keeps the same identity as the Linux lab.
    """

    return "sha256:" + hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()[:16]


def load_catalog(path: str | Path) -> Catalog:
    try:
        raw = Path(path).read_bytes()
        topology = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        raise CatalogError(f"Cannot load topology catalogue: {exc}") from exc
    return build_catalog(topology, config_hash(raw))


def build_catalog(topology: Mapping[str, object], hash_value: str = "unhashed") -> Catalog:
    switches = topology.get("switches")
    links = topology.get("links")
    hosts = topology.get("hosts")
    monitored = topology.get("monitored_arcs")
    if not all(isinstance(x, list) for x in (switches, links, hosts, monitored)):
        raise CatalogError("switches, links, hosts and monitored_arcs must be lists.")

    dpids = {s["id"]: int(s["dpid"], 16) for s in switches}
    expected_ports: dict[int, set[int]] = {dpid: set() for dpid in dpids.values()}
    for host in hosts:
        expected_ports[dpids[host["switch"]]].add(int(host["switch_port"]))

    by_arc_id: dict[str, Arc] = {}
    for link in links:
        endpoints = {ep["node"]: ep for ep in link["endpoints"]}
        for ep in link["endpoints"]:
            if ep["node"] in dpids:
                expected_ports[dpids[ep["node"]]].add(int(ep["port"]))
        if link.get("kind") != "transit":
            continue
        for direction in link["directions"]:
            src, dst = direction["source"], direction["destination"]
            if src not in dpids or dst not in dpids:
                raise CatalogError(f"Transit arc {direction['arc_id']} must join two switches.")
            by_arc_id[direction["arc_id"]] = Arc(
                arc_id=direction["arc_id"],
                link_id=link["link_id"],
                src=src,
                dst=dst,
                src_dpid=dpids[src],
                dst_dpid=dpids[dst],
                src_port=int(endpoints[src]["port"]),
                dst_port=int(endpoints[dst]["port"]),
                capacity_bps=float(direction["capacity_bps"]),
                profile_delay_ms=float(direction["delay_ms"]),
            )

    arcs = []
    for arc_id in monitored:
        if arc_id not in by_arc_id:
            raise CatalogError(f"Monitored arc {arc_id} is not a transit direction of the catalogue.")
        arcs.append(by_arc_id[arc_id])

    pair = _service_pair(topology)
    return Catalog(
        arcs=tuple(arcs),
        switch_dpids=dpids,
        expected_ports={k: frozenset(v) for k, v in expected_ports.items()},
        service_ips=pair,
        config_hash=hash_value,
    )


def _service_pair(topology: Mapping[str, object]) -> tuple[str, str]:
    path = topology.get("paths", {}).get("A")  # type: ignore[union-attr]
    if not isinstance(path, list) or len(path) < 2:
        raise CatalogError("paths.A must give the service endpoints.")
    ips = {h["id"]: h["ipv4_cidr"].split("/", 1)[0] for h in topology["hosts"]}  # type: ignore[index]
    return ips[path[0]], ips[path[-1]]
