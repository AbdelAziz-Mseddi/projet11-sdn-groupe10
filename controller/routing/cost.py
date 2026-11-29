"""Joint branch cost J(X) (RTE-01).

The per-arc QoS cost ``q_e`` (RSK-01) and the effective arc risk ``r_e``
(RSK-03) come from ``controller.qos`` and ``controller.risk``.  This module only
sums them along a branch, in both directions (design, p. 23)::

    w_e  = q_e + lambda * r_e
    J(X) = C(aller X) + C(retour X)

``qos_cost`` and ``risk_cost`` are kept apart because ``RouteDecision``
publishes both; ``risk_cost`` is already multiplied by lambda.  A missing value
stays missing: the branch is then not measurable.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from controller.qos.cost import COMPARE_TOLERANCE, COST_DECIMALS

from .topology import Branch

__all__ = ["COMPARE_TOLERANCE", "COST_DECIMALS", "BranchCost", "branch_cost", "relative_gain"]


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
    """Joint cost J of a branch, or ``None`` if a needed arc value is missing.

    With ``lam = 0`` (strategy Q) the risk is ignored, even when unknown, as in
    ``controller.qos.arc_weight``.
    """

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
