"""Build deterministic OpenFlow rule plans from the shared topology catalogue.

This module deliberately contains no OS-Ken calls.  It defines the rules that
the future OpenFlow adapter must install, so the port mapping and the traffic
isolation can be tested without a running Mininet/OVS lab.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Mapping


SERVICE_PRIORITY = 400
PROBE_PRIORITY = 300
FIXED_PRIORITY = 250
DEFAULT_PRIORITY = 0

SERVICE_PROTOCOLS = ("tcp", "udp", "icmp")
FIXED_PROTOCOLS = ("tcp", "udp")

# These cookies identify a baseline traffic category.  A future transaction
# layer will add the run and generation components required by FM-03/FM-04.
REFERENCE_COOKIES = {
    "default": 0x1100,
    "service": 0x1101,
    "fixed": 0x1102,
    "probe": 0x1103,
}


class FlowPlanError(ValueError):
    """Raised when the catalogue cannot safely produce the expected plan."""


def reference_cookie(category: str) -> int:
    """Return the baseline cookie reserved for one isolated traffic category."""

    try:
        return REFERENCE_COOKIES[category]
    except KeyError as exc:
        raise FlowPlanError(f"Unknown traffic category {category!r}.") from exc


@dataclass(frozen=True)
class RuleSpec:
    """A controller-independent representation of one OpenFlow rule.

    ``cookie_category`` is a stable category, not an OpenFlow cookie value.
    The future transaction layer will combine it with the run and generation.
    ``out_port`` is ``None`` for the explicit table-miss drop rule.
    """

    switch: str
    in_port: int | None
    out_port: int | None
    priority: int
    cookie_category: str
    match: Mapping[str, str]


@dataclass(frozen=True)
class FlowPlan:
    """The complete baseline plan for one service branch."""

    branch: str
    rules: tuple[RuleSpec, ...]

    def rules_for(self, category: str) -> tuple[RuleSpec, ...]:
        """Return only the rules belonging to a traffic category."""

        return tuple(rule for rule in self.rules if rule.cookie_category == category)


def load_topology(path: str | Path) -> dict:
    """Load a topology catalogue and reject malformed JSON early."""

    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FlowPlanError(f"Cannot load topology catalogue: {exc}") from exc


def build_reference_plan(topology: Mapping[str, object], branch: str) -> FlowPlan:
    """Create the FM-01/FM-02 baseline plan for branch ``A`` or ``B``.

    The plan keeps ``h3 <-> h4`` fixed through L24 while it routes ``h1 <->
    h2`` over the selected branch.  Every switch receives an explicit
    table-miss drop rule.  Probe rules are intentionally not generated here:
    their format and PacketOut/PacketIn lifecycle belongs to CTL-03.
    """

    if branch not in {"A", "B"}:
        raise FlowPlanError("Reference branch must be 'A' or 'B'.")

    policy = _mapping(topology, "policy")
    if policy.get("default_action") != "drop" or policy.get("normal_action") is not False:
        raise FlowPlanError("Flow Manager requires explicit drop and no NORMAL action.")
    if policy.get("reverse_paths_required") is not True:
        raise FlowPlanError("The catalogue must require reverse service paths.")
    if policy.get("probe_rules_separate") is not True:
        raise FlowPlanError("The catalogue must reserve a separate probe category.")

    host_ports, host_ips = _host_details(topology)
    link_ports = _link_ports(topology)
    paths = _mapping(topology, "paths")

    service_path = _path(paths, branch)
    fixed_path = _path(paths, "fixed")
    _require_path(service_path, "h1", "h2", branch)
    _require_path(fixed_path, "h3", "h4", "fixed")

    rules: list[RuleSpec] = []
    rules.extend(
        _path_rules(
            service_path,
            host_ports,
            host_ips,
            link_ports,
            category="service",
            priority=SERVICE_PRIORITY,
            protocols=SERVICE_PROTOCOLS,
        )
    )
    rules.extend(
        _path_rules(
            fixed_path,
            host_ports,
            host_ips,
            link_ports,
            category="fixed",
            priority=FIXED_PRIORITY,
            protocols=FIXED_PROTOCOLS,
        )
    )

    switches = _switch_ids(topology)
    rules.extend(
        RuleSpec(
            switch=switch,
            in_port=None,
            out_port=None,
            priority=DEFAULT_PRIORITY,
            cookie_category="default",
            match={},
        )
        for switch in switches
    )

    _check_no_conflicting_matches(rules)
    return FlowPlan(branch=branch, rules=tuple(rules))


def _path_rules(
    forward_path: tuple[str, ...],
    host_ports: Mapping[str, tuple[str, int]],
    host_ips: Mapping[str, str],
    link_ports: Mapping[tuple[str, str], int],
    *,
    category: str,
    priority: int,
    protocols: tuple[str, ...],
) -> tuple[RuleSpec, ...]:
    return _direction_rules(
        forward_path,
        host_ports,
        host_ips,
        link_ports,
        category=category,
        priority=priority,
        protocols=protocols,
    ) + _direction_rules(
        tuple(reversed(forward_path)),
        host_ports,
        host_ips,
        link_ports,
        category=category,
        priority=priority,
        protocols=protocols,
    )


def _direction_rules(
    path: tuple[str, ...],
    host_ports: Mapping[str, tuple[str, int]],
    host_ips: Mapping[str, str],
    link_ports: Mapping[tuple[str, str], int],
    *,
    category: str,
    priority: int,
    protocols: tuple[str, ...],
) -> tuple[RuleSpec, ...]:
    source, destination = path[0], path[-1]
    rules: list[RuleSpec] = []
    for previous, switch, following in zip(path, path[1:], path[2:]):
        if not switch.startswith("s"):
            raise FlowPlanError(f"Only switches may forward traffic, found {switch!r}.")
        in_port = _port_to_switch(previous, switch, host_ports, link_ports)
        out_port = _port_from_switch(switch, following, host_ports, link_ports)
        for protocol in protocols:
            rules.append(
                RuleSpec(
                    switch=switch,
                    in_port=in_port,
                    out_port=out_port,
                    priority=priority,
                    cookie_category=category,
                    match={
                        "eth_type": "ipv4",
                        "ipv4_src": host_ips[source],
                        "ipv4_dst": host_ips[destination],
                        "ip_proto": protocol,
                    },
                )
            )
    return tuple(rules)


def _host_details(topology: Mapping[str, object]) -> tuple[dict[str, tuple[str, int]], dict[str, str]]:
    ports: dict[str, tuple[str, int]] = {}
    ips: dict[str, str] = {}
    for host in _sequence(topology, "hosts"):
        item = _as_mapping(host, "host")
        host_id = _string(item, "id")
        switch = _string(item, "switch")
        port = _integer(item, "switch_port")
        ipv4_cidr = _string(item, "ipv4_cidr")
        if host_id in ports:
            raise FlowPlanError(f"Duplicate host {host_id!r}.")
        ports[host_id] = (switch, port)
        ips[host_id] = ipv4_cidr.split("/", 1)[0]
    return ports, ips


def _link_ports(topology: Mapping[str, object]) -> dict[tuple[str, str], int]:
    ports: dict[tuple[str, str], int] = {}
    for link in _sequence(topology, "links"):
        endpoints = _as_mapping(link, "link").get("endpoints")
        if not isinstance(endpoints, list) or len(endpoints) != 2:
            raise FlowPlanError("Every link must expose exactly two endpoints.")
        first, second = (_as_mapping(endpoint, "link endpoint") for endpoint in endpoints)
        first_node, second_node = _string(first, "node"), _string(second, "node")
        first_port, second_port = _integer(first, "port"), _integer(second, "port")
        _register_port(ports, first_node, second_node, first_port)
        _register_port(ports, second_node, first_node, second_port)
    return ports


def _register_port(ports: dict[tuple[str, str], int], source: str, destination: str, port: int) -> None:
    key = (source, destination)
    if key in ports:
        raise FlowPlanError(f"Duplicate port mapping for {source}->{destination}.")
    ports[key] = port


def _port_to_switch(
    previous: str,
    switch: str,
    host_ports: Mapping[str, tuple[str, int]],
    link_ports: Mapping[tuple[str, str], int],
) -> int:
    if previous in host_ports:
        host_switch, port = host_ports[previous]
        if host_switch != switch:
            raise FlowPlanError(f"Host {previous} is not attached to {switch}.")
        return port
    return _port(link_ports, switch, previous)


def _port_from_switch(
    switch: str,
    following: str,
    host_ports: Mapping[str, tuple[str, int]],
    link_ports: Mapping[tuple[str, str], int],
) -> int:
    if following in host_ports:
        host_switch, port = host_ports[following]
        if host_switch != switch:
            raise FlowPlanError(f"Host {following} is not attached to {switch}.")
        return port
    return _port(link_ports, switch, following)


def _port(ports: Mapping[tuple[str, str], int], switch: str, neighbour: str) -> int:
    try:
        return ports[(switch, neighbour)]
    except KeyError as exc:
        raise FlowPlanError(f"No port mapping for {switch}->{neighbour}.") from exc


def _check_no_conflicting_matches(rules: list[RuleSpec]) -> None:
    seen: set[tuple[object, ...]] = set()
    for rule in rules:
        if rule.cookie_category == "default":
            continue
        key = (rule.switch, rule.in_port, rule.priority, tuple(sorted(rule.match.items())))
        if key in seen:
            raise FlowPlanError(f"Conflicting duplicate rule on {rule.switch}.")
        seen.add(key)


def _switch_ids(topology: Mapping[str, object]) -> tuple[str, ...]:
    switches = tuple(_string(_as_mapping(item, "switch"), "id") for item in _sequence(topology, "switches"))
    if not switches:
        raise FlowPlanError("The catalogue contains no switches.")
    return switches


def _path(paths: Mapping[str, object], name: str) -> tuple[str, ...]:
    value = paths.get(name)
    if not isinstance(value, list) or not all(isinstance(node, str) for node in value):
        raise FlowPlanError(f"Path {name!r} is missing or invalid.")
    return tuple(value)


def _require_path(path: tuple[str, ...], source: str, destination: str, name: str) -> None:
    if len(path) < 3 or path[0] != source or path[-1] != destination:
        raise FlowPlanError(f"Path {name!r} must run from {source} to {destination}.")


def _mapping(value: Mapping[str, object], name: str) -> Mapping[str, object]:
    return _as_mapping(value.get(name), name)


def _sequence(value: Mapping[str, object], name: str) -> list[object]:
    result = value.get(name)
    if not isinstance(result, list):
        raise FlowPlanError(f"{name!r} must be a list.")
    return result


def _as_mapping(value: object, name: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise FlowPlanError(f"{name!r} must be an object.")
    return value


def _string(value: Mapping[str, object], name: str) -> str:
    result = value.get(name)
    if not isinstance(result, str) or not result:
        raise FlowPlanError(f"{name!r} must be a non-empty string.")
    return result


def _integer(value: Mapping[str, object], name: str) -> int:
    result = value.get(name)
    if not isinstance(result, int) or isinstance(result, bool) or result < 0:
        raise FlowPlanError(f"{name!r} must be a non-negative integer.")
    return result
