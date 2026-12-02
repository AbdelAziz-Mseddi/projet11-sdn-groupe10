"""Unit checks for EVA-02's Mininet hook adapter (no Mininet is launched)."""

import hashlib
import json
import os
from pathlib import Path
import socket
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from evaluation.runner import mininet_d_adapter as adapter


class MininetDAdapterTests(unittest.TestCase):
    def context(self, raw: Path) -> dict[str, str]:
        digest = hashlib.sha256(adapter.CATALOGUE.read_bytes()).hexdigest()[:16]
        return {
            "EVAL_RUN_ID": "adapter-unit-run",
            "P11_RUN_ID": "adapter-unit-run",
            "EVAL_RAW_DIR": str(raw),
            "EVAL_CONFIG_HASH": f"sha256:{digest}",
            "EVAL_STRATEGY": "Q",
        }

    def test_run_context_requires_plan_hash_to_match_topology(self):
        with tempfile.TemporaryDirectory() as directory:
            env = self.context(Path(directory))
            run_id, raw, config_hash, catalogue = adapter._run_context(env)
        self.assertEqual(run_id, "adapter-unit-run")
        self.assertEqual(raw, Path(directory).resolve())
        self.assertEqual(config_hash, env["EVAL_CONFIG_HASH"])
        self.assertEqual(catalogue["_strategy"], "Q")

    def test_run_context_rejects_a_stale_plan_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            env = self.context(Path(directory))
            env["EVAL_CONFIG_HASH"] = "sha256:stale"
            with self.assertRaisesRegex(RuntimeError, "does not match topology"):
                adapter._run_context(env)

    def test_wait_for_initial_route_requires_success_for_this_run_and_config(self):
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory)
            env = self.context(raw)
            wrong_run = {
                "run_id": "another-run", "config_hash": env["EVAL_CONFIG_HASH"],
                "flow_id": "h1-h2", "status": "SUCCESS",
                "active_paths": {"aller": ["h1", "h2"], "retour": ["h2", "h1"]},
            }
            failed = {
                **wrong_run, "run_id": env["EVAL_RUN_ID"], "status": "UNAVAILABLE",
            }
            wrong_config = {
                **failed, "config_hash": "sha256:other",
                "status": "SUCCESS", "active_generation": 2,
            }
            ready = {
                **failed, "status": "SUCCESS", "active_generation": 1,
            }
            (raw / "install-results.jsonl").write_text(
                "\n".join(
                    json.dumps(record) for record in (wrong_run, wrong_config, failed, ready)
                ) + "\n",
                encoding="utf-8",
            )

            result = adapter._wait_for_initial_route(
                raw, env["EVAL_RUN_ID"], env["EVAL_CONFIG_HASH"], timeout_s=0.1
            )

        self.assertEqual(result, ready)

    def test_wait_for_initial_route_times_out_without_an_active_path(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(adapter.time, "sleep"):
            with self.assertRaisesRegex(RuntimeError, "did not install an initial h1-h2 route"):
                adapter._wait_for_initial_route(
                    Path(directory), "adapter-unit-run", "sha256:expected", timeout_s=0
                )

    def test_stop_propagates_failed_owner_status_when_socket_is_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory)
            env = self.context(raw)
            (raw / adapter.OWNER_STATUS).write_text(
                json.dumps({"status": "failed", "error": "simulated owner crash"}),
                encoding="utf-8",
            )
            with patch.object(adapter, "_require_root"), \
                    patch.object(adapter, "_run_context", return_value=(
                        env["EVAL_RUN_ID"], raw, env["EVAL_CONFIG_HASH"], {},
                    )), \
                    patch.object(adapter, "_socket_path", return_value=raw / "missing.sock"):
                with self.assertRaisesRegex(RuntimeError, "simulated owner crash"):
                    adapter.stop()

    def test_stop_allows_no_owner_state_when_start_failed_before_owner_start(self):
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory)
            env = self.context(raw)
            with patch.object(adapter, "_require_root"), \
                    patch.object(adapter, "_run_context", return_value=(
                        env["EVAL_RUN_ID"], raw, env["EVAL_CONFIG_HASH"], {},
                    )), \
                    patch.object(adapter, "_socket_path", return_value=raw / "missing.sock"):
                adapter.stop()

    def test_socket_path_is_short_and_keyed_by_run_id(self):
        first = adapter._socket_path("a" * 1000)
        if os.name == "posix":
            self.assertLess(len(str(first)), 104)
        self.assertEqual(first, adapter._socket_path("a" * 1000))
        self.assertNotEqual(first, adapter._socket_path("another-run"))

    @unittest.skipUnless(hasattr(socket, "AF_UNIX"), "Unix-domain sockets are required by the VM adapter")
    def test_control_request_uses_run_id_and_surfaces_owner_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "adapter.sock"
            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            server.bind(str(path))
            server.listen(1)

            def reply():
                connection, _ = server.accept()
                with connection:
                    request = json.loads(connection.makefile("rb").readline())
                    self.assertEqual(request, {"run_id": "unit", "command": "down"})
                    connection.sendall(b'{"ok":false,"error":"transition rejected"}\n')

            thread = Thread(target=reply)
            thread.start()
            with patch.object(adapter, "_socket_path", return_value=path):
                with self.assertRaisesRegex(RuntimeError, "transition rejected"):
                    adapter._request("unit", "down")
            thread.join(timeout=2)
            server.close()
            self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
