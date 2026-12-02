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
