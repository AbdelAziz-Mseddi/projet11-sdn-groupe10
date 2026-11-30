"""CTL-03 · Per-arc active probes: format, sequence numbers, corrected delay, loss.

Cycle of one probe on arc ``src>dst``:

1. the controller sends a PacketOut on ``src`` out of the arc egress port
   (time ``t_send``, controller monotonic clock);
2. the frame crosses the link (and its tc profile) and enters ``dst`` on the
   arc ingress port, where a probe rule (priority 300, eth_type 0x88b5,
   in_port = arc ingress) sends it to the controller;
3. the PacketIn arrives at ``t_recv``.

``t_recv - t_send`` contains the two controller<->switch legs.  They are
estimated with OpenFlow echo round trips: one-way delay
``= (t_recv - t_send) - rtt_echo(src)/2 - rtt_echo(dst)/2 - offset``.
``offset`` is a per-arc residual found during calibration (default 0).

Every arc is probed, including the branch the service does not use, so the
routing can compare both branches.  Probe frames are never classified as
service traffic and are removed from ``data_bps`` (see counters.py).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import statistics
import struct
from typing import Iterable

PROBE_ETH_TYPE = 0x88B5  # IEEE 802 local experimental ethertype
PROBE_PRIORITY = 300  # same value as flow_manager.rules.PROBE_PRIORITY
PROBE_MAGIC = b"P11P"
PROBE_VERSION = 1
PROBE_SRC_MAC = "02:00:00:00:11:fe"  # locally administered, not a host MAC
PROBE_DST_MAC = "02:00:00:00:11:ff"
PROBE_FRAME_BYTES = 64  # padded Ethernet frame (without FCS)

# magic(4) version(1) arc_index(1) nonce(4) seq(4)
_PAYLOAD = struct.Struct("!4sBBII")


class ProbeFormatError(ValueError):
    pass


def encode_payload(arc_index: int, nonce: int, seq: int) -> bytes:
    body = _PAYLOAD.pack(PROBE_MAGIC, PROBE_VERSION, arc_index, nonce & 0xFFFFFFFF, seq & 0xFFFFFFFF)
    return body + b"\x00" * (PROBE_FRAME_BYTES - 14 - len(body))


def decode_payload(payload: bytes) -> tuple[int, int, int]:
    """Return ``(arc_index, nonce, seq)`` or raise ProbeFormatError."""

    if len(payload) < _PAYLOAD.size:
        raise ProbeFormatError("probe payload too short")
    magic, version, arc_index, nonce, seq = _PAYLOAD.unpack_from(payload)
    if magic != PROBE_MAGIC or version != PROBE_VERSION:
        raise ProbeFormatError("not a Projet 11 probe")
    return arc_index, nonce, seq


@dataclass
class EchoTracker:
    """OpenFlow echo RTT per switch: minimum of the last ``keep`` samples.

    The minimum is the leg least delayed by the switch's own work (stats
    replies, flow mods).  A median over-estimates the controller legs and makes
    the corrected one-way delay too small (observed: about -2 ms on the lab).
    """

    keep: int = 8
    max_age_s: float = 6.0
    _pending: dict[tuple[int, int], float] = field(default_factory=dict)
    _rtts: dict[int, deque] = field(default_factory=dict)

    def sent(self, dpid: int, token: int, t: float) -> None:
        self._pending[(dpid, token)] = t

    def received(self, dpid: int, token: int, t: float) -> float | None:
        t_sent = self._pending.pop((dpid, token), None)
        if t_sent is None:
            return None
        rtt = t - t_sent
        self._rtts.setdefault(dpid, deque(maxlen=self.keep)).append((t, rtt))
        return rtt

    def rtt(self, dpid: int, now: float) -> float | None:
        values = [r for (t, r) in self._rtts.get(dpid, ()) if now - t <= self.max_age_s]
        return min(values) if values else None


@dataclass(frozen=True)
class ProbeWindow:
    """Probe result for one arc and one window."""

    delay_ms: float | None
    loss_ratio: float | None
    sent_due: int
    received: int
    flags: tuple[str, ...]


@dataclass
class ProbeTracker:
    """Sequence numbers, matching of PacketIn with PacketOut and window summary.

    A probe is *due* in a window when it was sent at least ``timeout_s`` before
    the window end: a probe still in flight is neither counted as lost nor as
    received.  Duplicates and probes from another run (nonce) are ignored.
    """

    arc_ids: tuple[str, ...]
    nonce: int
    timeout_s: float = 1.0
    offsets_ms: dict[str, float] = field(default_factory=dict)
    _next_seq: dict[str, int] = field(default_factory=dict)
    _sent: dict[tuple[str, int], float] = field(default_factory=dict)
    _recv: dict[tuple[str, int], tuple[float, float | None]] = field(default_factory=dict)
    ignored: int = 0

    def next_probe(self, arc_id: str, t_send: float) -> tuple[int, bytes]:
        seq = self._next_seq.get(arc_id, 0)
        self._next_seq[arc_id] = seq + 1
        self._sent[(arc_id, seq)] = t_send
        return seq, encode_payload(self.arc_ids.index(arc_id), self.nonce, seq)

    def on_packet_in(self, payload: bytes, t_recv: float, rtt_src: float | None, rtt_dst: float | None) -> str | None:
        """Record a received probe; return its arc_id, or None if ignored."""

        try:
            index, nonce, seq = decode_payload(payload)
        except ProbeFormatError:
            self.ignored += 1
            return None
        if nonce != (self.nonce & 0xFFFFFFFF) or index >= len(self.arc_ids):
            self.ignored += 1
            return None
        arc_id = self.arc_ids[index]
        key = (arc_id, seq)
        t_send = self._sent.get(key)
        if t_send is None or key in self._recv:
            self.ignored += 1
            return None
        delay = None
        if rtt_src is not None and rtt_dst is not None:
            raw_ms = 1000.0 * ((t_recv - t_send) - rtt_src / 2.0 - rtt_dst / 2.0)
            delay = max(raw_ms - self.offsets_ms.get(arc_id, 0.0), 0.0)
        self._recv[key] = (t_recv, delay)
        return arc_id

    def window(self, arc_id: str, t_start: float, t_end: float) -> ProbeWindow:
        """Summary for probes *sent* in ``(t_start - timeout, t_end - timeout]``."""

        lo, hi = t_start - self.timeout_s, t_end - self.timeout_s
        due = [seq for (a, seq), t in self._sent.items() if a == arc_id and lo < t <= hi]
        # A probe received after its timeout counts as lost (late = unusable).
        on_time = [
            d
            for s in due
            if (arc_id, s) in self._recv and self._recv[(arc_id, s)][0] - self._sent[(arc_id, s)] <= self.timeout_s
            for d in [self._recv[(arc_id, s)][1]]
        ]
        flags: list[str] = []
        if not due:
            return ProbeWindow(None, None, 0, 0, ("no_probe_due",))
        loss = 1.0 - len(on_time) / len(due)
        delays = [d for d in on_time if d is not None]
        if not on_time:
            flags.append("probes_all_lost")
        elif not delays:
            flags.append("echo_missing")
        delay = statistics.median(delays) if delays else None
        return ProbeWindow(delay, loss, len(due), len(on_time), tuple(flags))

    def forget_before(self, t: float) -> None:
        old = [k for k, ts in self._sent.items() if ts < t]
        for k in old:
            self._sent.pop(k, None)
            self._recv.pop(k, None)


def calibration_report(samples: Iterable[tuple[str, float]], profile_ms: dict[str, float]) -> dict[str, dict]:
    """Compare measured one-way delays with the tc profiles (CTL-03 evidence).

    ``samples`` yields ``(arc_id, delay_ms)`` measured with ``offsets_ms`` = 0
    on an idle network.  The returned ``bias_ms`` can be stored as the residual
    offset; it is reported, never applied silently.
    """

    by_arc: dict[str, list[float]] = {}
    for arc_id, delay in samples:
        by_arc.setdefault(arc_id, []).append(delay)
    report = {}
    for arc_id, expected in sorted(profile_ms.items()):
        values = by_arc.get(arc_id, [])
        if not values:
            report[arc_id] = {"expected_ms": expected, "n": 0, "median_ms": None, "bias_ms": None}
            continue
        med = statistics.median(values)
        report[arc_id] = {
            "expected_ms": expected,
            "n": len(values),
            "median_ms": round(med, 3),
            "p95_ms": round(sorted(values)[int(0.95 * (len(values) - 1))], 3),
            "bias_ms": round(med - expected, 3),
        }
    return report
