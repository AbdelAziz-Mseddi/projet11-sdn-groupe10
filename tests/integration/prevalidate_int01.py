"""Exercise Nour’s reference plans on OVS, optionally through the OS-Ken test adapter."""
import json
import os
from pathlib import Path
import re
import subprocess
import time
from uuid import uuid4

from controller.flow_manager.rules import build_reference_plan, load_topology
from lab.profiles import node_command
from lab.runtime import active_lab, verify_clean
from lab.topology import CATALOGUE
from mininet.log import setLogLevel

COOKIES = {"default": "0x1100", "service": "0x1101", "fixed": "0x1102"}


def ovs(action, switch, *args, stdin=None):
    return subprocess.run(
        ("ovs-ofctl", "-t", "3", "-O", "OpenFlow13", action, switch, *args),
        input=stdin,
        text=True,
        capture_output=True,
        check=True,
    ).stdout


def install_through_osken(plan, service_only):
    request = {"id": uuid4().hex, "branch": plan.branch, "service_only": service_only}
    temporary = osken_directory / "command.tmp"
    temporary.write_text(json.dumps(request))
    temporary.replace(osken_directory / "command.json")
    deadline = time.monotonic() + 7
    while time.monotonic() < deadline:
        try:
            reply = json.loads((osken_directory / "reply.json").read_text())
        except FileNotFoundError:
            reply = {}
        if reply.get("id") == request["id"]:
            if not reply["ok"] or reply["barrier_replies"] != len(switches):
                raise RuntimeError(f"OS-Ken could not install the plan: {reply}")
            osken_receipts.append(reply)
            return
        time.sleep(0.05)
    raise RuntimeError("The OS-Ken test adapter did not acknowledge the plan")


def install(plan, switches, *, service_only=False):
    if osken_directory:
        install_through_osken(plan, service_only)
        return
    for switch in switches:
        if service_only:
            ovs("del-flows", switch, "cookie=0x1101/-1")
        selected = [
            rule for rule in plan.rules
            if rule.switch == switch and (not service_only or rule.cookie_category == "service")
        ]
        if not selected:
            continue
        lines = []
        for rule in selected:
            fields = [f"cookie={COOKIES[rule.cookie_category]}", f"priority={rule.priority}"]
            if rule.out_port is None:
                action = "drop"
            else:
                match = rule.match
                assert match["eth_type"] == "ipv4"
                fields.extend((
                    match["ip_proto"],
                    f"in_port={rule.in_port}",
                    f"nw_src={match['ipv4_src']}",
                    f"nw_dst={match['ipv4_dst']}",
                ))
                action = f"output:{rule.out_port}"
            lines.append(",".join(fields) + " actions=" + action)
        ovs("add-flows", switch, "-", stdin="\n".join(lines) + "\n")


def counter_snapshot():
    links = json.loads(subprocess.check_output(("ip", "-s", "-j", "link", "show"), text=True))
    by_interface = {link["ifname"]: link for link in links}
    return {
        arc["arc_id"]: by_interface[arc["apply_at_egress"]]["stats64"]["tx"]["packets"]
        for link in catalog["links"] if link["kind"] == "transit"
        for arc in link["directions"]
    }


def counter_delta(before):
    return {arc: count - before[arc] for arc, count in counter_snapshot().items()}


def ping(net, source, destination):
    output = node_command(net[source], "ping", "-n", "-c", "3", "-i", "0.1", "-W", "1", ips[destination])
    return int(re.search(r"(\d+) received", output)[1])


