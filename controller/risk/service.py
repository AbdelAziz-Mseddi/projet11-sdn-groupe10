"""RSK-04 · Contract adapters between collector, detector, memory and routing.

``RiskQosService`` is the single object the controller needs:

* ``on_metric(MetricSnapshot)``   -> QoS cost of the arc (RSK-01) + freshness;
* ``on_anomaly(AnomalySnapshot)`` -> risk memory (RSK-02), active role only;
* ``tick(now_s)``                 -> ``RiskQosView``: per-arc ``q_e``, ``r_e``,
  weights ``w_e``, node aggregates (RSK-03) and the stale/incomplete arcs.

A contract error raises ``ContractError`` before any state changes.  Old or
duplicated timestamps are ignored and recorded.  Nothing unknown becomes zero.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
from pathlib import Path
from typing import Mapping

from controller.qos.catalog import DEFAULT_TOPOLOGY, load_topology, transit_arcs
from controller.qos.cost import STATUS_DOWN, STATUS_INCOMPLETE, arc_weight, cost_from_metric

from .aggregate import AggregatedRisk, aggregate
from .contracts import ContractError, check_metric, parse_anomaly
from .memory import CYCLE_S, STALE_AFTER_S, Rejection, RiskMemory
from .strategy import Strategy, strategy as get_strategy

LOG = logging.getLogger(__name__)


@dataclass
class ArcQos:
    entity_id: str
    t: float | None = None
    q: float | None = None  # cost of the latest window, None if unknown
    status: str = STATUS_INCOMPLETE
    missing: tuple[str, ...] = ("no_metric_yet",)
    flags: tuple[str, ...] = ()
    last_valid_q: float | None = None
    last_valid_time: float | None = None

    def record(self, now_s: float, t_start: float | None, stale_after_s: float) -> dict:
        reference = self.last_valid_time if self.last_valid_time is not None else t_start
        stale = reference is not None and now_s - reference > stale_after_s
        return {
            "kind": "qos_cost",
            "entity_id": self.entity_id,
            "t_monotonic_s": round(float(now_s), 6),
            "metric_time_s": self.t,
            "q": self.q,
            "status": self.status,
            "stale": bool(stale) and self.status != STATUS_DOWN,
            "age_s": None if self.last_valid_time is None else round(now_s - self.last_valid_time, 6),
            "last_valid_q": self.last_valid_q,
            "missing": list(self.missing),
            "flags": list(self.flags),
        }


@dataclass(frozen=True)
class RiskQosView:
    """Coherent per-arc state at one instant, handed to the routing (RTE-01)."""

    t: float
    strategy: Strategy
    qos: dict[str, dict]
    risk: AggregatedRisk

    def qos_costs(self) -> dict[str, float | None]:
        return {e: r["q"] for e, r in self.qos.items()}

    def weights(self) -> dict[str, float | None]:
        """``w_e = q_e + lambda * r_e``; ``None`` when a required term is unknown."""

        risks = self.risk.risks()
        return {e: arc_weight(r["q"], risks.get(e), self.strategy.lam) for e, r in self.qos.items()}

    def down_arcs(self) -> list[str]:
        return [e for e, r in self.qos.items() if r["status"] == STATUS_DOWN]

    def incomplete_arcs(self) -> list[str]:
        """Arcs in service whose cost or (for lambda > 0) risk is not usable."""

        out = []
        for e, r in self.qos.items():
            if r["status"] == STATUS_DOWN:
                continue
            risk_needed = self.strategy.lam > 0
            risk = self.risk.arcs[e]
            if r["q"] is None or r["stale"] or (risk_needed and (not risk["valid"] or risk["stale"])):
                out.append(e)
        return out

    def records(self) -> list[dict]:
        return [*self.risk.records(), *self.qos.values()]


@dataclass
class RiskQosService:
    strategy: Strategy | str = "RD30"
    run_id: str = "unset-run"
    config_hash: str | None = None
    topology_path: str | Path = DEFAULT_TOPOLOGY
    stale_after_s: float = STALE_AFTER_S
    cycle_s: float = CYCLE_S
    observations_ignored: int = field(default=0, init=False)
    metric_rejections: list[Rejection] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        if isinstance(self.strategy, str):
            self.strategy = get_strategy(self.strategy)
        topology, catalogue_hash = load_topology(self.topology_path)
        self.arcs = transit_arcs(topology)
        if self.config_hash is None:
            self.config_hash = catalogue_hash
        self.memory = RiskMemory(
            self.arcs,
            run_id=self.run_id,
            config_hash=self.config_hash,
            memory_mode=self.strategy.memory_mode,
            half_life_s=self.strategy.half_life_s,
            stale_after_s=self.stale_after_s,
            cycle_s=self.cycle_s,
        )
        self._reset_qos()

    def reset(self, run_id: str, config_hash: str) -> None:
        self.run_id, self.config_hash = run_id, config_hash
        self.memory.reset(run_id, config_hash)
        self._reset_qos()

    def _reset_qos(self) -> None:
        self._qos = {e: ArcQos(e) for e in self.arcs}
        self._t_start: float | None = None
        self.observations_ignored = 0
        self.metric_rejections = []

    # ----------------------------------------------------------------- inputs
    def on_metric(self, record: Mapping[str, object], now_s: float) -> dict:
        check_metric(record)
        self._check_run(record, "MetricSnapshot")
        entity = str(record["entity_id"])
        arc = self.arcs.get(entity)
        if arc is None:
            raise ContractError(f"MetricSnapshot.entity_id {entity} is not a monitored transit arc")
        if record["link_id"] != arc.link_id:
            raise ContractError(f"MetricSnapshot {entity}: link_id {record['link_id']} != {arc.link_id}")
        self._start(now_s)
        t = float(record["t_monotonic_s"])  # type: ignore[arg-type]
        state = self._qos[entity]
        if state.t is not None and t <= state.t:
            reason = "duplicate" if t == state.t else "older_than_previous"
            self.metric_rejections.append(Rejection(entity, t, reason))
            LOG.warning("qos_input_rejected run_id=%s entity_id=%s t=%.3f reason=%s", self.run_id, entity, t, reason)
            return state.record(now_s, self._t_start, self.stale_after_s)
        cost = cost_from_metric(record, arc.capacity_bps)
        state.t, state.q, state.status = t, cost.q, cost.status
        state.missing, state.flags = cost.missing, cost.flags
        if cost.q is not None:
            state.last_valid_q, state.last_valid_time = cost.q, t
        return state.record(now_s, self._t_start, self.stale_after_s)

    def on_anomaly(self, record: Mapping[str, object], now_s: float) -> dict | None:
        anomaly = parse_anomaly(record)
        if anomaly.role != "active":
            self.observations_ignored += 1
            return None
        if anomaly.detector_id != self.strategy.detector:
            raise ContractError(
                f"strategy {self.strategy.name} expects the active detector "
                f"{self.strategy.detector}, got {anomaly.detector_id}"
            )
        self._start(now_s)
        return self.memory.update(anomaly, now_s)

    def tick(self, now_s: float) -> RiskQosView:
        self._start(now_s)
        links = self.memory.tick(now_s)
        qos = {e: s.record(now_s, self._t_start, self.stale_after_s) for e, s in self._qos.items()}
        down = [e for e, r in qos.items() if r["status"] == STATUS_DOWN]
        return RiskQosView(now_s, self.strategy, qos, aggregate(links, now_s, down=down))

    # --------------------------------------------------------------- helpers
    def _check_run(self, record: Mapping[str, object], name: str) -> None:
        if record.get("run_id") != self.run_id or record.get("config_hash") != self.config_hash:
            raise ContractError(
                f"{name} of run {record.get('run_id')}/{record.get('config_hash')} sent to "
                f"run {self.run_id}/{self.config_hash}"
            )

    def _start(self, now_s: float) -> None:
        if self._t_start is None:
            self._t_start = float(now_s)
