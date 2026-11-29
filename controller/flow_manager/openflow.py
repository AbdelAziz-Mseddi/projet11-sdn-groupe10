"""Translate a tested Flow Manager rule plan into OpenFlow 1.3 fields.

Keeping this translation free of OS-Ken objects lets the category, match and
cookie conventions be unit-tested on any machine.  ``app.py`` builds the
actual OS-Ken messages from these values in the laboratory VM.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from .rules import FlowPlanError, RuleSpec, reference_cookie


IP_PROTOCOLS = {"icmp": 1, "tcp": 6, "udp": 17}


@dataclass(frozen=True)
class OpenFlowRule:
    """The OpenFlow 1.3 data needed to create one forwarding or drop rule."""

    cookie: int
    priority: int
    match: Mapping[str, int | str]
    out_port: int | None


def encode_rule(rule: RuleSpec) -> OpenFlowRule:
    """Encode a ``RuleSpec`` without widening its match or its category."""

    if rule.cookie_category == "default":
        if rule.in_port is not None or rule.out_port is not None or rule.match:
            raise FlowPlanError("The default category must be an empty drop rule.")
        return OpenFlowRule(
            cookie=reference_cookie("default"),
            priority=rule.priority,
            match={},
            out_port=None,
        )

    if rule.in_port is None or rule.out_port is None:
        raise FlowPlanError("A forwarding rule requires both input and output ports.")
    if rule.match.get("eth_type") != "ipv4":
        raise FlowPlanError("Only IPv4 data rules are supported by the reference plan.")
    try:
        protocol = IP_PROTOCOLS[rule.match["ip_proto"]]
        source = rule.match["ipv4_src"]
        destination = rule.match["ipv4_dst"]
    except (KeyError, TypeError) as exc:
        raise FlowPlanError("A forwarding rule needs protocol and IPv4 endpoint matches.") from exc
    if not isinstance(source, str) or not isinstance(destination, str):
        raise FlowPlanError("IPv4 endpoint matches must be strings.")

    return OpenFlowRule(
        cookie=reference_cookie(rule.cookie_category),
        priority=rule.priority,
        match={
            "in_port": rule.in_port,
            "eth_type": 0x0800,
            "ip_proto": protocol,
            "ipv4_src": source,
            "ipv4_dst": destination,
        },
        out_port=rule.out_port,
    )