def fixed_traffic(net, *, transition=None):
    server = net["h4"].popen(["iperf3", "-s", "-1", "-B", ips["h4"]], stdout=subprocess.DEVNULL,
                             stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 3
        while ":5201" not in node_command(net["h4"], "ss", "-ltnH"):
            if server.poll() is not None or time.monotonic() >= deadline:
                raise RuntimeError("iperf3 server did not listen")
            time.sleep(0.05)
        arguments = ["iperf3", "-c", ips["h4"], "-u", "-t", "4" if transition else "1", "-b", "1M", "-J"]
        if transition is None:
            payload = node_command(net["h3"], *arguments)
        else:
            client = net["h3"].popen(arguments, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                time.sleep(1)
                assert client.poll() is None
                transition()
                assert client.poll() is None
                payload, error = client.communicate(timeout=8)
                assert client.returncode == 0, error
            finally:
                if client.poll() is None:
                    client.terminate()
                    client.communicate(timeout=3)
        result = json.loads(payload)
        udp = result["end"]["sum_received"]
        assert udp["packets"] > 0 and udp["lost_packets"] == 0, udp
        return {"received_packets": udp["packets"], "lost_packets": udp["lost_packets"],
                "receiver_bits_per_second": round(udp["bits_per_second"])}
    finally:
        if server.poll() is None:
            server.terminate()
        server.communicate(timeout=5)


def flow_details(switch, cookie, protocol):
    lines = ovs("dump-flows", switch, f"cookie={cookie}/-1").splitlines()
    records = []
    for line in lines:
        if not re.search(rf"(?:[ ,]){protocol}(?:[, ])", line):
            continue
        packets = re.search(r"n_packets=(\d+)", line)
        ports = re.search(r"actions=output:(\d+)", line)
        source = re.search(r"nw_src=([^, ]+)", line)
        dest = re.search(r"nw_dst=([^, ]+)", line)
        if packets and ports and source and dest and int(packets[1]):
            records.append({
                "source": source[1], "destination": dest[1],
                "ofport": int(ports[1]), "packets": int(packets[1]),
            })
    return records


def flow_counter(switch, cookie, protocol):
    return sum(row["packets"] for row in flow_details(switch, cookie, protocol))


def used_transit_outputs(records):
    arcs = {}
    for link in catalog["links"]:
        if link["kind"] != "transit":
            continue
        for endpoint, direction in zip(link["endpoints"], link["directions"]):
            assert endpoint["interface"] == direction["apply_at_egress"]
            arcs[endpoint["node"], endpoint["port"]] = direction["arc_id"]
    return {arcs[sw, entry["ofport"]] for sw, entries in records.items() for entry in entries
            if (sw, entry["ofport"]) in arcs}


setLogLevel("error")
path = os.environ.get("P11_OSKEN_TEST_DIR")
osken_directory = Path(path) if path else None
osken_receipts = []
catalog = load_topology(CATALOGUE)
ips = {host["id"]: host["ipv4_cidr"].split("/")[0] for host in catalog["hosts"]}
switches = [item["id"] for item in catalog["switches"]]
plans = {which: build_reference_plan(catalog, which) for which in "AB"}
assert plans["A"].rules_for("fixed") == plans["B"].rules_for("fixed")
results = []
with active_lab(catalog, use_controller=bool(osken_directory)) as (net, inventory):
    for branch, expected_links in (("A", {"L12", "L24"}), ("B", {"L13", "L34"})):
        install(plans[branch], switches, service_only=branch == "B")
        baseline = counter_snapshot()
        service = {source + "→" + dest: ping(net, source, dest) for source, dest in
                   (("h1", "h2"), ("h2", "h1"))}
        assert set(service.values()) == {3}, service
        service_delta = counter_delta(baseline)
        assert all(count > 0 for arc, count in service_delta.items() if arc.split(":")[0] in expected_links)
        time.sleep(1.2)
        service_records = {sw: flow_details(sw, COOKIES["service"], "icmp") for sw in switches}
        service_arcs = used_transit_outputs(service_records)
        assert service_arcs == {arc for arc in service_delta if arc.split(":")[0] in expected_links}, service_arcs
        service_rules = {sw: sum(entry["packets"] for entry in entries) for sw, entries in service_records.items()}
        assert {sw for sw, packets in service_rules.items() if packets} == (
            {"s1", "s2", "s4"} if branch == "A" else {"s1", "s3", "s4"}
        )
        baseline = counter_snapshot()
        fixed_before = {sw: flow_counter(sw, COOKIES["fixed"], "udp") for sw in switches}
        udp = fixed_traffic(net)
        fixed_delta = counter_delta(baseline)
        assert fixed_delta["L24:s2>s4"] >= udp["received_packets"]
        time.sleep(1.2)
        fixed_rules = {sw: flow_counter(sw, COOKIES["fixed"], "udp") - fixed_before[sw] for sw in switches}
        assert {sw for sw, packets in fixed_rules.items() if packets} == {"s2", "s4"}, fixed_rules
        fixed_records = {sw: flow_details(sw, COOKIES["fixed"], "udp") for sw in switches}
        fixed_forward = {sw: [record for record in records if record['source'] == ips["h3"]]
                         for sw, records in fixed_records.items()}
        assert used_transit_outputs(fixed_forward) == {"L24:s2>s4"}, fixed_records
        assert all(arc.startswith("L24:") for arc in used_transit_outputs(fixed_records)), fixed_records
        results.append({
            "service_branch": branch, "service_ping_received_of_3": service,
            "transit_tx_packets_delta_service": service_delta,
            "service_icmp_rule_packets_by_switch": service_rules,
            "service_icmp_confirmed_transit_arcs": sorted(service_arcs),
            "h3_to_h4_iperf3_udp": udp, "transit_tx_packets_delta_fixed": fixed_delta,
            "fixed_udp_rule_packets_delta_by_switch": fixed_rules,
            "fixed_udp_confirmed_transit_arcs": sorted(used_transit_outputs(fixed_records)),
        })
    install(plans["A"], switches, service_only=True)
    before = {sw: flow_counter(sw, COOKIES["fixed"], "udp") for sw in switches}
    continuity = fixed_traffic(net, transition=lambda: install(plans["B"], switches, service_only=True))
    time.sleep(1.2)
    continuity["fixed_udp_rule_packets_delta_by_switch"] = {
        sw: flow_counter(sw, COOKIES["fixed"], "udp") - before[sw] for sw in switches
    }
    assert {sw for sw, count in continuity["fixed_udp_rule_packets_delta_by_switch"].items()
            if count} == {"s2", "s4"}
verify_clean(catalog)
print(json.dumps({
    "status": "preparatory_test_not_full_int01",
    "controller_connected": bool(osken_directory),
    "rules": (
        "Nour build_reference_plan; temporary OS-Ken adapter via OpenFlow13"
        if osken_directory else "Nour build_reference_plan; temporary manual installation via ovs-ofctl OpenFlow13"
    ),
    "osken_install_receipts": osken_receipts,
    "switches_observed": inventory["switches"],
    "checks": results,
    "h3_to_h4_during_manual_a_to_b": continuity,
    "cleanup_verified": True,
}, ensure_ascii=False, indent=2))
