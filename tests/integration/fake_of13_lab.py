"""SYNTHETIC lab: four fake OpenFlow 1.3 switches built from config/topology.json.

Purpose: exercise the real OS-Ken collector (handshake, port descriptions,
stats, probes, port status) without Mininet/OVS.  It is NOT a network
measurement: results produced with it must never be presented as lab results.

Each fake switch:
* answers HELLO, FEATURES, ECHO, PORT_DESC, PORT_STATS and FLOW_STATS (empty);
* forwards a probe PacketOut to the peer switch of the link after the profile
  delay, where it is returned as a PACKET_IN (when the link is up);
* counts synthetic traffic on every transit egress port (``--rate-bps``).

``cut(link_id)`` / ``restore(link_id)`` emit PORT_STATUS on both ends, like
INF-04 is expected to do on the real lab.
"""

from __future__ import annotations

import json
from pathlib import Path
import socket
import struct
import threading
import time

OFP_VERSION = 0x04
HDR = struct.Struct("!BBHI")
OFPT_HELLO, OFPT_ECHO_REQUEST, OFPT_ECHO_REPLY = 0, 2, 3
OFPT_FEATURES_REQUEST, OFPT_FEATURES_REPLY = 5, 6
OFPT_PACKET_IN, OFPT_PORT_STATUS, OFPT_PACKET_OUT = 10, 12, 13
OFPT_MULTIPART_REQUEST, OFPT_MULTIPART_REPLY = 18, 19
OFPT_BARRIER_REQUEST, OFPT_BARRIER_REPLY = 20, 21
OFPMP_FLOW, OFPMP_PORT_STATS, OFPMP_PORT_DESC = 1, 4, 13
OFPPS_LINK_DOWN = 1
OFPPR_MODIFY = 2


class FakeSwitch:
    def __init__(self, lab: "FakeLab", name: str, dpid: int, ports: dict[int, str]):
        self.lab, self.name, self.dpid, self.ports = lab, name, dpid, ports
        self.down: set[int] = set()
        self.tx = {p: [0, 0] for p in ports}  # bytes, packets
        self.t_start = time.monotonic()
        self.sock: socket.socket | None = None
        self.lock = threading.Lock()
        self.flow_mods = 0
        self.frozen = False

    # -- wire helpers --------------------------------------------------------
    def send(self, msg_type: int, body: bytes, xid: int = 0) -> None:
        data = HDR.pack(OFP_VERSION, msg_type, HDR.size + len(body), xid) + body
        with self.lock:
            if self.sock is not None:
                self.sock.sendall(data)

    def _port_struct(self, port_no: int) -> bytes:
        name = self.ports[port_no].encode()[:15].ljust(16, b"\x00")
        hw = bytes([0x02, 0, 0, 0, self.dpid & 0xFF, port_no & 0xFF])
        state = OFPPS_LINK_DOWN if port_no in self.down else 0
        return struct.pack("!I4x6s2x16sIIIIIIII", port_no, hw, name, 0, state, 0, 0, 0, 0, 10_000, 10_000)

    def _duration(self) -> tuple[int, int]:
        d = time.monotonic() - self.t_start
        return int(d), int((d % 1) * 1e9)

    # -- main loop -----------------------------------------------------------
    def run(self, host: str, port: int) -> None:
        self.sock = socket.create_connection((host, port))
        self.send(OFPT_HELLO, b"")
        buf = b""
        while True:
            try:
                chunk = self.sock.recv(65536)
            except OSError:
                return
            if not chunk:
                return
            buf += chunk
            while len(buf) >= HDR.size:
                _, msg_type, length, xid = HDR.unpack_from(buf)
                if len(buf) < length:
                    break
                body, buf = buf[HDR.size:length], buf[length:]
                self.handle(msg_type, xid, body)

    def handle(self, msg_type: int, xid: int, body: bytes) -> None:
        if msg_type == OFPT_ECHO_REQUEST:
            self.send(OFPT_ECHO_REPLY, body, xid)
        elif msg_type == OFPT_FEATURES_REQUEST:
            self.send(OFPT_FEATURES_REPLY, struct.pack("!QIBB2xII", self.dpid, 0, 1, 0, 0, 0), xid)
        elif msg_type == OFPT_BARRIER_REQUEST:
            self.send(OFPT_BARRIER_REPLY, b"", xid)
        elif msg_type == 14:  # FLOW_MOD (probe rules)
            self.flow_mods += 1
        elif msg_type == OFPT_MULTIPART_REQUEST:
            if self.frozen:
                return
            mp_type = struct.unpack_from("!H", body)[0]
            if mp_type == OFPMP_PORT_DESC:
                payload = b"".join(self._port_struct(p) for p in sorted(self.ports))
            elif mp_type == OFPMP_PORT_STATS:
                self.lab.tick_traffic()
                sec, nsec = self._duration()
                payload = b""
                for p in sorted(self.ports):
                    tx_bytes, tx_packets = self.tx[p]
                    payload += struct.pack("!I4x" + "Q" * 12 + "II", p, 0, tx_packets, 0, tx_bytes,
                                           0, 0, 0, 0, 0, 0, 0, 0, sec, nsec)
            elif mp_type == OFPMP_FLOW:
                payload = b""
            else:
                return
            self.send(OFPT_MULTIPART_REPLY, struct.pack("!HH4x", mp_type, 0) + payload, xid)
        elif msg_type == OFPT_PACKET_OUT:
            _, _, actions_len = struct.unpack_from("!IIH", body)
            actions = body[16:16 + actions_len]
            data = body[16 + actions_len:]
            out_port = struct.unpack_from("!HHI", actions)[2]
            with self.lab.lock:
                if out_port in self.tx:
                    self.tx[out_port][0] += len(data)
                    self.tx[out_port][1] += 1
            self.lab.forward(self, out_port, data)

    def packet_in(self, in_port: int, data: bytes) -> None:
        # ofp_match (OXM, length 12: header + in_port TLV) padded to 16 bytes
        match = struct.pack("!HHII", 1, 12, 0x80000004, in_port) + b"\x00" * 4
        body = struct.pack("!IHBBQ", 0xFFFFFFFF, len(data), 1, 0, 0) + match + b"\x00\x00" + data
        self.send(OFPT_PACKET_IN, body)

    def port_status(self, port_no: int) -> None:
        self.send(OFPT_PORT_STATUS, struct.pack("!B7x", OFPPR_MODIFY) + self._port_struct(port_no))


