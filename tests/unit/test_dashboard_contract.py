"""The dashboard HTTP contract (dashboard-1.0) is what the bridge actually serves."""
import json
import re
import threading
import unittest
import urllib.request
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from tools.dashboard_api import (
    API_VERSION, DEFAULT_RUN, TOPOLOGY, DashboardServer, JournalReader, build_state, campaign_state,
)

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts"
EXAMPLES = CONTRACTS / "examples"
ENDPOINTS = {"DashboardHealth": "/api/health", "DashboardState": "/api/state", "CampaignState": "/api/campaign"}


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


# Every schema is registered under its file name, so "$ref": "MetricSnapshot.schema.json" resolves.
REGISTRY = Registry().with_resources(
    (path.name, Resource.from_contents(load(path))) for path in CONTRACTS.glob("*.schema.json")
)


def validator(name):
    return Draft202012Validator(load(CONTRACTS / f"{name}.schema.json"), registry=REGISTRY)


def errors(name, document):
    return [f"{'/'.join(map(str, e.absolute_path))}: {e.message}" for e in validator(name).iter_errors(document)]


class ExamplesTest(unittest.TestCase):
    def test_valid_examples_pass_and_invalid_examples_fail(self):
        for name in ENDPOINTS:
            with self.subTest(name):
                self.assertEqual(errors(name, load(EXAMPLES / f"{name}.valid.json")), [])
                self.assertNotEqual(errors(name, load(EXAMPLES / f"{name}.invalid.json")), [])

    def test_every_schema_carries_the_same_version(self):
        for name in ENDPOINTS:
            schema = load(CONTRACTS / f"{name}.schema.json")
            self.assertEqual(schema["properties"]["schema_version"]["const"], API_VERSION)


class BridgeConformsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.journals = JournalReader(DEFAULT_RUN).all()
        cls.topology = load(TOPOLOGY)

    def test_state_conforms_across_the_whole_pilot_run(self):
        # start, before the cut, during the L24 cut, after recovery, end of run (switches gone)
        for cursor in (0, 30, 70, 150, None):
            with self.subTest(cursor=cursor):
                state = build_state(self.journals, self.topology, mode="replay", cursor=cursor)
                self.assertEqual(errors("DashboardState", state), [])

    def test_empty_run_conforms(self):
        state = build_state({}, self.topology, mode="live")
        self.assertEqual(errors("DashboardState", state), [])

    def test_campaign_conforms(self):
        self.assertEqual(errors("CampaignState", campaign_state()), [])

    def test_http_responses_conform(self):
        server = DashboardServer(("127.0.0.1", 0), JournalReader(DEFAULT_RUN), "replay")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            for name, route in ENDPOINTS.items():
                with self.subTest(name), urllib.request.urlopen(base + route) as response:
                    self.assertEqual(response.headers.get_content_type(), "application/json")
                    self.assertEqual(errors(name, json.load(response)), [])
        finally:
            server.shutdown()
            server.server_close()


class FrontendAgreesTest(unittest.TestCase):
    def test_frontend_expects_the_served_version(self):
        source = (ROOT / "frontend" / "src" / "services" / "DashboardProvider.tsx").read_text(encoding="utf-8")
        match = re.search(r"API_VERSION = '([^']+)'", source)
        self.assertIsNotNone(match, "DashboardProvider.tsx must declare API_VERSION")
        self.assertEqual(match.group(1), API_VERSION)


if __name__ == "__main__":
    unittest.main()
