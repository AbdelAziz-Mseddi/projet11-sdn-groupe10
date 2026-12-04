"""Read-only HTTP bridge between the controller's JSONL journals and the frontend.

The controller (OS-Ken) exposes no HTTP API. It appends contract records
(collective-1.1) to ``P11_EVAL_OUTPUT_DIR`` and the collector writes
``MetricSnapshot`` records to ``P11_METRICS_OUT`` and port up/down events to
``P11_EVENTS_OUT``. This bridge reads those files and serves one aggregated
``DashboardState`` to the browser.

Two modes:

* ``live``   -- point it at the output directory of a running trial; every
  request reflects the latest records written so far.
* ``replay`` -- point it at a recorded run (default: the EVA-02 pilot
  ``results/eva-02/real-run-B1-Q-D-r03/raw``); ``?t=<seconds>`` selects the
  replay cursor on the run's monotonic clock.

The bridge never writes to the controller, the switches or the run files.
Standard library only; binds to 127.0.0.1 by default.

    python -m tools.dashboard_api                       # replay of the pilot
    python -m tools.dashboard_api --live --run-dir DIR  # live trial
        [--metrics FILE] [--events FILE]                # if written outside DIR
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RUN = ROOT / "results" / "eva-02" / "real-run-B1-Q-D-r03" / "raw"
TOPOLOGY = ROOT / "config" / "topology.json"
BENCHMARKS = ROOT / "config" / "benchmarks.json"
CAMPAIGN_STATUS = ROOT / "results" / "campaign-status.json"
COMPARISONS = ROOT / "results" / "campaign-2026-12-04" / "comparaisons-appariees.csv"

# Version of the HTTP contract (contracts/Dashboard*.schema.json, CampaignState.schema.json).
API_VERSION = "dashboard-1.0"
HISTORY_POINTS = 150
EVENT_LIMIT = 200
JOURNALS = {
    "metrics": "metrics.jsonl",
    "anomalies": "anomalies.jsonl",
    "risk": "risk.jsonl",
    "decisions": "route-decisions.jsonl",
    "installs": "install-results.jsonl",
    "events": "events.jsonl",
    "lab_events": "lab-link-events.jsonl",
}


# --------------------------------------------------------------------------- files

@dataclass
class _Cached:
    key: tuple[int, int] | None = None
    records: list[dict[str, Any]] = field(default_factory=list)


class JournalReader:
    """Reads JSONL journals, re-parsing a file only when its size or mtime changes.

    A partially written last line (live mode) is skipped until it is complete.
    """

    def __init__(self, run_dir: Path, metrics_path: Path | None = None, events_path: Path | None = None):
        self.run_dir = run_dir
        self.paths = {name: run_dir / file for name, file in JOURNALS.items()}
        if metrics_path is not None:
            self.paths["metrics"] = metrics_path
        if events_path is not None:
            self.paths["events"] = events_path
        self._cache: dict[str, _Cached] = {name: _Cached() for name in self.paths}

    def read(self, name: str) -> list[dict[str, Any]]:
        path = self.paths[name]
        cached = self._cache[name]
        try:
            stat = path.stat()
        except FileNotFoundError:
            cached.key, cached.records = None, []
            return []
        key = (stat.st_size, stat.st_mtime_ns)
        if key != cached.key:
            cached.records = list(parse_jsonl(path.read_text(encoding="utf-8")))
            cached.key = key
        return cached.records

    def all(self) -> dict[str, list[dict[str, Any]]]:
        return {name: self.read(name) for name in self.paths}


def parse_jsonl(text: str) -> Iterable[dict[str, Any]]:
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue  # incomplete line still being written
        if isinstance(record, dict):
            yield record


# --------------------------------------------------------------------------- state

def record_time(kind: str, record: dict[str, Any]) -> float | None:
    """Monotonic time at which a record becomes visible to an operator."""
    if kind == "decisions":
        value = record.get("decision_time")
    elif kind == "installs":
        value = record.get("end_time", record.get("start_time"))
    else:
        value = record.get("t_monotonic_s")
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None


def branch_of(path: dict[str, Any] | None) -> str | None:
    """Service branch A (via s2) or B (via s3) from a contract path object."""
    if not path:
        return None
    hops = path.get("aller") or []
    if "s2" in hops:
        return "A"
    if "s3" in hops:
        return "B"
    return None


def _latest_by(records: Iterable[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for record in records:
        latest[record.get(key)] = record
    return latest


def build_state(journals: dict[str, list[dict[str, Any]]], topology: dict[str, Any], *,
                mode: str, cursor: float | None = None) -> dict[str, Any]:
    """Aggregate contract journals into the frontend's DashboardState.

    ``cursor`` limits the view to records visible at that monotonic time
    (replay). ``None`` means the latest records (live, or end of replay).
    """
    times = [t for kind, records in journals.items() for r in records
             if (t := record_time(kind, r)) is not None]
    t_min = min(times) if times else None
    t_max = max(times) if times else None
    if cursor is not None and t_max is not None:
        cursor = max(min(cursor, t_max), t_min if t_min is not None else cursor)

    def visible(kind: str) -> list[dict[str, Any]]:
        out = []
        for record in journals.get(kind, []):
            t = record_time(kind, record)
            if t is None or cursor is None or t <= cursor:
                out.append(record)
        out.sort(key=lambda r: record_time(kind, r) or 0.0)
        return out

    metrics = visible("metrics")
    anomalies = visible("anomalies")
    risk = visible("risk")
    decisions = visible("decisions")
    installs = visible("installs")

    monitored = topology.get("monitored_arcs", [])
    arc_entity = {arc: _arc_entity(arc) for arc in monitored}
    latest_metric = _latest_by(metrics, "entity_id")
    history: dict[str, list[dict[str, Any]]] = {entity: [] for entity in arc_entity.values()}
    for record in metrics:
        series = history.get(record.get("entity_id"))
        if series is not None:
            series.append({key: record.get(key) for key in
                           ("t_monotonic_s", "data_bps", "utilization", "delay_ms", "loss_ratio", "valid")})
    history = {entity: series[-HISTORY_POINTS:] for entity, series in history.items()}

    last_success = next((r for r in reversed(installs) if r.get("status") == "SUCCESS"), None)
    active_paths = last_success.get("active_paths") if last_success else None

    run_ids = [r.get("run_id") for kind in ("metrics", "decisions", "installs") for r in journals.get(kind, [])]
    hashes = [r.get("config_hash") for kind in ("metrics", "decisions") for r in journals.get(kind, [])]

    return {
        "schema_version": API_VERSION,
        "mode": mode,
        "source": {
            "run_id": next((x for x in run_ids if x), None),
            "config_hash": next((x for x in hashes if x), None),
            "cursor_s": cursor if cursor is not None else t_max,
            "t_min_s": t_min,
            "t_max_s": t_max,
        },
        "metrics": [latest_metric.get(entity) for entity in arc_entity.values() if entity in latest_metric],
        "metric_history": history,
        "anomalies": list(_latest_by(anomalies, "entity_id").values()),
        "confirmed_anomalies": [r for r in anomalies if r.get("confirmed")][-EVENT_LIMIT:],
        "risk": list(_latest_by(risk, "entity_id").values()),
        "decisions": decisions[-EVENT_LIMIT:],
        "installs": installs[-EVENT_LIMIT:],
        "active": {
            "branch": branch_of(active_paths),
            "generation": last_success.get("active_generation") if last_success else None,
            "paths": active_paths,
        },
        "events": build_events(journals, visible)[:EVENT_LIMIT],
    }


def _arc_entity(arc_id: str) -> str:
    # "L12:s1>s2" -> "s1->s2"
    return arc_id.split(":", 1)[1].replace(">", "->")


def build_events(journals: dict[str, Any], visible) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for record in visible("events"):
        kind = record.get("event", "event")
        if kind == "port_status":
            state = "down" if record.get("down") else "up"
            detail = f"{record.get('switch')} port {record.get('port_no')} {state} ({', '.join(record.get('arcs') or [])})"
            severity = "warning" if record.get("down") else "info"
        else:
            detail, severity = json.dumps({k: v for k, v in record.items() if k not in ("run_id", "config_hash")}), "info"
        events.append(_event(record.get("t_monotonic_s"), "PortStatus", "Collector", severity, detail,
                             link=_link_of_arcs(record.get("arcs"))))
    for record in visible("lab_events"):
        receipt = record.get("receipt") or {}
        events.append(_event(record.get("t_monotonic_s"), "LabEvent", "Mininet lab", "warning",
                             f"{record.get('event')} · {receipt.get('link_id', '')} requested {receipt.get('requested_state', '')}",
                             link=receipt.get("link_id")))
    for record in visible("anomalies"):
        if record.get("confirmed"):
            events.append(_event(record.get("t_monotonic_s"), "AnomalySnapshot", "Detector", "warning",
                                 f"{record.get('entity_id')} confirmed by {record.get('detector_id')} · score {record.get('normalized_score')}",
                                 entity=record.get("entity_id")))
    for record in visible("decisions"):
        old, new = branch_of(record.get("old_path")), branch_of(record.get("new_path"))
        events.append(_event(record.get("decision_time"), "RouteDecision", "Routing Engine",
                             "warning" if record.get("degraded") else "info",
                             f"{record.get('reason')} · {old or '—'} → {new or '—'} · total cost {record.get('total_cost')}",
                             generation=record.get("generation")))
    for record in visible("installs"):
        ok = record.get("status") == "SUCCESS"
        events.append(_event(record.get("end_time"), "InstallResult", "Flow Manager", "success" if ok else "critical",
                             f"{record.get('status')} · verification {record.get('verification_status')} · switches {', '.join(record.get('installed_switches') or [])}",
                             generation=record.get("generation")))
    events.sort(key=lambda e: e["t_s"] if e["t_s"] is not None else -1, reverse=True)
    return events


def _link_of_arcs(arcs: list[str] | None) -> str | None:
    return arcs[0].split(":", 1)[0] if arcs else None


def _event(t, category, component, severity, detail, *, link=None, entity=None, generation=None):
    return {"t_s": t, "category": category, "component": component, "severity": severity,
            "detail": detail, "link": link, "entity": entity, "generation": generation}


# --------------------------------------------------------------------------- campaign

def campaign_state() -> dict[str, Any]:
    status = json.loads(CAMPAIGN_STATUS.read_text(encoding="utf-8"))
    benchmarks = json.loads(BENCHMARKS.read_text(encoding="utf-8"))
    batches = [{
        "id": name,
        "strategies": benchmarks[name]["strategies"],
        "profiles": benchmarks[name]["profiles"],
        "new_runs": benchmarks[name]["new_runs"],
    } for name in ("B1", "B2", "B3")]
    comparisons = []
    if COMPARISONS.exists():
        with COMPARISONS.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                comparisons.append({key: _number(value) for key, value in row.items()})
    return {
        "schema_version": API_VERSION,
        "status": status.get("status"),
        "planned_unique_runs": status.get("planned_unique_runs"),
        "completed_runs": status.get("completed_runs"),
        "current_config_hash": status.get("current_config_hash"),
        "source_snapshot": status.get("source_snapshot"),
        "repetitions": benchmarks.get("repetitions"),
        "batches": batches,
        "comparisons": comparisons,
    }


def _number(value: str) -> Any:
    if value is None or value.strip() == "":
        return None  # empty cell: zero denominator, missing data or window not reached
    try:
        number = float(value)
    except (TypeError, ValueError):
        return value
    if not math.isfinite(number):
        return None
    return int(number) if number.is_integer() and "." not in value else number


# --------------------------------------------------------------------------- http

class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, reader: JournalReader, mode: str):
        super().__init__(address, DashboardHandler)
        self.reader = reader
        self.mode = mode
        self.topology = json.loads(TOPOLOGY.read_text(encoding="utf-8"))


class DashboardHandler(BaseHTTPRequestHandler):
    server: DashboardServer

    def do_GET(self):  # noqa: N802 (http.server API)
        url = urlparse(self.path)
        query = parse_qs(url.query)
        try:
            if url.path == "/api/health":
                run_dir = self.server.reader.run_dir.resolve()
                shown = run_dir.relative_to(ROOT).as_posix() if run_dir.is_relative_to(ROOT) else run_dir.name
                body = {"schema_version": API_VERSION, "ok": True, "mode": self.server.mode, "run_dir": shown}
            elif url.path == "/api/topology":
                body = self.server.topology
            elif url.path == "/api/state":
                cursor = None
                if self.server.mode == "replay" and "t" in query:
                    cursor = float(query["t"][0])
                body = build_state(self.server.reader.all(), self.server.topology,
                                   mode=self.server.mode, cursor=cursor)
            elif url.path == "/api/campaign":
                body = campaign_state()
            else:
                return self._send(404, {"error": "not found"})
        except (ValueError, OSError) as error:
            return self._send(400, {"error": str(error)})
        self._send(200, body)

    def _send(self, status: int, body: Any) -> None:
        payload = json.dumps(body, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format, *args):  # quieter console
        pass


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value) if value else None


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    env_dir = os.environ.get("P11_EVAL_OUTPUT_DIR")
    parser.add_argument("--run-dir", type=Path, default=Path(env_dir) if env_dir else DEFAULT_RUN,
                        help="directory holding the controller JSONL journals")
    parser.add_argument("--metrics", type=Path,
                        help="collector MetricSnapshot file (default: <run-dir>/metrics.jsonl; live: $P11_METRICS_OUT if set)")
    parser.add_argument("--events", type=Path,
                        help="collector port up/down events (default: <run-dir>/events.jsonl; live: $P11_EVENTS_OUT if set)")
    parser.add_argument("--live", action="store_true", default=bool(env_dir),
                        help="serve the latest records of a running trial instead of a replay")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8011)
    args = parser.parse_args(argv)
    if not args.run_dir.is_dir():
        parser.error(f"run directory not found: {args.run_dir}")
    mode = "live" if args.live else "replay"
    if mode == "live":
        # The collector's own settings locate its files during a trial. A replay never
        # reads them, so a leftover export cannot mix a live trial into an old run.
        args.metrics = args.metrics or _env_path("P11_METRICS_OUT")
        args.events = args.events or _env_path("P11_EVENTS_OUT")
    reader = JournalReader(args.run_dir, args.metrics, args.events)
    server = DashboardServer((args.host, args.port), reader, mode)
    print(f"Dashboard API ({mode}) on http://{args.host}:{args.port} · journals: {args.run_dir}")
    for name in ("metrics", "events"):
        path = reader.paths[name]
        state = "found" if path.exists() else ("not written yet" if mode == "live" else "MISSING")
        print(f"  {name:8} {path} ({state})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
