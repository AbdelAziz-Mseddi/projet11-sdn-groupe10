"""Apply and verify the traffic profile on each lab link's egress."""

import json
from ipaddress import IPv4Interface

OFFLOADS = {
    "gro": "generic-receive-offload",
    "gso": "generic-segmentation-offload",
    "tso": "tcp-segmentation-offload",
}


def node_command(node, *args):
    stdout, stderr, code = node.pexec(list(args))
    if code:
        raise RuntimeError(f"{node.name}: {' '.join(args)}: {stderr.strip()}")
    return stdout.strip()


def configure_egress(node, device, mtu, direction):
    if direction["jitter_ms"] or direction["loss_percent"]:
        raise ValueError(f"{direction['arc_id']}: the nominal profile requires zero jitter and loss")
    node_command(node, "ip", "link", "set", "dev", device, "mtu", str(mtu))
    for feature in OFFLOADS:
        node_command(node, "ethtool", "-K", device, feature, "off")

    options = ["limit", str(direction["queue_limit_packets"])]
    if direction["delay_ms"]:
        options += ["delay", f"{direction['delay_ms']}ms"]
    options += ["rate", f"{direction['capacity_bps']}bit"]
    node_command(node, "tc", "qdisc", "replace", "dev", device, "root", "handle", "10:", "netem", *options)


def inspect_egress(node, device, mtu, direction):
    qdiscs = json.loads(node_command(node, "tc", "-j", "-d", "qdisc", "show", "dev", device))
    if len(qdiscs) != 1 or qdiscs[0]["kind"] != "netem" or not qdiscs[0].get("root"):
        raise RuntimeError(f"{device}: expected exactly one root Netem queue, observed {qdiscs!r}")
    options = qdiscs[0]["options"]
    delay = options.get("delay", {})
    interfaces = json.loads(node_command(node, "ip", "-j", "link", "show", "dev", device))
    observed = {
        "mtu_bytes": interfaces[0]["mtu"],
        "capacity_bps": options["rate"]["rate"] * 8,
        "delay_ms": delay.get("delay", 0) * 1000,
        "jitter_ms": delay.get("jitter", 0) * 1000,
        "loss_percent": options.get("loss-random", {}).get("loss", 0),
        "queue_limit_packets": options["limit"],
    }
    expected = {field: direction[field] for field in observed if field != "mtu_bytes"}
    expected["mtu_bytes"] = mtu
    if observed != expected:
        raise RuntimeError(f"{device}: observed {observed!r}, expected {expected!r}")

    features = {}
    for line in node_command(node, "ethtool", "-k", device).splitlines():
        name, _, state = line.partition(":")
        features[name] = state.strip()
    offloads = {feature: features[name].split()[0] for feature, name in OFFLOADS.items()}
    if any(state != "off" for state in offloads.values()):
        raise RuntimeError(f"{device}: expected GRO, GSO and TSO off, observed {offloads!r}")
    return {"arc_id": direction["arc_id"], "interface": device, **observed, "offloads": offloads}


def apply_neighbours(net, catalogue):
    hosts = {host["id"]: host for host in catalogue["hosts"]}
    neighbours = {name: {} for name in hosts}
    for left, right in catalogue["arp_static_pairs"]:
        for source, destination in ((left, right), (right, left)):
            peer = hosts[destination]
            address = str(IPv4Interface(peer["ipv4_cidr"]).ip)
            node_command(
                net[source], "ip", "neigh", "replace", address,
                "lladdr", peer["mac"], "nud", "permanent", "dev", hosts[source]["interface"],
            )
            neighbours[source][address] = peer["mac"]

    report = []
    for name, host in hosts.items():
        node = net[name]
        entries = json.loads(node_command(node, "ip", "-j", "-4", "neigh", "show", "dev", host["interface"]))
        observed = {entry["dst"]: entry["lladdr"] for entry in entries if "PERMANENT" in entry.get("state", [])}
        if observed != neighbours[name] or len(entries) != len(observed):
            raise RuntimeError(f"{name}: unexpected IPv4 neighbours {entries!r}")
        for family in ("-4", "-6"):
            if json.loads(node_command(node, "ip", "-j", family, "route", "show", "default")):
                raise RuntimeError(f"{name}: unexpected default route {family}")
        report.append({"host": name, "permanent_ipv4_neighbours": observed, "default_route": False})
    return report


def apply_profiles(net, catalogue):
    profiles = []
    for link in catalogue["links"]:
        for direction in link["directions"]:
            node = net[direction["source"]]
            device = direction["apply_at_egress"]
            mtu = link["mtu_bytes"]
            configure_egress(node, device, mtu, direction)
            profiles.append(inspect_egress(node, device, mtu, direction))
    return {"egress_profiles": profiles, "host_networking": apply_neighbours(net, catalogue)}
