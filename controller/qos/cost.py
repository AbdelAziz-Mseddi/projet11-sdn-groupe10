"""RSK-01 · QoS cost of one transit arc, with the service's own traffic removed.

Formulas from the design report (§ « Comparer la qualité sans pénaliser son
propre service ») :

    u_ext = clip((data_bps - flow_bps) / capacity_bps)
    d     = clip(delay_ms / 20)
    p     = clip(loss_ratio / 0.05)
    q_e   = 0.001 + 0.4 * d + 0.3 * u_ext + 0.3 * p
    w_e   = q_e + lambda * r_e            C(P) = sum of w_e

Everything here is a pure function: no clock, no I/O, no global state.  A
missing input never becomes a zero; it makes the cost ``None`` and the reason is
returned.  Costs are rounded to 1e-6 and compared with a 1e-9 tolerance, as the
routing rules require.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable, Mapping, Sequence

COST_FLOOR = 0.001
W_DELAY = 0.4
W_LOAD = 0.3
W_LOSS = 0.3
DELAY_REF_MS = 20.0
LOSS_REF = 0.05
COST_DECIMALS = 6
COMPARE_TOLERANCE = 1e-9
LAMBDA_RISK = 0.5  # initial value for the risk strategies; Q uses 0
# flow_bps may exceed data_bps by measurement jitter (flow and port counters are
# read at slightly different instants).  Beyond this relative margin the
# counters are declared inconsistent instead of silently clipping the
# difference.  Calibrated on the real lab run ctl0203-A-01 (iperf3 5 Mbit/s,
# service alone on branch A): steady-state excess up to 6.8 %, 35 % only in the
# window where the traffic stops (results/rsk-04).  Was 5 % before real data.
FLOW_EXCESS_TOLERANCE = 0.10

STATUS_OK = "OK"
STATUS_INCOMPLETE = "INCOMPLETE"  # arc in service, cost unknown
STATUS_DOWN = "DOWN"  # arc physically cut: remove it from the graph


def clip(x: float, low: float = 0.0, high: float = 1.0) -> float:
    return min(high, max(low, x))


@dataclass(frozen=True)
class QosCost:
    """Cost of one arc and the normalised terms that produced it."""

    q: float | None
    u_ext: float | None
    d: float | None
    p: float | None
    status: str
    missing: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        return self.q is not None


def _is_number(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def qos_cost(
    *,
    data_bps: float | None,
    flow_bps: float | None,
    capacity_bps: float,
    delay_ms: float | None,
    loss_ratio: float | None,
) -> QosCost:
    """Return ``q_e`` for one arc, or ``None`` with the list of missing inputs.

    ``flow_bps`` is the h1<->h2 service rate measured on the same arc and the
    same window as ``data_bps``.  ``flow_bps = 0`` is accepted only because the
    collector publishes it when the service is known to be absent from the arc.
    """

    if not _is_number(capacity_bps) or capacity_bps <= 0:
        raise ValueError("capacity_bps must be a positive finite number")

    values = {
        "data_bps": data_bps,
        "flow_bps": flow_bps,
        "delay_ms": delay_ms,
        "loss_ratio": loss_ratio,
    }
    missing = []
    for name, value in values.items():
        if value is None:
            missing.append(name)
        elif not _is_number(value) or float(value) < 0:
            raise ValueError(f"{name} must be a finite number >= 0 or None")
    flags: list[str] = []

    u_ext = None
    if data_bps is not None and flow_bps is not None:
        diff = float(data_bps) - float(flow_bps)
        if diff < 0:
            if -diff > FLOW_EXCESS_TOLERANCE * max(float(data_bps), float(flow_bps)):
                missing.append("consistent_counters")
                flags.append("flow_exceeds_data")
            else:
                flags.append("flow_above_data_clipped")
                u_ext = 0.0
        else:
            u_ext = clip(diff / float(capacity_bps))
            if diff > capacity_bps:
                flags.append("external_load_above_capacity_clipped")

    d = None if delay_ms is None else clip(float(delay_ms) / DELAY_REF_MS)
    p = None if loss_ratio is None else clip(float(loss_ratio) / LOSS_REF)

    if missing or u_ext is None or d is None or p is None:
        return QosCost(None, u_ext, d, p, STATUS_INCOMPLETE, tuple(missing), tuple(flags))
    q = COST_FLOOR + W_DELAY * d + W_LOAD * u_ext + W_LOSS * p
    return QosCost(round(q, COST_DECIMALS), u_ext, d, p, STATUS_OK, (), tuple(flags))


def cost_from_metric(snapshot: Mapping[str, object], capacity_bps: float) -> QosCost:
    """Cost of a ``MetricSnapshot`` record (contract collective-1.1).

    The data group (``data_bps``, ``flow_bps``) is used only when
    ``data_valid`` is true and the quality group (``delay_ms``,
    ``loss_ratio``) only when ``qos_valid`` is true.  A ``link_down`` flag
    gives ``DOWN``, which is not the same thing as a missing measure.
    """

    flags = snapshot.get("quality_flags") or []
    if "link_down" in flags:
        return QosCost(None, None, None, None, STATUS_DOWN, ("link_down",), ("link_down",))
    data_ok = snapshot.get("data_valid") is True
    qos_ok = snapshot.get("qos_valid") is True
    result = qos_cost(
        data_bps=snapshot.get("data_bps") if data_ok else None,  # type: ignore[arg-type]
        flow_bps=snapshot.get("flow_bps") if data_ok else None,  # type: ignore[arg-type]
        capacity_bps=capacity_bps,
        delay_ms=snapshot.get("delay_ms") if qos_ok else None,  # type: ignore[arg-type]
        loss_ratio=snapshot.get("loss_ratio") if qos_ok else None,  # type: ignore[arg-type]
    )
    extra = tuple(name for name, ok in (("data_valid", data_ok), ("qos_valid", qos_ok)) if not ok)
    if extra:
        return QosCost(
            None, result.u_ext, result.d, result.p, STATUS_INCOMPLETE,
            tuple(dict.fromkeys(extra + result.missing)), result.flags,
        )
    return result


def arc_weight(q: float | None, r: float | None, lam: float) -> float | None:
    """``w_e = q_e + lambda * r_e``.  With ``lambda = 0`` (strategy Q) the
    risk is ignored, even when it is unknown."""

    if q is None:
        return None
    if lam == 0:
        return round(q, COST_DECIMALS)
    if r is None:
        return None
    return round(q + lam * r, COST_DECIMALS)


def path_arcs(nodes: Sequence[str]) -> list[str]:
    """``["s1", "s2", "s4"]`` -> ``["s1->s2", "s2->s4"]`` (switch hops only)."""

    switches = [n for n in nodes if n.startswith("s")]
    return [f"{a}->{b}" for a, b in zip(switches, switches[1:])]


def path_cost(arcs: Iterable[str], weights: Mapping[str, float | None]) -> float | None:
    """``C(P)``: sum of the arc weights, ``None`` if one weight is unknown."""

    total = 0.0
    for arc in arcs:
        w = weights.get(arc)
        if w is None:
            return None
        total += w
    return round(total, COST_DECIMALS)


def costs_equal(a: float, b: float) -> bool:
    return abs(a - b) <= COMPARE_TOLERANCE
