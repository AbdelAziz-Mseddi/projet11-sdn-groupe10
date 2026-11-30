"""Launch the complete FM-05 controller in one OS-Ken process.

Example in the lab VM::

    python -m controller.run --strategy Q --run-id demo-001
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path

from controller.risk.strategy import STRATEGIES


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--strategy", choices=sorted(STRATEGIES), default="Q")
    parser.add_argument("--run-id", help="shared non-empty identifier for one controller run")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=6653)
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--iforest-model", type=Path, help="trusted, trained Isolation Forest artifact")
    args = parser.parse_args(argv)
    model = args.iforest_model
    if model is None and os.environ.get("P11_IFOREST_MODEL"):
        model = Path(os.environ["P11_IFOREST_MODEL"])
    if model is not None and not model.is_file():
        parser.error(f"Isolation Forest artifact does not exist: {model}")
    if STRATEGIES[args.strategy].detector == "iforest" and model is None:
        parser.error("RDML30 requires --iforest-model or P11_IFOREST_MODEL")
    if model is not None:
        os.environ["P11_IFOREST_MODEL"] = str(model.resolve())

    run_id = args.run_id or os.environ.get("P11_RUN_ID")
    if not run_id:
        run_id = "run-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    os.environ["P11_RUN_ID"] = run_id
    os.environ["P11_STRATEGY"] = args.strategy
    collector_argv = [
        "--host", args.host,
        "--port", str(args.port),
        "--extra-app", "controller.flow_manager.app",
        "--extra-app", "controller.integration_app",
    ]
    if args.verbose:
        collector_argv.append("--verbose")
    # Keep --help and parser tests usable on developer machines that do not
    # have OS-Ken.  The actual import is required only when starting the VM
    # controller.
    from controller.collector.run import main as collector_main

    collector_main(collector_argv)


if __name__ == "__main__":
    main()
