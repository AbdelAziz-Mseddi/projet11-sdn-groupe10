import io
import json
import os
import threading
import unittest
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools.dashboard_api import (
    DEFAULT_RUN, TOPOLOGY, DashboardServer, JournalReader, branch_of, build_state, campaign_state,
)

TOPO = json.loads(TOPOLOGY.read_text(encoding="utf-8"))
PATH_A = {"aller": ["h1", "s1", "s2", "s4", "h2"], "retour": ["h2", "s4", "s2", "s1", "h1"]}
PATH_B = {"aller": ["h1", "s1", "s3", "s4", "h2"], "retour": ["h2", "s4", "s3", "s1", "h1"]}


def metric(entity, t, valid=True, flags=()):
    link = {"s1->s2": "L12", "s2->s4": "L24"}.get(entity, "L13")
    return {"run_id": "r", "config_hash": "h", "entity_id": entity, "link_id": link, "t_monotonic_s": t,
            "data_bps": 1e6 if valid else None, "utilization": .1 if valid else None, "delay_ms": 3.0 if valid else None,
            "loss_ratio": 0.0, "valid": valid, "quality_flags": list(flags)}


def journals():
    return {
        "metrics": [metric("s1->s2", 10), metric("s2->s4", 10), metric("s2->s4", 62, valid=False, flags=["link_down"])],
        "anomalies": [{"entity_id": "s2->s4", "t_monotonic_s": 10, "confirmed": True}],
        "risk": [],
        "decisions": [
            {"decision_time": 5, "generation": 1, "old_path": None, "new_path": PATH_A, "reason": "INIT", "degraded": True},
            {"decision_time": 61, "generation": 2, "old_path": PATH_A, "new_path": PATH_B, "reason": "PHYS_FAILURE", "degraded": False},
        ],
        "installs": [
            {"generation": 1, "status": "SUCCESS", "start_time": 5, "end_time": 5.1, "active_generation": 1, "active_paths": PATH_A, "installed_switches": ["s1"]},
            {"generation": 2, "status": "SUCCESS", "start_time": 61, "end_time": 61.2, "active_generation": 2, "active_paths": PATH_B, "installed_switches": ["s3"]},
        ],
        "events": [{"t_monotonic_s": 60.5, "event": "port_status", "switch": "s4", "port_no": 1, "down": True, "arcs": ["L24:s2>s4"]}],
        "lab_events": [],
    }


class BuildStateTest(unittest.TestCase):
    def test_cursor_hides_records_from_the_future(self):
        state = build_state(journals(), TOPO, mode="replay", cursor=30)
        self.assertEqual(state["active"], {"branch": "A", "generation": 1, "paths": PATH_A})
        self.assertEqual(len(state["decisions"]), 1)
        self.assertTrue(all(m["valid"] for m in state["metrics"]))
        self.assertEqual([e["category"] for e in state["events"]], ["AnomalySnapshot", "InstallResult", "RouteDecision"])

    def test_latest_view_follows_failover_and_keeps_invalid_values_missing(self):
        state = build_state(journals(), TOPO, mode="live")
        self.assertEqual(state["active"]["branch"], "B")
        self.assertEqual(state["active"]["generation"], 2)
        cut = next(m for m in state["metrics"] if m["entity_id"] == "s2->s4")
        self.assertIsNone(cut["data_bps"])
        self.assertIn("link_down", cut["quality_flags"])
        self.assertEqual(state["source"]["t_max_s"], 62)
        self.assertEqual(state["events"][0]["category"], "InstallResult")

    def test_cursor_is_clamped_to_the_recorded_range(self):
        state = build_state(journals(), TOPO, mode="replay", cursor=1e9)
        self.assertEqual(state["source"]["cursor_s"], 62)

    def test_failed_install_does_not_change_the_active_branch(self):
        data = journals()
        data["installs"][1]["status"] = "FAILED"
        self.assertEqual(build_state(data, TOPO, mode="live")["active"]["branch"], "A")

    def test_branch_of(self):
        self.assertEqual(branch_of(PATH_A), "A")
        self.assertEqual(branch_of(PATH_B), "B")
        self.assertIsNone(branch_of(None))


