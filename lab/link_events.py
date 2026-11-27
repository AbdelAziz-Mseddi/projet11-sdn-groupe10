"""Control and verify a bidirectional L24 transition in a running lab."""

import json
import re
import time

from lab.profiles import inspect_egress, node_command


def read_endpoint(net, endpoint):
    switch = endpoint["node"]
    device = endpoint["interface"]
    node = net[switch]
    interface, = json.loads(node_command(node, "ip", "-j", "link", "show", "dev", device))
    ports = node_command(node, "ovs-ofctl", "-t", "2", "-O", "OpenFlow13", "dump-ports-desc", switch)
    port = re.search(
        rf"^[ \t]*(\d+)\({re.escape(device)}\):[^\n]*\n"
        r"[ \t]+config:[ \t]*([^\n]*)\n[ \t]+state:[ \t]*([^\n]*)",
        ports,
        re.MULTILINE,
    )
    if not port or int(port[1]) != endpoint["port"]:
        raise RuntimeError(f"{switch}/{device}: expected OpenFlow port {endpoint['port']}")
    return {
        "switch": switch,
        "interface": device,
        "ofport": int(port[1]),
        "linux_admin_up": "UP" in interface["flags"],
        "linux_carrier_up": "LOWER_UP" in interface["flags"],
        "openflow_port_down": "PORT_DOWN" in port[2].split(),
        "openflow_link_down": "LINK_DOWN" in port[3].split(),
        "observed_at_monotonic_s": time.monotonic(),
    }


def matches_state(endpoint, up):
    return (
        endpoint["linux_admin_up"] == up
        and endpoint["linux_carrier_up"] == up
        and endpoint["openflow_port_down"] != up
        and endpoint["openflow_link_down"] != up
    )


def set_l24_state(net, catalogue, state):
    """Set L24 to 'up' or 'down' and return a verified receipt for the runner."""
    if state not in ("up", "down"):
        raise ValueError("L24 state must be 'up' or 'down'")

    link, = (link for link in catalogue["links"] if link["link_id"] == "L24")
    endpoints = link["endpoints"]
    names = {endpoint["interface"] for endpoint in endpoints}
    if not any({pair.intf1.name, pair.intf2.name} == names for pair in net.links):
        raise RuntimeError("L24 is not present in the running Mininet network")

    directions = {d["apply_at_egress"]: d for d in link["directions"]}
    before = [read_endpoint(net, endpoint) for endpoint in endpoints]
    for endpoint in endpoints:
        device = endpoint["interface"]
        inspect_egress(net[endpoint["node"]], device, link["mtu_bytes"], directions[device])

    requested_at = time.monotonic()
    records = []
    try:
        for endpoint, previous in zip(endpoints, before, strict=True):
            device = endpoint["interface"]
            node = net[endpoint["node"]]
            started = time.monotonic()
            node_command(node, "ip", "link", "set", "dev", device, state)
            records.append({
                "command_started_monotonic_s": started,
                "command_finished_monotonic_s": time.monotonic(),
                "before": previous,
            })

        deadline = time.monotonic() + 3
        while True:
            after = [read_endpoint(net, endpoint) for endpoint in endpoints]
            if all(matches_state(record, state == "up") for record in after):
                break
            if time.monotonic() >= deadline:
                raise RuntimeError(f"L24 did not converge to {state}: {after!r}")
            time.sleep(0.05)

        for endpoint, record, observed in zip(endpoints, records, after, strict=True):
            device = endpoint["interface"]
            record["after"] = observed
            record["egress_profile"] = inspect_egress(
                net[endpoint["node"]], device, link["mtu_bytes"], directions[device]
            )
    except (RuntimeError, ValueError, KeyError) as error:
        rollback_errors = []
        for endpoint, previous in zip(endpoints, before, strict=True):
            initial = "up" if previous["linux_admin_up"] else "down"
            try:
                node_command(net[endpoint["node"]], "ip", "link", "set", "dev", endpoint["interface"], initial)
            except RuntimeError as rollback_error:
                rollback_errors.append(str(rollback_error))
        if rollback_errors:
            raise RuntimeError(f"L24 transition failed: {error}; restoring initial flags failed: {rollback_errors}") from error
        raise RuntimeError(f"L24 transition failed: {error}; initial administrative state reapplied") from error

    return {
        "link_id": "L24",
        "requested_state": state,
        "requested_at_monotonic_s": requested_at,
        "verified_at_monotonic_s": time.monotonic(),
        "endpoints": records,
    }
