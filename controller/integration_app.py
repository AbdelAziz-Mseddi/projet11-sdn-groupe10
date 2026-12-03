"""FM-05 OS-Ken adapter: collector window -> routing -> Flow Manager.

It observes the CTL-04 event rather than polling switches itself.  All
calculation stays in :mod:`controller.integration`, which has ordinary unit
tests and no OS-Ken dependency.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import resource
from time import perf_counter

from os_ken.base import app_manager
from os_ken.controller.handler import set_ev_cls

from controller.collector.app import EventMetricSnapshots
from controller.detector import DetectionService, IsolationForestDetector
from controller.detector.threshold import ThresholdConfig, ThresholdDetector
from controller.flow_manager.app import FlowManagerApp
from controller.flow_manager.events import EventInstallResult
from controller.integration import ControllerLoop
from controller.risk import RiskQosService
from controller.routing import RoutingConfig, RoutingEngine, build_branches, load_topology


LOG = logging.getLogger("p11.integration")
REPO_ROOT = Path(__file__).resolve().parents[1]


class IntegrationApp(app_manager.OSKenApp):
    """Own the FM-05 in-process wiring, not a second controller socket."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        topology_path = os.environ.get("P11_TOPOLOGY", str(REPO_ROOT / "config" / "topology.json"))
        topology = load_topology(topology_path)
        run_id = os.environ.get("P11_RUN_ID")
        if not run_id:
            raise RuntimeError("FM-05 requires P11_RUN_ID; use python -m controller.run.")
        strategy = os.environ.get("P11_STRATEGY", "Q")
        config_hash = _config_hash(topology_path)
        self.risk = RiskQosService(strategy, run_id=run_id, config_hash=config_hash, topology_path=topology_path)
        model_path = os.environ.get("P11_IFOREST_MODEL")
        model = IsolationForestDetector.load(model_path) if model_path else None
        threshold_path = os.environ.get("P11_THRESHOLD_CONFIG")
        threshold = ThresholdDetector(ThresholdConfig(
            **json.loads(Path(threshold_path).read_text(encoding="utf-8"))
        )) if threshold_path else ThresholdDetector()
        output = os.environ.get("P11_EVAL_OUTPUT_DIR")
        self.output = Path(output) if output else None
        if self.output is not None:
            self.output.mkdir(parents=True, exist_ok=True)
        self.router = RoutingEngine(
            build_branches(topology),
            RoutingConfig.from_topology(topology, lam=self.risk.strategy.lam),
            run_id,
            config_hash,
        )
        self.loop = ControllerLoop(
            DetectionService(threshold=threshold, iforest=model, active_detector=self.risk.strategy.detector),
            self.risk,
            self.router,
            topology,
            self._submit_decision,
        )
        LOG.info("integration run_id=%s strategy=%s config_hash=%s", run_id, strategy, config_hash)

    @set_ev_cls(EventMetricSnapshots)
    def on_metric_snapshots(self, event: EventMetricSnapshots) -> None:
        manager = self._flow_manager()
        if manager is None or not manager.reference_ready:
            LOG.info("integration waiting for Flow Manager reference barriers")
            return
        try:
            started = perf_counter()
            step = self.loop.on_metric_snapshots(event.records)
            elapsed_ms = (perf_counter() - started) * 1000
        except (ValueError, RuntimeError) as exc:
            LOG.error("integration rejected metric window: %s", exc)
            return
        self._record("anomalies.jsonl", step.anomalies)
        self._record("risk.jsonl", step.risk_snapshots)
        self._record("route-decisions.jsonl", step.decisions)
        if self.output is not None:
            usage = resource.getrusage(resource.RUSAGE_SELF)
            self._record("controller-timings.jsonl", ({
                "t_monotonic_s": step.timestamp_s,
                "loop_ms": elapsed_ms,
                "cpu_user_s": usage.ru_utime,
                "cpu_system_s": usage.ru_stime,
                "peak_rss_kib": usage.ru_maxrss,
            },))
        LOG.info(
            "integration window=%.3f anomalies=%d decisions=%s",
            step.timestamp_s,
            len(step.anomalies),
            [decision["reason"] for decision in step.decisions],
        )

    @set_ev_cls(EventInstallResult)
    def on_install_result(self, event: EventInstallResult) -> None:
        result = event.result
        timestamp = float(result["end_time"])
        log = self.loop.on_install_result(result, timestamp)
        self._record("install-results.jsonl", (result,))
        LOG.info("integration install result generation=%s action=%s", result["generation"], log["action"])

    def _record(self, name: str, records: tuple[dict[str, object], ...]) -> None:
        if self.output is None or not records:
            return
        with (self.output / name).open("a", encoding="utf-8") as stream:
            for record in records:
                stream.write(json.dumps(record, allow_nan=False) + "\n")

    def _submit_decision(self, decision: dict[str, object]) -> None:
        manager = self._flow_manager()
        if manager is None:
            raise RuntimeError("FlowManagerApp is not loaded.")
        # The Flow Manager publishes EventInstallResult itself. Returning None
        # avoids reconciling an immediate NO_PATH result twice.
        manager.submit_route_decision(decision)
        return None

    @staticmethod
    def _flow_manager() -> FlowManagerApp | None:
        brick = app_manager.lookup_service_brick("FlowManagerApp")
        return brick if isinstance(brick, FlowManagerApp) else None


def _config_hash(path: str | Path) -> str:
    """Use the collector's exact catalogue hashing convention."""

    from controller.collector.catalog import config_hash

    return config_hash(Path(path).read_bytes())
