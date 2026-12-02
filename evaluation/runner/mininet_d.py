"""Run the EVA D L24 event inside one persistent INF-05 Mininet lab.

This entry point validates the Mininet lifecycle and L24 event receipts. It is
deliberately reported as a lab event smoke, not as a completed EVA measurement:
the current main branch has no CTL-04 MetricSnapshot collector or integrated
Flow Manager application.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[2]
CATALOGUE = ROOT / "config" / "topology.json"


def run_l24_schedule(
    net,
    catalogue: dict,
    *,
    t0: float,
    duration_s: float = 300.0,
    event_start_s: float = 60.0,
    event_end_s: float = 120.0,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    transition: Callable = None,
) -> list[dict]:
    """Apply L24 down/up on the same live ``net`` at run-relative times."""
    if transition is None:
        from lab.link_events import set_l24_state

        transition = set_l24_state
    if not (0 <= event_start_s < event_end_s <= duration_s):
        raise ValueError("Require 0 <= event_start_s < event_end_s <= duration_s")

    events: list[dict] = []
    for target, state in ((event_start_s, "down"), (event_end_s, "up")):
        remaining = t0 + target - monotonic()
        if remaining > 0:
            sleep(remaining)
        receipt = transition(net, catalogue, state)
        events.append({
            "event": "l24_" + state,
            "t_run_s": round(monotonic() - t0, 6),
            "receipt": receipt,
        })

    remaining = t0 + duration_s - monotonic()
    if remaining > 0:
        sleep(remaining)
    return events


def verify_other_arcs(net, catalogue: dict) -> list[str]:
    """Verify every non-L24 link remains up and retains its egress profile."""
    from lab.link_events import matches_state, read_endpoint
    from lab.profiles import inspect_egress

    verified: list[str] = []
    for link in other_transit_links(catalogue):
        directions = {item["apply_at_egress"]: item for item in link["directions"]}
        for endpoint in link["endpoints"]:
            observed = read_endpoint(net, endpoint)
            if not matches_state(observed, True):
                raise RuntimeError(
                    f"Non-L24 link {link['link_id']} is not up at "
                    f"{endpoint['node']}/{endpoint['interface']}: {observed!r}"
                )
            direction = directions[endpoint["interface"]]
            inspect_egress(
                net[endpoint["node"]], endpoint["interface"], link["mtu_bytes"], direction,
            )
        verified.append(link["link_id"])
    return verified


def other_transit_links(catalogue: dict) -> list[dict]:
    """Return the switch-to-switch links kept active during the L24 event."""
    # Host attachment links are in the inventory too, but ovs-ofctl receipts
    # apply only to switch ports.
    return [
        link for link in catalogue["links"]
        if link.get("kind") == "transit" and link.get("link_id") != "L24"
    ]


def run_smoke(run_id: str, output: Path, duration_s: float = 300.0) -> Path:
    """Run real Mininet D link transitions and archive receipts and cleanup."""
    if os.geteuid() != 0:
        raise RuntimeError("Run this adapter in the Ubuntu lab VM with sudo /usr/bin/python3")
    from lab.runtime import active_lab

    catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    topology_hash = "sha256:" + hashlib.sha256(CATALOGUE.read_bytes()).hexdigest()[:16]
    result_dir = output / run_id
    result_dir.mkdir(parents=True, exist_ok=False)
    started_at = datetime.now(timezone.utc).isoformat()
    manifest = {
        "run_id": run_id,
        "status": "running",
        "kind": "mininet_l24_event_smoke",
        "config_hash": topology_hash,
        "repository_revision": _revision(),
        "host": platform.node(),
        "started_at_utc": started_at,
        "duration_s": duration_s,
        "event_s": [60, 120],
        "controller_metrics": "not_collected_by_this_smoke",
    }
    _write_json(result_dir / "manifest.json", manifest)
    try:
        with active_lab(catalogue, use_controller=False) as (net, inventory):
            t0 = time.monotonic()
            manifest["t0_monotonic_s"] = t0
            verified_links = verify_other_arcs(net, catalogue)
            inventory_record = {
                "run_id": run_id,
                "config_hash": topology_hash,
                "ok": True,
                "observed_at_monotonic_s": time.monotonic(),
                **inventory,
            }
            _write_json(result_dir / "inventory.json", inventory_record)

            from lab.link_events import set_l24_state

            def checked_transition(active_net, active_catalogue, state):
                receipt = set_l24_state(active_net, active_catalogue, state)
                receipt["other_links_verified_up"] = verify_other_arcs(active_net, active_catalogue)
                return receipt

            events = run_l24_schedule(
                net, catalogue, t0=t0, duration_s=duration_s,
                transition=checked_transition,
            )
            verified_after = verify_other_arcs(net, catalogue)
            if verified_after != verified_links:
                raise RuntimeError("Non-L24 link verification changed during the L24 event")
            _write_json(result_dir / "link-events.json", {"events": events})
            _write_json(result_dir / "other-links.json", {
                "verified_up_before_and_after": verified_links,
            })
            if [event["event"] for event in events] != ["l24_down", "l24_up"]:
                raise RuntimeError("Expected exactly one L24 down and one L24 up receipt")
            manifest["status"] = "lab_event_smoke_completed"
    except Exception as exc:
        manifest["status"] = "lab_event_smoke_failed"
        manifest["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        manifest["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        _write_json(result_dir / "manifest.json", manifest)
    return result_dir


def _revision() -> str | None:
    import subprocess

    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
            capture_output=True, text=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--results", type=Path, default=ROOT / "results" / "lab-smokes")
    parser.add_argument("--duration-s", type=float, default=300.0)
    args = parser.parse_args()
    path = run_smoke(args.run_id, args.results, args.duration_s)
    print(path)
    print("Status: lab_event_smoke_completed (not an EVA measurement; CTL-04 metrics absent)")


if __name__ == "__main__":
    main()
