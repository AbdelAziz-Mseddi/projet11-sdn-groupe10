"""RSK-03 · Risk of the transit switches and risk carried by each arc.

From the design report (« Associer liens et nœuds de transit ») :

    R_node(v) = max of the known risks of the inter-switch arcs incident to v
    r(u->v)   = max(R_link(u->v), R_node(v))   if v is a transit switch (s2, s3)
    r(u->v)   = R_link(u->v)                    otherwise

Only the eight monitored inter-switch arcs take part; access links are
excluded.  A missing observation never becomes a zero risk: the aggregate keeps
the known estimates and sets ``stale = true`` when an expected source is not
reliable.  Without any known estimate, ``risk = null`` and ``valid = false``.
An arc declared DOWN is not an expected source while it is cut: its frozen
estimate still counts in the maximum but it does not make the aggregate stale.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from .contracts import SCHEMA_VERSION

TRANSIT_NODES = ("s2", "s3")


def _ends(entity_id: str) -> tuple[str, str]:
    src, sep, dst = entity_id.partition("->")
    if not sep or not src or not dst:
        raise ValueError(f"arc entity_id must look like 's2->s4', got {entity_id!r}")
    return src, dst


def incident_arcs(node: str, arcs: Iterable[str]) -> list[str]:
    return [arc for arc in arcs if node in _ends(arc)]


def _combine(
    sources: list[Mapping[str, object]],
    template: Mapping[str, object],
    *,
    entity_id: str,
    entity_type: str,
    now_s: float,
    down: frozenset[str],
) -> dict:
    known = [s for s in sources if s.get("valid") is True and s.get("risk") is not None]
    unreliable = [
        s for s in sources
        if s["entity_id"] not in down and (s.get("valid") is not True or s.get("stale") is True)
    ]
    alerts = [s["last_alert_time"] for s in known if s.get("last_alert_time") is not None]
    risk = max(float(s["risk"]) for s in known) if known else None
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": template["run_id"],
        "config_hash": template["config_hash"],
        "entity_id": entity_id,
        "entity_type": entity_type,
        "t_monotonic_s": round(float(now_s), 6),
        "risk": risk,
        "last_alert_time": max(alerts) if alerts else None,
        "half_life_s": template["half_life_s"],
        "memory_mode": template["memory_mode"],
        "valid": risk is not None,
        "stale": bool(unreliable),
    }


@dataclass(frozen=True)
class AggregatedRisk:
    """What the routing consumes: risk per arc ``r_e`` and the transit nodes."""

    links: dict[str, dict]  # raw memory state per arc (R_link)
    nodes: dict[str, dict]  # "node:s2" -> RiskSnapshot(entity_type="node")
    arcs: dict[str, dict]  # effective r(u->v) per arc, entity_type="link"

    def arc_risk(self, entity_id: str) -> float | None:
        return self.arcs[entity_id]["risk"]

    def risks(self) -> dict[str, float | None]:
        return {entity: snap["risk"] for entity, snap in self.arcs.items()}

    def stale_arcs(self) -> list[str]:
        return [e for e, s in self.arcs.items() if s["stale"] or not s["valid"]]

    def records(self) -> list[dict]:
        """Published snapshots: one per transit node, one effective per arc."""

        return [*self.nodes.values(), *self.arcs.values()]


def aggregate(
    link_snapshots: Iterable[Mapping[str, object]],
    now_s: float,
    *,
    transit_nodes: Iterable[str] = TRANSIT_NODES,
    down: Iterable[str] = (),
) -> AggregatedRisk:
    links = {str(s["entity_id"]): dict(s) for s in link_snapshots}
    if not links:
        raise ValueError("no arc risk to aggregate")
    for entity in links:
        _ends(entity)
    down_set = frozenset(down)
    template = next(iter(links.values()))

    nodes: dict[str, dict] = {}
    for node in transit_nodes:
        incident = incident_arcs(node, links)
        if not incident:
            raise ValueError(f"transit node {node} has no monitored arc")
        nodes[node] = _combine(
            [links[a] for a in incident], template,
            entity_id=f"node:{node}", entity_type="node", now_s=now_s, down=down_set,
        )

    arcs: dict[str, dict] = {}
    for entity, snap in links.items():
        _, dst = _ends(entity)
        sources = [snap]
        if dst in nodes:
            sources.append({**nodes[dst], "entity_id": f"node:{dst}"})
        arcs[entity] = _combine(
            sources, template, entity_id=entity, entity_type="link", now_s=now_s, down=down_set,
        )
    return AggregatedRisk(
        links=links,
        nodes={f"node:{n}": s for n, s in nodes.items()},
        arcs=arcs,
    )
