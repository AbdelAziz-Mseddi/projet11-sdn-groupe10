"""Per-arc weights and joint branch cost J(X) (RTE-01).

Formulas from the design document, p. 22-23::

    u_ext = clip((data_bps - flow_bps) / capacity_bps)
    d     = clip(delay_ms / 20) ; p = clip(loss_ratio / 0.05)
    q_e   = 0.001 + 0.4 d + 0.3 u_ext + 0.3 p
    w_e   = q_e + lambda * r_e
    J(X)  = C(aller X) + C(retour X)

``arc_qos_cost`` mirrors RSK-01 (owner: Kallel) so the router can be tested
before that module exists; once RSK-01 lands both must agree on the report
examples.  ``arc_risks`` applies the transit-node rule of RSK-03 to link risks.
Missing values stay ``None``: they are never turned into a zero cost or risk.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from .topology import Branch

COST_DECIMALS = 6
COMPARE_TOLERANCE = 1e-9
TRANSIT_NODES = ("s2", "s3")


def clip(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def qos_cost(
    data_bps: float, flow_bps: float, capacity_bps: float, delay_ms: float, loss_ratio: float
) -> float:
    """Pure arc QoS cost q_e."""

    if capacity_bps <= 0:
        raise ValueError("capacity_bps must be positive")
    u_ext = clip((data_bps - flow_bps) / capacity_bps)
    d = clip(delay_ms / 20.0)
    p = clip(loss_ratio / 0.05)
    return 0.001 + 0.4 * d + 0.3 * u_ext + 0.3 * p


def arc_id_for(link_id: str, entity_id: str) -> str:
    """Map MetricSnapshot ``link_id`` + ``entity_id`` (``s2->s4``) to ``L24:s2>s4``."""

    source, sep, destination = entity_id.partition("->")
    if not sep or not source or not destination:
        raise ValueError(f"Unexpected arc entity_id: {entity_id!r}")
    return f"{link_id}:{source}>{destination}"


def arc_qos_cost_from_metric(metric: Mapping[str, object], capacity_bps: float) -> float | None:
    """q_e from a MetricSnapshot, or ``None`` if the window is not usable for QoS."""

    if not metric.get("valid") or not metric.get("qos_valid"):
        return None
    fields = ("data_bps", "flow_bps", "delay_ms", "loss_ratio")
    values = [metric.get(name) for name in fields]
    if any(value is None for value in values):
        return None
    data_bps, flow_bps, delay_ms, loss_ratio = (float(v) for v in values)  # type: ignore[arg-type]
    return qos_cost(data_bps, flow_bps, capacity_bps, delay_ms, loss_ratio)


def arc_risks(link_risk: Mapping[str, float | None]) -> dict[str, float | None]:
    """Apply r(u->v) = max(R_link(u->v), R_node(v)) for v in {s2, s3}.

    ``link_risk`` is keyed by arc id (``L24:s2>s4``).  R_node(v) is the max of
    the known risks of the inter-switch arcs incident to v.
    """

    def endpoints(arc_id: str) -> tuple[str, str]:
        source, _, destination = arc_id.partition(":")[2].partition(">")
        return source, destination

    node_risk: dict[str, float | None] = {}
    for node in TRANSIT_NODES:
        known = [
            r
            for arc, r in link_risk.items()
            if r is not None and node in endpoints(arc)
        ]
        node_risk[node] = max(known) if known else None

    result: dict[str, float | None] = {}
    for arc, r in link_risk.items():
        if r is None:
            result[arc] = None
            continue
        destination = endpoints(arc)[1]
        node = node_risk.get(destination)
        result[arc] = max(r, node) if node is not None else r
    return result


@dataclass(frozen=True)
class BranchCost:
    branch: str
    qos_cost: float
    risk_cost: float  # already multiplied by lambda

    @property
    def total(self) -> float:
        return round(self.qos_cost + self.risk_cost, COST_DECIMALS)


def branch_cost(
    branch: Branch,
    qos: Mapping[str, float | None],
    risk: Mapping[str, float | None],
    lam: float,
) -> BranchCost | None:
    """Joint cost J of a branch, or ``None`` if a needed arc value is missing."""

    q_sum = 0.0
    r_sum = 0.0
    for arc in branch.arcs:
        q = qos.get(arc)
        if q is None:
            return None
        q_sum += q
        if lam:
            r = risk.get(arc)
            if r is None:
                return None
            r_sum += r
    return BranchCost(
        branch.name, round(q_sum, COST_DECIMALS), round(lam * r_sum, COST_DECIMALS)
    )


def relative_gain(current: float, candidate: float) -> float | None:
    """g = (J_current - J_candidate) / J_current."""

    if current <= 0:
        return None
    return (current - candidate) / current
