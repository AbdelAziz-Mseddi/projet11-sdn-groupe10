"""RSK-03 · Transit aggregation: s2 and s3 use the expected arcs, access excluded."""

from pathlib import Path
import json
import unittest

from jsonschema import Draft202012Validator

from controller.risk import aggregate, incident_arcs

ROOT = Path(__file__).resolve().parents[2]
VALIDATOR = Draft202012Validator(
    json.loads((ROOT / "contracts" / "RiskSnapshot.schema.json").read_text(encoding="utf-8"))
)
ARCS = ["s1->s2", "s2->s1", "s2->s4", "s4->s2", "s1->s3", "s3->s1", "s3->s4", "s4->s3"]


def link(entity, risk=0.0, *, stale=False, alert=None):
    return {
        "schema_version": "collective-1.1", "run_id": "synthetic-rsk03", "config_hash": "cfg",
        "entity_id": entity, "entity_type": "link", "t_monotonic_s": 10.0,
        "risk": risk, "last_alert_time": alert, "half_life_s": 30.0,
        "memory_mode": "decay", "valid": risk is not None, "stale": stale,
    }


def calm(**over):
    return [link(a, **over.get(a, {})) for a in ARCS]


class TransitNodes(unittest.TestCase):
    def test_incident_arcs_of_the_report_table(self):
        self.assertEqual(incident_arcs("s2", ARCS), ["s1->s2", "s2->s1", "s2->s4", "s4->s2"])
        self.assertEqual(incident_arcs("s3", ARCS), ["s1->s3", "s3->s1", "s3->s4", "s4->s3"])

    def test_report_example_s2_s4_at_0_8(self):
        agg = aggregate(calm(**{"s2->s4": {"risk": 0.8, "alert": 64.0}}), 70.0)
        self.assertEqual(agg.nodes["node:s2"]["risk"], 0.8)
        self.assertEqual(agg.nodes["node:s3"]["risk"], 0.0)
        r = agg.risks()
        # Arcs taking the node risk of s2: s1->s2 and s4->s2.
        self.assertEqual((r["s1->s2"], r["s2->s4"]), (0.8, 0.8))  # aller A: 1.6
        self.assertEqual((r["s4->s2"], r["s2->s1"]), (0.8, 0.0))  # retour A: 0.8
        self.assertTrue(all(r[a] == 0.0 for a in ("s1->s3", "s3->s4", "s4->s3", "s3->s1")))
        self.assertEqual(agg.arcs["s1->s2"]["last_alert_time"], 64.0)

    def test_s3_risk_reaches_only_arcs_entering_s3(self):
        agg = aggregate(calm(**{"s3->s1": {"risk": 0.7}}), 10.0)
        r = agg.risks()
        self.assertEqual(agg.nodes["node:s3"]["risk"], 0.7)
        self.assertEqual((r["s1->s3"], r["s4->s3"], r["s3->s1"], r["s3->s4"]), (0.7, 0.7, 0.7, 0.0))
        self.assertEqual(agg.nodes["node:s2"]["risk"], 0.0)

    def test_records_follow_the_contract(self):
        agg = aggregate(calm(**{"s2->s4": {"risk": 0.8}}), 10.0)
        records = agg.records()
        self.assertEqual(len(records), 10)  # 2 nodes + 8 arcs, no access link
        for record in records:
            VALIDATOR.validate(record)
        self.assertEqual({r["entity_type"] for r in records[:2]}, {"node"})


class MissingSources(unittest.TestCase):
    def test_missing_estimate_is_not_zero_and_marks_stale(self):
        agg = aggregate(calm(**{"s2->s4": {"risk": None}, "s1->s2": {"risk": 0.3}}), 10.0)
        node = agg.nodes["node:s2"]
        self.assertEqual(node["risk"], 0.3)  # known estimates are kept
        self.assertTrue(node["stale"])
        self.assertIsNone(agg.links["s2->s4"]["risk"])
        self.assertTrue(agg.arcs["s1->s2"]["stale"])  # takes the stale node risk
        self.assertFalse(agg.nodes["node:s3"]["stale"])

    def test_no_known_estimate_gives_null_and_invalid(self):
        agg = aggregate(calm(**{a: {"risk": None} for a in incident_arcs("s2", ARCS)}), 10.0)
        node = agg.nodes["node:s2"]
        self.assertIsNone(node["risk"])
        self.assertFalse(node["valid"])
        VALIDATOR.validate(node)

    def test_stale_arc_keeps_its_value(self):
        agg = aggregate(calm(**{"s2->s4": {"risk": 0.8, "stale": True}}), 10.0)
        self.assertEqual(agg.nodes["node:s2"]["risk"], 0.8)
        self.assertTrue(agg.nodes["node:s2"]["stale"])
        self.assertIn("s1->s2", agg.stale_arcs())
        self.assertNotIn("s1->s3", agg.stale_arcs())

    def test_cut_link_is_not_an_expected_source(self):
        cut = {"s2->s4": {"risk": 0.8, "stale": True}, "s4->s2": {"risk": 0.2, "stale": True}}
        agg = aggregate(calm(**cut), 80.0, down=["s2->s4", "s4->s2"])
        self.assertEqual(agg.nodes["node:s2"]["risk"], 0.8)  # frozen estimate still counted
        self.assertFalse(agg.nodes["node:s2"]["stale"])


if __name__ == "__main__":
    unittest.main()
