"""Build and inspect the project topology in the dedicated Mininet VM."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from lab.link_events import set_l24_state
from lab.profiles import apply_profiles, node_command

CATALOGUE = Path(__file__).resolve().parents[1] / "config" / "topology.json"


def command(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()


def ovs(*args):
    return command("ovs-vsctl", "--timeout=5", *args)


def require(label, observed, expected):
    if observed != expected:
        raise RuntimeError(f"{label}: observed {observed!r}, expected {expected!r}")


def build(net, catalogue):
    for host in catalogue["hosts"]:
        net.addHost(host["id"], ip=host["ipv4_cidr"], mac=host["mac"])

    for switch in catalogue["switches"]:
        net.addSwitch(
            switch["id"],
            dpid=switch["dpid"],
            protocols="OpenFlow" + switch["openflow"].replace(".", ""),
            failMode=switch["fail_mode"],
            inband=False,
        )

    for link in catalogue["links"]:
        left, right = link["endpoints"]
        net.addLink(
            left["node"],
            right["node"],
            port1=left["port"],
            port2=right["port"],
            intfName1=left["interface"],
            intfName2=right["interface"],
        )


def read_host(node, expected):
    interface, = json.loads(node_command(node, "ip", "-j", "address", "show", "dev", expected["interface"]))
    addresses = [
        f"{addr['local']}/{addr['prefixlen']}"
        for addr in interface["addr_info"]
        if addr["family"] == "inet"
    ]
    require(f"{node.name} IPv4", addresses, [expected["ipv4_cidr"]])
    require(f"{node.name} MAC", interface["address"], expected["mac"])
    return {
        "id": node.name,
        "interface": interface["ifname"],
        "ipv4_cidr": addresses[0],
        "mac": interface["address"],
    }, interface


def inspect(net, catalogue):
    hosts = []
    host_interfaces = {}
    for host in catalogue["hosts"]:
        inventory, interface = read_host(net[host["id"]], host)
        hosts.append(inventory)
        host_interfaces[inventory["interface"]] = interface

    root_interfaces = {
        interface["ifname"]: interface
        for interface in json.loads(command("ip", "-j", "link", "show"))
    }
    switches = []
    switch_ports = {}
    for switch in catalogue["switches"]:
        name = switch["id"]
        expected_ports = {
            ep["interface"]: ep["port"]
            for link in catalogue["links"]
            for ep in link["endpoints"]
            if ep["node"] == name
        }
        require(f"{name} interfaces", set(ovs("list-ports", name).splitlines()), set(expected_ports))
        ports = {interface: int(ovs("get", "Interface", interface, "ofport")) for interface in expected_ports}
        dpid = ovs("get", "Bridge", name, "datapath_id").strip('"')
        protocol = "OpenFlow" + switch["openflow"].replace(".", "")
        require(f"{name} DPID", dpid, switch["dpid"])
        require(f"{name} OpenFlow", ovs("get", "Bridge", name, "protocols"), f"[{protocol}]")
        fail_mode = ovs("get-fail-mode", name)
        require(f"{name} fail mode", fail_mode, switch["fail_mode"])
        require(f"{name} OpenFlow ports", ports, expected_ports)
        switches.append({"id": name, "dpid": dpid, "openflow": protocol, "fail_mode": fail_mode, "ports": ports})
        switch_ports.update(ports)

    interfaces = root_interfaces | host_interfaces
    links = []
    for link in catalogue["links"]:
        left, right = link["endpoints"]
        left_if, right_if = (interfaces[ep["interface"]] for ep in (left, right))
        endpoints = []
        for endpoint, interface, peer in ((left, left_if, right_if), (right, right_if, left_if)):
            label = f"{link['link_id']} peer at {endpoint['node']}"
            if "link_index" in interface:
                require(label, interface["link_index"], peer["ifindex"])
            else:
                require(label, interface.get("link"), peer["ifname"])

            name = endpoint["interface"]
            if name in switch_ports:
                port = switch_ports[name]
            else:
                node = net[endpoint["node"]]
                port = node.ports[node.intf(name)]
                require(f"{name} Mininet port", port, endpoint["port"])
            endpoints.append({"node": endpoint["node"], "interface": name, "port": port})
        links.append({"id": link["link_id"], "endpoints": endpoints})
    return {"hosts": hosts, "switches": switches, "links": links}


def ensure_available(catalogue):
    bridges = set(ovs("list-br").splitlines())
    switch_names = {switch["id"] for switch in catalogue["switches"]}
    require("Existing bridges with project names", bridges & switch_names, set())
    interfaces = {entry["ifname"] for entry in json.loads(command("ip", "-j", "link", "show"))}
    planned = {ep["interface"] for link in catalogue["links"] for ep in link["endpoints"]}
    require("Existing interfaces with project names", interfaces & (planned | switch_names), set())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", action="store_true", help="open the Mininet CLI after checking the inventory")
    parser.add_argument("--profiles", action="store_true", help="apply and verify the nominal tc and ARP profiles")
    parser.add_argument("--exercise-l24", action="store_true", help="verify profiles, cut L24 and restore it")
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("run as root inside the project VM (sudo /usr/bin/python3 -m lab.topology)")

    from mininet.cli import CLI
    from mininet.log import setLogLevel
    from mininet.net import Mininet
    from mininet.node import OVSSwitch

    catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    setLogLevel("error")
    try:
        ensure_available(catalogue)
        net = Mininet(controller=None, switch=OVSSwitch, build=False)
        try:
            build(net, catalogue)
            net.start()
            inventory = inspect(net, catalogue)
            if args.profiles or args.exercise_l24:
                inventory.update(apply_profiles(net, catalogue))
            if args.exercise_l24:
                inventory["link_events"] = [
                    set_l24_state(net, catalogue, state) for state in ("down", "up")
                ]
            if args.cli:
                print(json.dumps(inventory, indent=2), flush=True)
                setLogLevel("output")
                CLI(net)
        finally:
            net.stop()
        if not args.cli:
            print(json.dumps(inventory, indent=2))
    except (KeyError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        details = getattr(error, "stderr", "")
        print(f"Laboratory: {error}{': ' + details.strip() if details else ''}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
