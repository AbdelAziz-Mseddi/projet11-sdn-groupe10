"""CTL-01 · Catalogue reading and inventory comparison (synthetic inventories)."""

from pathlib import Path
import copy
import json
import unittest

from controller.collector.catalog import CatalogError, build_catalog, load_catalog
from controller.collector.inventory import SwitchSeen, compare_inventory

ROOT = Path(__file__).resolve().parents[2]
TOPOLOGY = ROOT / "config" / "topology.json"


def full_inventory(catalog):
    seen = {}
    for dpid, ports in catalog.expected_ports.items():
        sw = SwitchSeen(dpid=dpid, ofp_version=0x04, port_desc_received=True)
        for p in ports:
            sw.ports[p] = {"name": f"eth{p}", "link_down": False, "admin_down": False}
        sw.ports[0xFFFFFFFE] = {"name": "LOCAL"}  # reserved port, ignored
        seen[dpid] = sw
    return seen


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog(TOPOLOGY)

    def test_eight_transit_arcs_no_access(self):
        self.assertEqual(len(self.catalog.arcs), 8)
        self.assertEqual({a.link_id for a in self.catalog.arcs}, {"L12", "L24", "L13", "L34"})

    def test_ports_and_labels_follow_catalogue(self):
        arc = self.catalog.arc("L24:s2>s4")
        self.assertEqual((arc.src_dpid, arc.src_port, arc.dst_dpid, arc.dst_port), (2, 2, 4, 1))
        self.assertEqual((arc.entity_id, arc.direction), ("s2->s4", "s2>s4"))
        self.assertEqual(arc.capacity_bps, 10_000_000)

    def test_expected_ports_include_hosts(self):
        self.assertEqual(self.catalog.expected_ports[4], frozenset({1, 2, 3, 4}))
        self.assertEqual(self.catalog.expected_ports[1], frozenset({1, 2, 3}))

    def test_config_hash_is_stable(self):
        self.assertEqual(load_catalog(TOPOLOGY).config_hash, self.catalog.config_hash)
        self.assertTrue(self.catalog.config_hash.startswith("sha256:"))

    def test_config_hash_ignores_crlf(self):
        from controller.collector.catalog import config_hash
        raw = TOPOLOGY.read_bytes()
        self.assertEqual(config_hash(raw.replace(b"\n", b"\r\n")), config_hash(raw))
        self.assertEqual(self.catalog.config_hash, "sha256:cd731d891fcf6c09")  # lab value

    def test_unknown_monitored_arc_is_rejected(self):
        topo = json.loads(TOPOLOGY.read_text(encoding="utf-8"))
        topo["monitored_arcs"].append("H1:h1>s1")
        with self.assertRaises(CatalogError):
            build_catalog(topo)


class InventoryTest(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog(TOPOLOGY)

    def test_complete_inventory_is_ok(self):
        report = compare_inventory(self.catalog, full_inventory(self.catalog))
        self.assertTrue(report.ok, report.as_dict())
        self.assertEqual(report.connected, ("s1", "s2", "s3", "s4"))

    def test_missing_switch_and_port(self):
        seen = full_inventory(self.catalog)
        del seen[3]
        del seen[4].ports[4]
        report = compare_inventory(self.catalog, seen)
        self.assertFalse(report.ok)
        self.assertEqual(report.missing_switches, ("s3",))
        self.assertEqual(report.missing_ports, {"s4": (4,)})

    def test_wrong_version_unknown_dpid_and_down_port(self):
        seen = full_inventory(self.catalog)
        seen[1].ofp_version = 0x01
        seen[2].ports[2]["link_down"] = True
        seen[99] = SwitchSeen(dpid=99, ofp_version=0x04)
        report = compare_inventory(self.catalog, seen)
        self.assertEqual(report.wrong_version, ("s1",))
        self.assertEqual(report.unknown_dpids, (99,))
        self.assertEqual(report.ports_down, {"s2": (2,)})

    def test_waits_for_port_description(self):
        seen = full_inventory(self.catalog)
        seen[2].port_desc_received = False
        self.assertEqual(compare_inventory(self.catalog, seen).awaiting_port_desc, ("s2",))


if __name__ == "__main__":
    unittest.main()
