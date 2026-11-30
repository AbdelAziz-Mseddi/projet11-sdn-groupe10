"""FM-02 tests for the category-preserving OpenFlow translation."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from controller.flow_manager.openflow import encode_rule
from controller.flow_manager.rules import (
    REFERENCE_COOKIES,
    FlowPlanError,
    build_reference_plan,
    reference_cookie,
)


ROOT = Path(__file__).resolve().parents[1]


def topology() -> dict:
    return json.loads((ROOT / "config" / "topology.json").read_text(encoding="utf-8"))


class OpenFlowTranslationTests(unittest.TestCase):
    def test_categories_have_distinct_reserved_cookies(self) -> None:
        self.assertEqual(set(REFERENCE_COOKIES), {"default", "service", "fixed", "probe"})
        self.assertEqual(len(set(REFERENCE_COOKIES.values())), len(REFERENCE_COOKIES))
        with self.assertRaisesRegex(FlowPlanError, "Unknown traffic category"):
            reference_cookie("unknown")

    def test_service_and_fixed_rules_keep_disjoint_matches_and_cookies(self) -> None:
        plan = build_reference_plan(topology(), "A")
        service = encode_rule(plan.rules_for("service")[0])
        fixed = encode_rule(plan.rules_for("fixed")[0])

        self.assertEqual(service.cookie, REFERENCE_COOKIES["service"])
        self.assertEqual(fixed.cookie, REFERENCE_COOKIES["fixed"])
        self.assertNotEqual(service.match["ipv4_src"], fixed.match["ipv4_src"])
        self.assertNotEqual(service.match["ipv4_dst"], fixed.match["ipv4_dst"])
        self.assertEqual(service.match["eth_type"], 0x0800)

    def test_default_rule_is_encoded_as_an_empty_drop(self) -> None:
        plan = build_reference_plan(topology(), "B")
        default = encode_rule(plan.rules_for("default")[0])

        self.assertEqual(default.cookie, REFERENCE_COOKIES["default"])
        self.assertEqual(default.match, {})
        self.assertIsNone(default.out_port)

    def test_rejects_catalogue_without_a_separate_probe_policy(self) -> None:
        invalid = topology()
        invalid["policy"]["probe_rules_separate"] = False

        with self.assertRaisesRegex(FlowPlanError, "separate probe"):
            build_reference_plan(invalid, "A")


if __name__ == "__main__":
    unittest.main()
