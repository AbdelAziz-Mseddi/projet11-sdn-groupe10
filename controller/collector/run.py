"""Start the collector with OS-Ken (os-ken >= 5 no longer ships ``osken-manager``).

Usage, from the repository root, in the lab VM:

    python -m controller.collector.run [--port 6653] [--extra-app module ...]

``--extra-app`` lets FM-05 start other modules in the same process.
"""

from __future__ import annotations

import argparse
import logging

from os_ken import cfg
from os_ken.base.app_manager import AppManager


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1", help="OpenFlow listen address (catalogue: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=6653, help="OpenFlow listen port (catalogue: 6653)")
    parser.add_argument("--extra-app", action="append", default=[], help="other OS-Ken app module to load")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    cfg.CONF(args=[], project="os_ken")
    cfg.CONF.set_override("ofp_listen_host", args.host)
    cfg.CONF.set_override("ofp_tcp_listen_port", args.port)
    AppManager.run_apps(["controller.collector.app", *args.extra_app])


if __name__ == "__main__":
    main()
