"""RSK-02 · Persistent and decaying risk memory, one state per transit arc.

Rules from the design report (« Conserver une alerte sans la rendre
permanente ») :

    A(t) = normalized_score if confirmed else 0
    RD-H : R(t) = max(A(t), R_prev * 2 ** (-dt / H))
    R    : R(t) = max(A(t), R_prev)

* start of run: ``R = null``, ``valid = false``; first valid sample: ``R = A``;
* invalid or missing observation: freeze ``R`` and move the time reference, so
  an interval without data is never forgotten afterwards;
* more than 6 s without a valid observation: ``stale = true``, keep ``R``;
* duplicate or older timestamp: ignore it and record the problem;
* ``reset`` before every run.

Decay is only applied over observed time.  A valid observation at ``t``
attests the window ``(t - cycle_s, t]``; ``dt`` is therefore bounded by
``cycle_s`` even if ``tick`` did not run during a silence.  ``tick`` still
materialises every missing cycle, as required, and counts it.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import math
from typing import Iterable, Mapping

from .contracts import SCHEMA_VERSION, Anomaly, ContractError, parse_anomaly

LOG = logging.getLogger(__name__)

STALE_AFTER_S = 6.0
CYCLE_S = 2.0
MODE_DECAY = "decay"
MODE_PERSISTENT = "persistent"


@dataclass
class RiskState:
    """``RiskState`` of the design: kept per arc and per run."""

    risk: float | None = None
    t_ref: float | None = None  # time up to which the risk is already decayed
    last_valid_time: float | None = None
    last_input_time: float | None = None  # last accepted record, valid or not
    last_alert_time: float | None = None
    frozen_cycles: int = 0
    invalid_inputs: int = 0


@dataclass(frozen=True)
class Rejection:
    entity_id: str
    t: float
    reason: str


class RiskMemory:
    """Risk memory fed by the *active* detector's ``AnomalySnapshot`` records."""

    def __init__(
        self,
        entities: Iterable[str],
        *,
        run_id: str,
        config_hash: str,
        memory_mode: str = MODE_DECAY,
        half_life_s: float | None = 30.0,
        stale_after_s: float = STALE_AFTER_S,
        cycle_s: float = CYCLE_S,
        missing_grace_s: float | None = None,
    ) -> None:
        if memory_mode not in {MODE_DECAY, MODE_PERSISTENT}:
            raise ValueError("memory_mode must be 'decay' or 'persistent'")
        if memory_mode == MODE_DECAY:
            if half_life_s is None or not math.isfinite(half_life_s) or half_life_s <= 0:
                raise ValueError("decay mode needs a half-life > 0")
        else:
            half_life_s = None  # the contract imposes null for persistent memory
        if cycle_s <= 0 or stale_after_s <= 0:
            raise ValueError("cycle_s and stale_after_s must be > 0")
        self.entities = tuple(dict.fromkeys(entities))
        if not self.entities:
            raise ValueError("at least one monitored arc is required")
        self.memory_mode = memory_mode
        self.half_life_s = half_life_s
        self.stale_after_s = stale_after_s
        self.cycle_s = cycle_s
        self.missing_after_s = cycle_s + (cycle_s / 2 if missing_grace_s is None else missing_grace_s)
        self.reset(run_id, config_hash)

    # ------------------------------------------------------------------ state
    def reset(self, run_id: str, config_hash: str) -> None:
        """Forget every risk, time reference and alert before a new run."""

        if not run_id or not config_hash:
            raise ValueError("run_id and config_hash must be non-empty")
        self.run_id = run_id
        self.config_hash = config_hash
        self.states = {entity: RiskState() for entity in self.entities}
        self.rejections: list[Rejection] = []
        self.active_detector: str | None = None
        self._t_start: float | None = None

    def state(self, entity_id: str) -> RiskState:
        return self.states[entity_id]

    # ----------------------------------------------------------------- inputs
    def update(self, record: Mapping[str, object] | Anomaly, now_s: float) -> dict:
        """Apply one ``AnomalySnapshot`` and return the arc's ``RiskSnapshot``."""

        a = record if isinstance(record, Anomaly) else parse_anomaly(record)
        if a.run_id != self.run_id or a.config_hash != self.config_hash:
            raise ContractError(
                f"AnomalySnapshot of run {a.run_id}/{a.config_hash} sent to memory of "
                f"run {self.run_id}/{self.config_hash}"
            )
        if a.entity_id not in self.states:
            raise ContractError(f"AnomalySnapshot.entity_id {a.entity_id} is not a monitored transit arc")
        if a.role != "active":
            raise ContractError("only the active detector feeds the risk memory")
        if self.active_detector is None:
            self.active_detector = a.detector_id
        elif a.detector_id != self.active_detector:
            raise ContractError(
                f"active detector changed during the run ({self.active_detector} -> {a.detector_id})"
            )
        self._start(now_s)

        state = self.states[a.entity_id]
        if state.last_input_time is not None and a.t <= state.last_input_time:
            reason = "duplicate" if a.t == state.last_input_time else "older_than_previous"
            self.rejections.append(Rejection(a.entity_id, a.t, reason))
            LOG.warning(
                "risk_input_rejected run_id=%s entity_id=%s t=%.3f reason=%s",
                self.run_id, a.entity_id, a.t, reason,
            )
            return self.snapshot(a.entity_id, now_s)

        state.last_input_time = a.t
        if not a.valid:
            state.invalid_inputs += 1
            if state.t_ref is not None:
                state.t_ref = max(state.t_ref, a.t)  # freeze: no decay over this window
            return self.snapshot(a.entity_id, now_s)

        alert = a.alert
        if state.risk is None:
            state.risk = alert
        else:
            state.risk = max(alert, self._carry(state.risk, state.t_ref, a.t))
        state.t_ref = a.t if state.t_ref is None else max(state.t_ref, a.t)
        state.last_valid_time = a.t
        if alert > 0:
            state.last_alert_time = a.t
        return self.snapshot(a.entity_id, now_s)

    def tick(self, now_s: float) -> list[dict]:
        """Periodic control: freeze arcs whose cycle is missing, publish all states."""

        self._start(now_s)
        for entity, state in self.states.items():
            if state.risk is None:
                continue
            last = state.last_input_time
            if last is None or now_s - last > self.missing_after_s:
                if state.t_ref is None or now_s > state.t_ref:
                    state.t_ref = now_s
                    state.frozen_cycles += 1
                    LOG.info(
                        "risk_frozen run_id=%s entity_id=%s t=%.3f risk=%.6f",
                        self.run_id, entity, now_s, state.risk,
                    )
        return [self.snapshot(entity, now_s) for entity in self.entities]

    # ---------------------------------------------------------------- outputs
    def snapshot(self, entity_id: str, now_s: float) -> dict:
        state = self.states[entity_id]
        reference = state.last_valid_time if state.last_valid_time is not None else self._t_start
        stale = reference is not None and now_s - reference > self.stale_after_s
        valid = state.risk is not None
        return {
            "schema_version": SCHEMA_VERSION,
            "run_id": self.run_id,
            "config_hash": self.config_hash,
            "entity_id": entity_id,
            "entity_type": "link",
            "t_monotonic_s": round(float(now_s), 6),
            "risk": round(state.risk, 6) if valid else None,
            "last_alert_time": state.last_alert_time,
            "half_life_s": self.half_life_s,
            "memory_mode": self.memory_mode,
            "valid": valid,
            "stale": bool(stale),
        }

    # --------------------------------------------------------------- helpers
    def _carry(self, risk: float, t_ref: float | None, t: float) -> float:
        if self.memory_mode == MODE_PERSISTENT or t_ref is None:
            return risk
        dt = min(max(t - t_ref, 0.0), self.cycle_s)
        return risk * 2.0 ** (-dt / self.half_life_s)

    def _start(self, now_s: float) -> None:
        if self._t_start is None:
            self._t_start = float(now_s)


def crossing_time_s(initial: float, threshold: float, half_life_s: float) -> float:
    """Time for ``initial`` to decay below ``threshold``: ``H * log2(R0 / s)``."""

    return half_life_s * math.log2(initial / threshold)
