"""Launch, inspect and verify cleanup of the project lab."""

import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys

from lab.link_events import set_l24_state
from lab.runtime import active_lab, verify_clean
from lab.topology import CATALOGUE


def terminate(signum, _frame):
    raise SystemExit(128 + signum)


def emit(value):
    print(json.dumps(value, indent=2), flush=True)


def reproduce(catalogue):
    runs = []
    for _ in range(2):
        with active_lab(catalogue) as (_, inventory):
            runs.append(inventory)
    if runs[0] != runs[1]:
        raise RuntimeError("Two clean runs produced different inventories")
    fingerprint = hashlib.sha256(json.dumps(runs[0], sort_keys=True).encode()).hexdigest()
    return {
        "runs": len(runs),
        "hosts": len(runs[0]["hosts"]),
        "switches": len(runs[0]["switches"]),
        "links": len(runs[0]["links"]),
        "egress_profiles": len(runs[0]["egress_profiles"]),
        "identical_inventories": True,
        "inventory_sha256": fingerprint,
        "cleanup_verified_after_each_run": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    shell = sub.add_parser("run", help="launch the lab and open the Mininet terminal")
    shell.add_argument("--controller", action="store_true", help="connect to the controller configured in the catalogue")
    sub.add_parser("check", help="launch, print the observed inventory and shut down")
    sub.add_parser("fault", help="exercise L24 down and up and print the receipts")
    sub.add_parser("reproduce", help="compare two clean runs and verify cleanup")
    sub.add_parser("verify-clean", help="check for project bridges, interfaces and node shells")
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("run inside the project VM with sudo /usr/bin/python3 -m lab")

    from mininet.cli import CLI
    from mininet.log import setLogLevel

    setLogLevel("error")
    signal.signal(signal.SIGTERM, terminate)
    try:
        catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
        if args.action == "verify-clean":
            verify_clean(catalogue)
            emit({"clean": True})
        elif args.action == "reproduce":
            emit(reproduce(catalogue))
        else:
            with active_lab(catalogue, use_controller=getattr(args, "controller", False)) as (net, inventory):
                if args.action == "fault":
                    inventory["link_events"] = [
                        set_l24_state(net, catalogue, state) for state in ("down", "up")
                    ]
                if args.action == "run":
                    emit(inventory)
                    setLogLevel("output")
                    CLI(net)
            if args.action != "run":
                emit(inventory)
    except (OSError, KeyError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        details = getattr(error, "stderr", "")
        print(f"Laboratory: {error}{': ' + details.strip() if details else ''}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