class JournalReaderTest(unittest.TestCase):
    def test_skips_incomplete_last_line_and_rereads_on_growth(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "route-decisions.jsonl"
            path.write_text('{"decision_time": 1}\n{"decision_ti', encoding="utf-8")
            reader = JournalReader(Path(tmp))
            self.assertEqual(len(reader.read("decisions")), 1)
            path.write_text('{"decision_time": 1}\n{"decision_time": 2}\n', encoding="utf-8")
            self.assertEqual(len(reader.read("decisions")), 2)
            self.assertEqual(reader.read("metrics"), [])


class EventsLocationTest(unittest.TestCase):
    """Port up/down events may live outside the run folder (P11_EVENTS_OUT)."""

    PORT_DOWN = '{"t_monotonic_s": 60.3, "event": "port_status", "switch": "s4", "port_no": 1, "down": true, "arcs": ["L24:s2>s4"]}\n'

    def test_events_file_outside_run_dir_is_read(self):
        with TemporaryDirectory() as run, TemporaryDirectory() as elsewhere:
            events = Path(elsewhere) / "collector-events.jsonl"
            events.write_text(self.PORT_DOWN, encoding="utf-8")
            self.assertEqual(JournalReader(Path(run)).read("events"), [])
            reader = JournalReader(Path(run), events_path=events)
            state = build_state(reader.all(), TOPO, mode="live")
            self.assertEqual([(e["category"], e["link"]) for e in state["events"]], [("PortStatus", "L24")])

    def test_cli_takes_events_from_option_or_live_environment(self):
        import tools.dashboard_api as bridge

        seen = {}

        class FakeServer:
            def __init__(self, address, reader, mode):
                seen["events"] = reader.paths["events"]

            def serve_forever(self):
                pass

        with TemporaryDirectory() as run, patch.object(bridge, "DashboardServer", FakeServer), \
                redirect_stdout(io.StringIO()):
            with patch.dict(os.environ, {"P11_EVENTS_OUT": "from-env.jsonl"}):
                os.environ.pop("P11_EVAL_OUTPUT_DIR", None)
                bridge.main(["--run-dir", run, "--live"])
                self.assertEqual(seen["events"], Path("from-env.jsonl"))
                bridge.main(["--run-dir", run, "--live", "--events", "from-option.jsonl"])
                self.assertEqual(seen["events"], Path("from-option.jsonl"))
                # a replay ignores a leftover export and keeps the recorded run's own file
                bridge.main(["--run-dir", run])
                self.assertEqual(seen["events"], Path(run) / "events.jsonl")
                bridge.main(["--run-dir", run, "--events", "from-option.jsonl"])
                self.assertEqual(seen["events"], Path("from-option.jsonl"))
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("P11_EVENTS_OUT", None)
                bridge.main(["--run-dir", run, "--live"])
                self.assertEqual(seen["events"], Path(run) / "events.jsonl")


class RecordedRunTest(unittest.TestCase):
    """The EVA-02 pilot (profile D) cuts L24 at 60 s and restores it at 120 s."""

    @classmethod
    def setUpClass(cls):
        cls.data = JournalReader(DEFAULT_RUN).all()

    def test_pilot_fails_over_to_b_during_the_cut(self):
        state = build_state(self.data, TOPO, mode="replay", cursor=90)
        self.assertEqual(state["source"]["run_id"], "B1-Q-D-r03")
        self.assertEqual(state["active"]["branch"], "B")
        down = {m["entity_id"] for m in state["metrics"] if "link_down" in m["quality_flags"]}
        self.assertEqual(down, {"s2->s4", "s4->s2"})
        self.assertEqual(len(state["metrics"]), 8)

    def test_state_is_strict_json(self):
        json.dumps(build_state(self.data, TOPO, mode="replay"), allow_nan=False)

    def test_campaign_matches_status_file(self):
        campaign = campaign_state()
        self.assertEqual(campaign["completed_runs"], 150)
        self.assertEqual(sum(b["new_runs"] for b in campaign["batches"]), 150)
        self.assertTrue(campaign["comparisons"])
        for row in campaign["comparisons"]:
            for key in ("candidate_median", "reference_median", "median_paired_delta"):
                self.assertTrue(row[key] is None or isinstance(row[key], (int, float)), (key, row[key]))


class HttpTest(unittest.TestCase):
    def test_endpoints(self):
        server = DashboardServer(("127.0.0.1", 0), JournalReader(DEFAULT_RUN), "replay")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            with urllib.request.urlopen(f"{base}/api/health") as response:
                self.assertEqual(json.load(response)["mode"], "replay")
            with urllib.request.urlopen(f"{base}/api/state?t=70") as response:
                self.assertEqual(json.load(response)["source"]["cursor_s"], 70)
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(f"{base}/api/state?t=abc")
            self.assertEqual(error.exception.code, 400)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
