"""Transit arcs of ``config/topology.json`` as the QoS and risk modules see them.

Kept separate from ``controller.collector.catalog`` on purpose: the cost and the
risk memory are pure computations and must import without OS-Ken.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Mapping

DEFAULT_TOPOLOGY = Path(__file__).resolve().parents[2] / "config" / "topology.json"


@dataclass(frozen=True)
class TransitArc:
    entity_id: str  # contract convention: "s2->s4"
    arc_id: str  # catalogue id: "L24:s2>s4"
    link_id: str
    src: str
    dst: str
    capacity_bps: float


def transit_arcs(topology: Mapping[str, object]) -> dict[str, TransitArc]:
    """The monitored inter-switch arcs, keyed by ``entity_id``, in catalogue order."""

    by_arc_id: dict[str, TransitArc] = {}
    for link in topology["links"]:  # type: ignore[index]
        if link.get("kind") != "transit":
            continue
        for direction in link["directions"]:
            src, dst = direction["source"], direction["destination"]
            by_arc_id[direction["arc_id"]] = TransitArc(
                entity_id=f"{src}->{dst}",
                arc_id=direction["arc_id"],
                link_id=link["link_id"],
                src=src,
                dst=dst,
                capacity_bps=float(direction["capacity_bps"]),
            )
    arcs: dict[str, TransitArc] = {}
    for arc_id in topology["monitored_arcs"]:  # type: ignore[index]
        if arc_id not in by_arc_id:
            raise ValueError(f"monitored arc {arc_id} is not a transit direction")
        arc = by_arc_id[arc_id]
        arcs[arc.entity_id] = arc
    return arcs


def catalogue_hash(raw: bytes) -> str:
    """``config_hash`` of the catalogue, independent of the checkout's line endings.

    Same form as the collector (``sha256:`` + 16 hex digits) computed on LF
    bytes, i.e. the bytes stored in Git.  Without this, a Windows checkout
    (``core.autocrlf``) hashes CRLF bytes and the same configuration gets
    another identity than in the Linux lab (``sha256:cd731d891fcf6c09``).
    """

    return "sha256:" + hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()[:16]


def load_topology(path: str | Path = DEFAULT_TOPOLOGY) -> tuple[dict, str]:
    raw = Path(path).read_bytes()
    return json.loads(raw), catalogue_hash(raw)


def load_transit_arcs(path: str | Path = DEFAULT_TOPOLOGY) -> dict[str, TransitArc]:
    return transit_arcs(load_topology(path)[0])
