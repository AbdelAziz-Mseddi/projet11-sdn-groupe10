"""Traffic schedules from the collective design, scoped to Mininet hosts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import socket
import time

TRAFFIC = {"B": (6_000_000, 1200), "F6": (6_000_000, 128), "F12": (12_000_000, 128), "I": (12_000_000, 128)}
PROFILES = frozenset(("N", "D", *TRAFFIC))
PORT = 5202
MAX_PACING_BACKLOG_S = 0.001


def intervals(profile: str, first: float, last: float) -> list[tuple[float, float]]:
    if profile not in TRAFFIC:
        return []
    if profile == "I":
        if last - first != 60:
            raise ValueError("profile I requires a 60-second event")
        return [(first + offset, first + offset + 10) for offset in (0, 20, 40)]
    return [(first, last)]


def _send(address: str, profile: str, t0: float, schedule: list, receipt: Path) -> None:
    bitrate, size = TRAFFIC[profile]
    payload = bytes(size)
    period = size * 8 / bitrate
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, receipt.open("x", encoding="utf-8") as stream:
        for start, end in schedule:
            deadline = t0 + end
            due = max(time.monotonic(), t0 + start)
            first = last = None
            sent = 0
            while due < deadline:
                now = time.monotonic()
                if due > now:
                    time.sleep(due - now)
                    now = time.monotonic()
                if now >= deadline:
                    break
                sock.sendto(payload, (address, PORT))
                first = now if first is None else first
                last = now
                sent += 1
                # Recover short scheduler delays without accumulating more
                # than one millisecond of packets after a long interruption.
                due = max(due + period, now - MAX_PACING_BACKLOG_S)
            if not sent:
                raise RuntimeError(f"no datagram sent in scheduled interval {start}–{end}")
            stream.write(json.dumps({
                "profile": profile, "t_start_s": first - t0, "t_end_s": last - t0,
                "sent_packets": sent, "payload_bytes": size, "target_bps": bitrate,
            }) + "\n")
            stream.flush()


def _receive(address: str, ready: Path) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((address, PORT))
        ready.touch()
        while True:
            sock.recvfrom(2048)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    receive = commands.add_parser("receive")
    receive.add_argument("address")
    receive.add_argument("ready", type=Path)
    send = commands.add_parser("send")
    send.add_argument("address")
    send.add_argument("profile", choices=TRAFFIC)
    send.add_argument("t0", type=float)
    send.add_argument("start", type=float)
    send.add_argument("end", type=float)
    send.add_argument("receipt", type=Path)
    args = parser.parse_args()
    if args.command == "receive":
        _receive(args.address, args.ready)
    else:
        _send(args.address, args.profile, args.t0, intervals(args.profile, args.start, args.end), args.receipt)


if __name__ == "__main__":
    main()
