"""CTL-02 · Turn OpenFlow counters into per-arc data rates and ``flow_bps``.

Source of bytes (one source per arc, so nothing is counted twice):

* ``data``  — ``tx_bytes``/``tx_packets`` of the *egress* port of the arc on its
  source switch (``apply_at_egress`` in the catalogue).  The ingress counter on
  the destination switch is never added.
* probes    — the controller knows every probe it injected with PacketOut on
  that port; their bytes and packets are subtracted so ``data_bps`` excludes
  probes.
* ``flow``  — byte counters of the service flow entries (h1<->h2) installed on
  the source switch with that egress port as output, each divided by the
  change of its own ``duration`` (not by the port interval).

Time base: the switch counters' own ``duration_sec``/``duration_nsec``, not the
reception time of the reply, so controller jitter does not distort the rate.
A counter that goes backwards, or a duration that restarts, means the port or
the entry was replaced: the delta is rejected, never clipped to zero.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterable, Mapping


@dataclass(frozen=True)
class PortSample:
    """One ``OFPPortStats`` entry, stamped with the controller monotonic time."""

    t_rx: float  # controller monotonic time when the reply was received
    tx_bytes: int
    tx_packets: int
    duration_s: float  # duration_sec + duration_nsec * 1e-9


@dataclass(frozen=True)
class FlowSample:
    """One ``OFPFlowStats`` entry relevant to an arc."""

    key: tuple  # stable identity of the entry: (table_id, priority, cookie, match items)
    byte_count: int
    packet_count: int
    duration_s: float


@dataclass(frozen=True)
class DataRate:
    """Result for one interval.  ``None`` values come with a reason flag."""

    data_bps: float | None
    data_pps: float | None
    mean_packet_bytes: float | None
    interval_s: float | None
    flags: tuple[str, ...]

    @property
    def valid(self) -> bool:
        return self.data_bps is not None


@dataclass(frozen=True)
class FlowRate:
    flow_bps: float | None
    flags: tuple[str, ...]


# Small tolerance for the duration comparison (OVS reports with ms granularity).
_DURATION_EPS = 1e-3


def port_rate(
    previous: PortSample | None,
    current: PortSample,
    probe_bytes: int = 0,
    probe_packets: int = 0,
) -> DataRate:
    """Rate between two samples of the same port, probes removed.

    ``probe_bytes``/``probe_packets`` are what the controller sent out of that
    port between the two samples (see :class:`ProbeLedger`).
    """

    if previous is None:
        return DataRate(None, None, None, None, ("no_baseline",))
    interval = current.duration_s - previous.duration_s
    if interval < -_DURATION_EPS or current.tx_bytes < previous.tx_bytes or current.tx_packets < previous.tx_packets:
        return DataRate(None, None, None, None, ("counter_replaced",))
    if interval <= _DURATION_EPS:
        return DataRate(None, None, None, None, ("no_new_sample",))

    d_bytes = current.tx_bytes - previous.tx_bytes - probe_bytes
    d_packets = current.tx_packets - previous.tx_packets - probe_packets
    flags: list[str] = []
    if d_bytes < 0 or d_packets < 0:
        # More probe bytes than transmitted bytes: probes were dropped before
        # leaving the port (queue, link down).  Keep the measurement honest.
        flags.append("probe_overhead_exceeds_tx")
        d_bytes, d_packets = max(d_bytes, 0), max(d_packets, 0)
    if d_packets == 0:
        flags.append("empty_window")
    mean = (d_bytes / d_packets) if d_packets else None
    return DataRate(
        data_bps=8.0 * d_bytes / interval,
        data_pps=d_packets / interval,
        mean_packet_bytes=mean,
        interval_s=interval,
        flags=tuple(flags),
    )


def flow_rate(
    previous: Mapping[tuple, FlowSample] | None,
    current: Mapping[tuple, FlowSample],
    interval_s: float | None,
) -> FlowRate:
    """Service throughput on an arc from its service flow entries.

    Each entry's rate is computed over **its own** interval, the change of its
    ``duration`` on the switch, then the rates are summed.  The flow-stats reply
    does not arrive at the same moment as the port-stats reply, so dividing the
    flow bytes by the port interval (``interval_s``) made ``flow_bps`` drift from
    0.76x to 1.35x of ``data_bps`` on the lab (RSK-04 review).  ``interval_s``
    is only used to recognise an entry created since the previous sample.

    * no service entry on this arc in both samples -> 0 bit/s (the service is
      on the other branch; this is a real, valid zero);
    * an entry that appeared since the previous sample (``duration <=
      interval``) contributes ``bytes / interval``: all its bytes fall in this
      window, and its own lifetime is too short to divide by reliably;
    * a rule re-added with the same match (new generation cookie) keeps its
      byte counter in OVS but restarts its age: only the byte difference is
      counted, over the window (``flow_entry_readded``);
    * an entry whose counter went backwards while it is old, or that appeared
      without being new, makes the value unknown (``None``).
    """

    if previous is None or interval_s is None or interval_s <= 0:
        return FlowRate(None, ("no_baseline",))
    rate_bps = 0.0
    flags: list[str] = []
    for key, cur in current.items():
        prev = previous.get(key)
        if prev is None:
            if cur.duration_s <= interval_s + _DURATION_EPS:
                # All its bytes arrived inside this window: average them over
                # the window, like data_bps.  Dividing by the entry's own (very
                # short) lifetime gave 100+ Mbit/s spikes for 5 Mbit/s at each
                # route change on the lab (INT-02 run B1-Q-D-r01).
                rate_bps += 8.0 * cur.byte_count / interval_s
                flags.append("flow_entry_new")
                continue
            return FlowRate(None, ("flow_entry_unbaselined",))
        if cur.byte_count < prev.byte_count:
            # Counters restarted: a really new rule with the same match.
            if cur.duration_s <= interval_s + _DURATION_EPS:
                rate_bps += 8.0 * cur.byte_count / interval_s
                flags.append("flow_entry_new")
                continue
            return FlowRate(None, ("flow_counter_replaced",))
        if cur.duration_s + _DURATION_EPS < prev.duration_s:
            # Rule re-added (new generation cookie): OVS kept the byte counter
            # but restarted its age.  Count only the difference, over the window.
            rate_bps += 8.0 * (cur.byte_count - prev.byte_count) / interval_s
            flags.append("flow_entry_readded")
            continue
        entry_interval = cur.duration_s - prev.duration_s
        if entry_interval <= _DURATION_EPS:
            return FlowRate(None, ("flow_no_new_sample",))
        rate_bps += 8.0 * (cur.byte_count - prev.byte_count) / entry_interval
    if set(previous) - set(current):
        flags.append("flow_entry_removed")
    if not current and not previous:
        flags.append("service_not_on_arc")
    return FlowRate(rate_bps, tuple(sorted(set(flags))))


def is_service_flow(service_ips: tuple[str, str]) -> Callable[[Mapping[str, object]], bool]:
    """Default classifier: an IPv4 entry between the two service hosts.

    The classification uses the match only, so it does not depend on the cookie
    encoding that FM-03 has not fixed yet.  Probes (eth_type 0x88b5) and the
    fixed h3<->h4 traffic are therefore never part of ``flow_bps``.
    """

    pair = set(service_ips)

    def _check(match: Mapping[str, object]) -> bool:
        src, dst = match.get("ipv4_src"), match.get("ipv4_dst")
        return src in pair and dst in pair and src != dst

    return _check


@dataclass
class ProbeLedger:
    """Probe bytes injected per (dpid, port) at controller time, for subtraction."""

    _entries: dict[tuple[int, int], list[tuple[float, int]]] = field(default_factory=dict)

    def record(self, dpid: int, port: int, t: float, size: int) -> None:
        self._entries.setdefault((dpid, port), []).append((t, size))

    def between(self, dpid: int, port: int, t_from: float, t_to: float) -> tuple[int, int]:
        """(bytes, packets) sent in ``(t_from, t_to]``."""

        items = [s for (t, s) in self._entries.get((dpid, port), ()) if t_from < t <= t_to]
        return sum(items), len(items)

    def forget_before(self, t: float) -> None:
        for key, items in self._entries.items():
            self._entries[key] = [(ti, s) for (ti, s) in items if ti >= t]


def entries_for_arc(
    flows: Iterable[tuple[Mapping[str, object], int | None, FlowSample]],
    out_port: int,
    classifier: Callable[[Mapping[str, object]], bool],
) -> dict[tuple, FlowSample]:
    """Keep the service entries that output to ``out_port``.

    ``flows`` yields ``(match, output_port, sample)`` for one switch.
    """

    return {sample.key: sample for match, port, sample in flows if port == out_port and classifier(match)}


def arc_flow_baseline(
    switch_previous: Mapping[tuple, FlowSample] | None,
    arc_previous_keys: set,
    current_arc: Mapping[tuple, FlowSample],
) -> dict[tuple, FlowSample] | None:
    """Previous samples to compare an arc's current service entries with.

    They come from the **switch's** previous reply, whatever the output port:
    when the route changes, the Flow Manager re-adds the same rule (same match)
    with another output port and OVS keeps its byte counter.  Looking only at
    the arc's own previous entries made that rule look new and counted every
    byte since the start of the run (INT-02 lab run: 145 to 736 Mbit/s spikes).
    Entries that left the arc are kept so ``flow_entry_removed`` is still set.
    """

    if switch_previous is None:
        return None
    keys = set(current_arc) | set(arc_previous_keys)
    return {key: switch_previous[key] for key in keys if key in switch_previous}

