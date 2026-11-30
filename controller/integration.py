"""Pure FM-05 controller loop, prepared before the CTL-04 OS-Ken adapter.

``ControllerLoop`` consumes one coherent CTL-04 MetricSnapshot window.  It
uses the existing detector, QoS/risk service and router, then hands any
RouteDecision to a caller-owned Flow Manager function.  It deliberately knows
nothing about OS-Ken events: FM-05 will add that small adapter only after
CTL-04 is in ``main``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping, Sequence

from controller.detector import DetectionService
from controller.risk import RiskQosService
from controller.routing import RoutingEngine, arc_index, down_links, window_from_view


InstallSubmitter = Callable[[Mapping[str, object]], Mapping[str, object] | None]


@dataclass(frozen=True)
class IntegrationStep:
    """Records produced from one complete metric window."""

    timestamp_s: float
    anomalies: tuple[dict[str, object], ...]
    decisions: tuple[dict[str, object], ...]
    install_logs: tuple[dict[str, object], ...]
    risk_snapshots: tuple[dict[str, object], ...]


class ControllerLoop:
    """Connect detector, risk, routing and Flow Manager without widening data.

    A decision is sent once.  ``submit_decision`` may return an immediate
    InstallResult (for example, ``UNAVAILABLE`` for ``NO_PATH``), or ``None``
    when the asynchronous Flow Manager is waiting for OpenFlow barriers.  The
    eventual result must then be sent to :meth:`on_install_result` by FM-05.
    """

    def __init__(
        self,
        detector: DetectionService,
        risk: RiskQosService,
        router: RoutingEngine,
        topology: Mapping[str, object],
        submit_decision: InstallSubmitter,
    ) -> None:
        self.detector = detector
        self.risk = risk
        self.router = router
        self.arcs = arc_index(topology)
        self.submit_decision = submit_decision
        self._down_links: set[str] = set()

    def on_metric_snapshots(self, records: Sequence[Mapping[str, object]]) -> IntegrationStep:
        """Process exactly one coherent CTL-04 measurement window.

        CTL-04 publishes all monitored arcs together.  Rejecting empty,
        mixed-time or mixed-run batches prevents a route from combining values
        from distinct windows.
        """

        timestamp = _batch_timestamp(records)
        anomalies: list[dict[str, object]] = []
        decisions: list[dict[str, object]] = []
        logs: list[dict[str, object]] = []

        for record in records:
            self.risk.on_metric(record, timestamp)
            batch = self.detector.process(record, timestamp)
            anomalies.append(batch.active)
            if batch.observation is not None:
                anomalies.append(batch.observation)
            self.risk.on_anomaly(batch.active, timestamp)

        view = self.risk.tick(timestamp)
        observed_down = down_links(view, self.arcs)
        for link_id in sorted(observed_down - self._down_links):
            self._forward(self.router.on_link_status(link_id, False, timestamp).decision, timestamp, decisions, logs)
        for link_id in sorted(self._down_links - observed_down):
            self._forward(self.router.on_link_status(link_id, True, timestamp).decision, timestamp, decisions, logs)
        self._down_links = observed_down
        self._forward(
            self.router.on_window(window_from_view(view, self.arcs)).decision,
            timestamp,
            decisions,
            logs,
        )
        return IntegrationStep(timestamp, tuple(anomalies), tuple(decisions), tuple(logs),
                               tuple(view.risk.records()))

    def on_install_result(self, result: Mapping[str, object], timestamp_s: float) -> dict:
        """Forward the asynchronous FM-03/FM-04 result to RTE-05."""

        return self.router.on_install_result(result, timestamp_s)

    def _forward(
        self,
        decision: dict | None,
        timestamp: float,
        decisions: list[dict[str, object]],
        logs: list[dict[str, object]],
    ) -> None:
        if decision is None:
            return
        decisions.append(decision)
        result = self.submit_decision(decision)
        if result is not None:
            logs.append(self.on_install_result(result, timestamp))


def _batch_timestamp(records: Sequence[Mapping[str, object]]) -> float:
    if not records:
        raise ValueError("MetricSnapshot batch must not be empty.")
    first = records[0]
    run_id, config_hash = first.get("run_id"), first.get("config_hash")
    timestamp = first.get("t_monotonic_s")
    if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
        raise ValueError("MetricSnapshot.t_monotonic_s must be numeric.")
    now = float(timestamp)
    entities: set[str] = set()
    for record in records:
        if record.get("run_id") != run_id or record.get("config_hash") != config_hash:
            raise ValueError("MetricSnapshot batch mixes run_id or config_hash.")
        if record.get("t_monotonic_s") != timestamp:
            raise ValueError("MetricSnapshot batch mixes timestamps.")
        entity = record.get("entity_id")
        if not isinstance(entity, str) or not entity or entity in entities:
            raise ValueError("MetricSnapshot batch has a missing or duplicate entity_id.")
        entities.add(entity)
    return now
