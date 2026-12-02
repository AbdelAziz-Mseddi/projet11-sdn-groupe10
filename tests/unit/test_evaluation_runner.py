"""Regression checks for EVA runner completion and dataset split integrity."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class EvaluationRunnerTests(unittest.TestCase):
    def run_fake_pilot(self, mode: str = "valid") -> dict:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            plan = temp / "plan.json"
            results = temp / "runs"
            plan.write_text(json.dumps({
                "timeline_s": {"event": [0.01, 0.02]},
                "runs": [{
                    "run_id": "pilot", "config_hash": "sha256:test",
                    "strategy": "Q", "profile": "N", "duration_s": 0.04,
                }],
            }), encoding="utf-8")

            inventory_config_hash = "sha256:wrong" if mode == "wrong_inventory_hash" else "sha256:test"
            metric_config_hash = "sha256:wrong" if mode == "wrong_metric_hash" else "sha256:test"
            inventory_write = (
                "p.write_bytes(bytes([255]))" if mode == "invalid_inventory_utf8" else
                "p.write_text(json.dumps({'ok': True, 'run_id': os.environ['P11_RUN_ID'], "
                + repr("config_hash") + ": " + repr(inventory_config_hash) + "}))"
                if mode != "missing_outputs" else "pass"
            )
            metrics_write = (
                "m.write_bytes(bytes([255]))" if mode == "invalid_metrics_utf8" else
                "record={'schema_version':'collective-1.1','run_id':os.environ['P11_RUN_ID'],"
                + "'config_hash':" + repr(metric_config_hash) + ",'entity_id':'L12:s1>s2','link_id':'L12',"
                + "'direction':'s1>s2','t_monotonic_s':0,'window_s':2,'data_bps':0,'data_pps':0,"
                + "'mean_packet_bytes':None,'flow_bps':0,'delay_ms':None,'utilization':None,"
                + "'loss_ratio':None,'data_valid':True,'qos_valid':False,'valid':False,"
                + "'quality_flags':['empty_window']}; m.write_text(json.dumps(record)+'\\n')"
                if mode not in {"missing_outputs", "invalid_metrics_utf8"} else "pass"
            )
            start_code = "import json, os, pathlib; p=pathlib.Path(os.environ['P11_INVENTORY_OUT']); " \
                + "m=pathlib.Path(os.environ['P11_METRICS_OUT']); " + inventory_write + "; " + metrics_write
            clean_profile = "import os; assert 'EVAL_PROFILE' not in os.environ; "
            shared_clock = (
                "assert float(os.environ['P11_T0_MONOTONIC_S']) > 0; "
                "assert os.environ['P11_T0_MONOTONIC_S'] == os.environ['EVAL_T0_MONOTONIC_S']"
            )
            shared_duration = "assert os.environ['EVAL_DURATION_S'] == '0.04'"
            stop_code = clean_profile + shared_clock
            if mode == "owner_failed_no_socket":
                stop_code = (
                    "import json, os, pathlib; "
                    "from evaluation.runner import mininet_d_adapter as a; "
                    "raw=pathlib.Path(os.environ['EVAL_RAW_DIR']); "
                    "(raw/a.OWNER_STATUS).write_text(json.dumps({"
                    "'status':'failed','error':'simulated owner crash'})); "
                    "a._require_root=lambda: None; "
                    "a._run_context=lambda: (os.environ['EVAL_RUN_ID'], raw, "
                    "os.environ['EVAL_CONFIG_HASH'], {}); "
                    "a._socket_path=lambda run_id: raw/'missing.sock'; "
                    "a.stop()"
                )
            hooks = {
                "prepare": clean_profile + "assert 'P11_T0_MONOTONIC_S' not in os.environ",
                "start": clean_profile + shared_clock + "; " + shared_duration + "; " + start_code,
                "inject": "import os; assert os.environ['EVAL_PROFILE'] == 'N'; " + shared_clock,
                "recover": clean_profile + shared_clock,
                "stop": stop_code,
            }
            command = [sys.executable, "-m", "evaluation.runner.run",
                       "--plan", str(plan), "--results", str(results), "--run-id", "pilot"]
            for name, code in hooks.items():
                command.extend([f"--{name}-command", shlex.join([sys.executable, "-c", code])])
            completed = subprocess.run(
                command, cwd=ROOT, text=True, capture_output=True,
                env={**os.environ, "EVAL_PROFILE": "ambient", "P11_T0_MONOTONIC_S": "-1"},
            )
            self.assertEqual(completed.returncode, 0 if mode == "valid" else 1, completed.stderr)
            return json.loads((results / "pilot" / "manifest.json").read_text(encoding="utf-8"))

    def test_cli_pilot_completes_only_with_valid_collection_outputs(self):
        manifest = self.run_fake_pilot()
        self.assertEqual(manifest["status"], "completed")

    def test_cli_pilot_archives_missing_collection_outputs_as_failure(self):
        manifest = self.run_fake_pilot("missing_outputs")
        self.assertEqual(manifest["status"], "failed_validation")
        self.assertTrue(manifest["validation_errors"])

    def test_cli_rejects_metric_snapshot_with_different_config_hash(self):
        manifest = self.run_fake_pilot("wrong_metric_hash")
        self.assertEqual(manifest["status"], "failed_validation")
        self.assertTrue(any("MetricSnapshot 1: config_hash" in error
                            for error in manifest["validation_errors"]))

    def test_cli_rejects_inventory_with_different_config_hash(self):
        manifest = self.run_fake_pilot("wrong_inventory_hash")
        self.assertEqual(manifest["status"], "failed_validation")
        self.assertTrue(any("config_hash de l’inventaire" in error
                            for error in manifest["validation_errors"]))

    def test_cli_archives_invalid_utf8_inventory_as_validation_failure(self):
        manifest = self.run_fake_pilot("invalid_inventory_utf8")
        self.assertEqual(manifest["status"], "failed_validation")
        self.assertTrue(manifest["validation_errors"])

    def test_cli_archives_invalid_utf8_metrics_as_validation_failure(self):
        manifest = self.run_fake_pilot("invalid_metrics_utf8")
        self.assertEqual(manifest["status"], "failed_validation")
        self.assertTrue(manifest["validation_errors"])

    def test_cli_fails_cleanup_when_owner_failed_and_socket_is_missing(self):
        manifest = self.run_fake_pilot("owner_failed_no_socket")
        self.assertEqual(manifest["status"], "failed_cleanup")
        self.assertIn("simulated owner crash", manifest["cleanup_error"])


if __name__ == "__main__":
    unittest.main()
