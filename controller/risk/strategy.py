"""Campaign strategies (config/benchmarks.json) as risk/QoS parameters."""

from __future__ import annotations

from dataclasses import dataclass

from .memory import MODE_DECAY, MODE_PERSISTENT


@dataclass(frozen=True)
class Strategy:
    name: str
    lam: float  # weight of the risk in w_e = q_e + lam * r_e
    memory_mode: str
    half_life_s: float | None
    detector: str  # detector whose role must be "active"


STRATEGIES = {
    # Q: the risk is still computed and logged, but lambda = 0 ignores it.
    "Q": Strategy("Q", 0.0, MODE_DECAY, 30.0, "threshold"),
    "R": Strategy("R", 0.5, MODE_PERSISTENT, None, "threshold"),
    "RD15": Strategy("RD15", 0.5, MODE_DECAY, 15.0, "threshold"),
    "RD30": Strategy("RD30", 0.5, MODE_DECAY, 30.0, "threshold"),
    "RD60": Strategy("RD60", 0.5, MODE_DECAY, 60.0, "threshold"),
    "RDML30": Strategy("RDML30", 0.5, MODE_DECAY, 30.0, "iforest"),
}


def strategy(name: str) -> Strategy:
    try:
        return STRATEGIES[name]
    except KeyError:
        raise ValueError(f"unknown strategy {name!r}; expected one of {sorted(STRATEGIES)}") from None
