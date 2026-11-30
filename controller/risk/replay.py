"""RSK-04 · Replay recorded MetricSnapshot / AnomalySnapshot files through the
QoS cost and the risk memory, and check the outputs against the contracts.

    python -m controller.risk.replay --metrics metrics.jsonl \
        --anomalies anomalies.jsonl --strategy RD30 --out risk-qos.jsonl

Both inputs are JSON Lines (one record per line), as written by the collector
(``P11_METRICS_OUT``) and by the detector.  The run_id and config_hash are read
from the first metric record.  The summary printed at the end is the proof to
attach to the PR / Sheet: number of records, contract errors, rejections,
stale or incomplete arcs and schema validation of every published record.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Iterable

from controller.qos.catalog import DEFAULT_TOPOLOGY

from .contracts import ContractError
from .service import RiskQosService

ROOT = Path(__file__).resolve().parents[2]


def read_jsonl(path: str | Path) -> list[dict]:
    records = []
    with open(path, encoding="utf-8") as fh:
        for number, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise SystemExit(f"{path}:{number}: invalid JSON ({exc})") from exc
    return records


def _validator(schema_name: str):
    try:
        from jsonschema import Draft202012Validator
    except ImportError:  # runtime controller without dev dependencies
        return None
    schema = json.loads((ROOT / "contracts" / schema_name).read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def replay(
    metrics: Iterable[dict],
    anomalies: Iterable[dict],
    *,
    strategy: str = "RD30",
    topology: str | Path = DEFAULT_TOPOLOGY,
    cycle_s: float = 2.0,
) -> tuple[list[dict], dict]:
    metrics, anomalies = list(metrics), list(anomalies)
    if not metrics and not anomalies:
        raise ValueError("nothing to replay")
    first = (metrics or anomalies)[0]
    service = RiskQosService(
        strategy, run_id=first["run_id"], config_hash=first["config_hash"],
        topology_path=topology, cycle_s=cycle_s,
    )
    # Metrics before anomalies at equal time: the detector consumes the same window.
    events = sorted(
        [(float(r["t_monotonic_s"]), 0, i, r) for i, r in enumerate(metrics)]
        + [(float(r["t_monotonic_s"]), 1, i, r) for i, r in enumerate(anomalies)],
        key=lambda e: (e[0], e[1], e[2]),
    )
    errors: list[str] = []
    out: list[dict] = []
    next_tick = None
    stale_ticks = incomplete_ticks = ticks = 0

    def do_tick(now: float) -> None:
        nonlocal stale_ticks, incomplete_ticks, ticks
        view = service.tick(now)
        ticks += 1
        stale_ticks += bool(view.risk.stale_arcs())
        incomplete_ticks += bool(view.incomplete_arcs())
        weights = view.weights()
        for record in view.records():
            out.append(record)
        out.append({"kind": "weights", "t_monotonic_s": now, "lambda": service.strategy.lam, "w": weights,
                    "incomplete": view.incomplete_arcs(), "down": view.down_arcs()})

    for t, kind, _, record in events:
        if next_tick is None:
            next_tick = t
        while t > next_tick + 1e-9:
            do_tick(next_tick)
            next_tick += cycle_s
        try:
            if kind == 0:
                service.on_metric(record, t)
            else:
                service.on_anomaly(record, t)
        except ContractError as exc:
            errors.append(f"t={t}: {exc}")
    do_tick(next_tick if next_tick is not None else 0.0)

    risk_validator = _validator("RiskSnapshot.schema.json")
    schema_errors = 0
    if risk_validator is not None:
        for record in out:
            if "entity_type" in record:
                schema_errors += sum(1 for _ in risk_validator.iter_errors(record))
    summary = {
        "run_id": service.run_id,
        "config_hash": service.config_hash,
        "strategy": service.strategy.name,
        "metrics_in": len(metrics),
        "anomalies_in": len(anomalies),
        "active_anomalies_used": len(anomalies) - service.observations_ignored,
        "observation_anomalies_ignored": service.observations_ignored,
        "contract_errors": errors,
        "metric_rejections": [r.__dict__ for r in service.metric_rejections],
        "risk_rejections": [r.__dict__ for r in service.memory.rejections],
        "ticks": ticks,
        "ticks_with_stale_risk": stale_ticks,
        "ticks_with_incomplete_arcs": incomplete_ticks,
        "risk_snapshots_schema_checked": risk_validator is not None,
        "risk_snapshot_schema_errors": schema_errors,
        "frozen_cycles": {e: s.frozen_cycles for e, s in service.memory.states.items()},
        "final_link_risk": {e: s.risk for e, s in service.memory.states.items()},
    }
    return out, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--metrics", required=True, help="MetricSnapshot JSON Lines")
    parser.add_argument("--anomalies", help="AnomalySnapshot JSON Lines (optional for Q)")
    parser.add_argument("--strategy", default="RD30")
    parser.add_argument("--topology", default=str(DEFAULT_TOPOLOGY))
    parser.add_argument("--out", help="write the published records as JSON Lines")
    args = parser.parse_args(argv)
    metrics = read_jsonl(args.metrics)
    anomalies = read_jsonl(args.anomalies) if args.anomalies else []
    out, summary = replay(metrics, anomalies, strategy=args.strategy, topology=args.topology)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            for record in out:
                fh.write(json.dumps(record, separators=(",", ":")) + "\n")
    json.dump(summary, sys.stdout, indent=2, ensure_ascii=False)
    print()
    return 1 if summary["contract_errors"] or summary["risk_snapshot_schema_errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