class FakeLab:
    def __init__(self, topology_path: str | Path, rate_bps: float = 2_000_000, time_scale_delay: bool = True):
        topo = json.loads(Path(topology_path).read_text(encoding="utf-8"))
        self.lock = threading.Lock()
        self.rate_bps = rate_bps
        self.peers: dict[tuple[str, int], tuple[str, int, float, str]] = {}
        ports: dict[str, dict[int, str]] = {s["id"]: {} for s in topo["switches"]}
        for link in topo["links"]:
            eps = link["endpoints"]
            for ep in eps:
                if ep["node"] in ports:
                    ports[ep["node"]][ep["port"]] = ep["interface"]
            if link["kind"] != "transit":
                continue
            for d in link["directions"]:
                src_ep = next(e for e in eps if e["node"] == d["source"])
                dst_ep = next(e for e in eps if e["node"] == d["destination"])
                self.peers[(d["source"], src_ep["port"])] = (d["destination"], dst_ep["port"], d["delay_ms"] / 1000.0, link["link_id"])
        self.switches = {s["id"]: FakeSwitch(self, s["id"], int(s["dpid"], 16), ports[s["id"]]) for s in topo["switches"]}
        self._last_tick = time.monotonic()

    def start(self, host: str = "127.0.0.1", port: int = 6653) -> None:
        for sw in self.switches.values():
            threading.Thread(target=sw.run, args=(host, port), daemon=True).start()

    def tick_traffic(self) -> None:
        """Add synthetic data bytes on every up transit egress port."""

        with self.lock:
            now = time.monotonic()
            dt, self._last_tick = now - self._last_tick, now
            for (name, port), (_, _, _, link_id) in self.peers.items():
                sw = self.switches[name]
                if port in sw.down:
                    continue
                n_bytes = int(self.rate_bps * dt / 8)
                sw.tx[port][0] += n_bytes
                sw.tx[port][1] += n_bytes // 1000

    def forward(self, sw: FakeSwitch, out_port: int, data: bytes) -> None:
        peer = self.peers.get((sw.name, out_port))
        if peer is None or out_port in sw.down:
            return
        dst_name, dst_port, delay, _ = peer
        dst = self.switches[dst_name]
        if dst_port in dst.down:
            return
        threading.Timer(delay, dst.packet_in, args=(dst_port, data)).start()

    def _ends(self, link_id: str):
        return [(name, port) for (name, port), (_, _, _, lid) in self.peers.items() if lid == link_id]

    def cut(self, link_id: str) -> None:
        for name, port in self._ends(link_id):
            self.switches[name].down.add(port)
            self.switches[name].port_status(port)

    def freeze(self) -> None:
        """Simulate a failing collection: switches stay connected but stop answering stats."""

        for sw in self.switches.values():
            sw.frozen = True

    def restore(self, link_id: str) -> None:
        for name, port in self._ends(link_id):
            self.switches[name].down.discard(port)
            self.switches[name].port_status(port)
