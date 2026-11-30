"""Branch definitions derived from ``config/topology.json``.

A branch is the pair of node paths (``aller`` h1 -> h2 and ``retour`` h2 -> h1)
plus the inter-switch arcs that the routing cost sums.  Access links are not
part of the cost (design, p. 22-23).
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Mapping

BRANCHES = ("A", "B")


class RoutingTopologyError(ValueError):
    """Raised when the catalogue cannot describe the two service branches."""


@dataclass(frozen=True)
class Branch:
    name: str
    aller: tuple[str, ...]
    retour: tuple[str, ...]
    aller_arcs: tuple[str, ...]
    retour_arcs: tuple[str, ...]
    links: frozenset[str]

    @property
    def arcs(self) -> tuple[str, ...]:
        return self.aller_arcs + self.retour_arcs

    def paths(self) -> dict[str, list[str]]:
        """Return the ``{aller, retour}`` object used by RouteDecision."""

        return {"aller": list(self.aller), "retour": list(self.retour)}


def load_topology(path: str | Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RoutingTopologyError(f"Cannot load topology catalogue: {exc}") from exc


def build_branches(topology: Mapping[str, object]) -> dict[str, Branch]:
    """Build branches A and B from ``paths`` and the transit links."""

    arc_of: dict[tuple[str, str], tuple[str, str]] = {}
    for link in topology["links"]:  # type: ignore[index]
        if link["kind"] != "transit":
            continue
        for direction in link["directions"]:
            key = (direction["source"], direction["destination"])
            arc_of[key] = (direction["arc_id"], link["link_id"])

    branches = {}
    for name in BRANCHES:
        try:
            aller = tuple(topology["paths"][name])  # type: ignore[index]
        except KeyError as exc:
            raise RoutingTopologyError(f"Missing path for branch {name}") from exc
        retour = tuple(reversed(aller))
        aller_arcs, retour_arcs, links = [], [], set()
        for nodes, arcs in ((aller, aller_arcs), (retour, retour_arcs)):
            for u, v in zip(nodes, nodes[1:]):
                if (u, v) in arc_of:
                    arc_id, link_id = arc_of[(u, v)]
                    arcs.append(arc_id)
                    links.add(link_id)
        if len(aller_arcs) != len(retour_arcs) or not aller_arcs:
            raise RoutingTopologyError(f"Branch {name} has no symmetric transit arcs")
        branches[name] = Branch(
            name, aller, retour, tuple(aller_arcs), tuple(retour_arcs), frozenset(links)
        )
    return branches


def branch_from_paths(
    branches: Mapping[str, Branch], paths: Mapping[str, object] | None
) -> str | None:
    """Return the branch whose two node paths match ``paths`` exactly."""

    if not paths:
        return None
    for name, branch in branches.items():
        if list(paths.get("aller", ())) == list(branch.aller) and list(
            paths.get("retour", ())
        ) == list(branch.retour):
            return name
    return None


def arc_index(topology: Mapping[str, object]) -> dict[str, str]:
    """Map contract entity ids (``s2->s4``) to catalogue arc ids (``L24:s2>s4``)."""

    return {
        f"{direction['source']}->{direction['destination']}": direction["arc_id"]
        for link in topology["links"]  # type: ignore[index]
        if link["kind"] == "transit"
        for direction in link["directions"]
    }


def arc_capacities(topology: Mapping[str, object]) -> dict[str, float]:
    return {
        direction["arc_id"]: float(direction["capacity_bps"])
        for link in topology["links"]  # type: ignore[index]
        for direction in link["directions"]
    }
