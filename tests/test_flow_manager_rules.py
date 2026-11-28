"""Unit tests for the controller-independent Flow Manager rule plans."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest

from controller.flow_manager.rules import (
    DEFAULT_PRIORITY,
    FIXED_PRIORITY,
    SERVICE_PRIORITY,
    FlowPlanError,
    build_reference_plan,
)


ROOT = Path(__file__).resolve().parents[1]


def topology() -> dict:
    return json.loads((ROOT / "config" / "topology.json").read_text(encoding="utf-8"))


class ReferencePlanTests(unittest.TestCase):
    def test_branch_a_uses_the_expected_service_ports(self) -> None:
        plan = build_reference_plan(topology(), "A")
        service = plan.rules_for("service")

        self.assertEqual(len(service), 18)
        self.assertTrue(
            any(
                rule.switch == "s2"
                and rule.in_port == 1
                and rule.out_port == 2
                and rule.match["ip_proto"] == "udp"
                for rule in service
            )
        )
        self.assertTrue(
            any(
                rule.switch == "s2"
                and rule.in_port == 2
                and rule.out_port == 1
                and rule.match["ip_proto"] == "icmp"
                for rule in service
            )
        )

    def test_branch_b_bypasses_s2_for_the_service(self) -> None:
        plan = build_reference_plan(topology(), "B")
        service = plan.rules_for("service")

        self.assertEqual({rule.switch for rule in service}, {"s1", "s3", "s4"})
        self.assertTrue(
            any(
                rule.switch == "s1" and rule.in_port == 1 and rule.out_port == 3
                for rule in service
            )
        )

    def test_fixed_traffic_stays_on_l24_for_both_service_branches(self) -> None:
        expected = {
            ("s2", 3, 2),
            ("s4", 1, 4),
            ("s4", 4, 1),
            ("s2", 2, 3),
        }
        for branch in ("A", "B"):
            rules = build_reference_plan(topology(), branch).rules_for("fixed")
            self.assertEqual(len(rules), 8)
            self.assertEqual(
                {(rule.switch, rule.in_port, rule.out_port) for rule in rules}, expected
            )
            self.assertTrue(all(rule.priority == FIXED_PRIORITY for rule in rules))

    def test_default_drop_is_explicit_on_every_switch(self) -> None:
        plan = build_reference_plan(topology(), "A")
        defaults = plan.rules_for("default")

        self.assertEqual({rule.switch for rule in defaults}, {"s1", "s2", "s3", "s4"})
        self.assertTrue(
            all(rule.priority == DEFAULT_PRIORITY and rule.out_port is None for rule in defaults)
        )
        self.assertTrue(all(rule.priority == SERVICE_PRIORITY for rule in plan.rules_for("service")))

    def test_rejects_an_unknown_branch(self) -> None:
        with self.assertRaisesRegex(FlowPlanError, "Reference branch"):
            build_reference_plan(topology(), "C")

    def test_rejects_a_catalogue_that_allows_normal_switching(self) -> None:
        invalid = copy.deepcopy(topology())
        invalid["policy"]["normal_action"] = True

        with self.assertRaisesRegex(FlowPlanError, "NORMAL"):
            build_reference_plan(invalid, "A")


if __name__ == "__main__":
    unittest.main()
