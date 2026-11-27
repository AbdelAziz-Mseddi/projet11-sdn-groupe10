"""CTL-05 · SYNTHETIC end-to-end check: real OS-Ken collector + fake OF1.3 switches.

Not a lab result.  It proves the chain handshake -> stats -> probes -> port
status -> MetricSnapshot -> ctl05_check on two scenarios:

1. L24 cut and restored: verdict ``expected_failure``;
2. all switches stop answering stats: verdict ``global_collection_failure``.

Needs ``os-ken`` installed; skipped otherwise.  About 40 s.
"""

from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ctl05_check import evaluate, load  # noqa: E402
from fake_of13_lab import FakeLab  # noqa: E402

try:
    import os_ken  # noqa: F401
    HAVE_OSKEN = True
except ImportError:
    HAVE_OSKEN = False


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipUnless(HAVE_OSKEN, "os-ken not installed")
class Ctl05SyntheticTest(unittest.TestCase):
    def run_scenario(self, name, action, at_s, end_s, total_s):
        tmp = Path(tempfile.mkdtemp(prefix=f"ctl05-{name}-"))
        port = free_port()
        env = dict(os.environ, P11_RUN_ID=f"synthetic-ctl05-{name}", P11_METRICS_OUT=str(tmp / "metrics.jsonl"))
        ctrl = subprocess.Popen(
            [sys.executable, "-m", "controller.collector.run", "--port", str(port)],
            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            time.sleep(1.5)
            t0 = time.monotonic()
            lab = FakeLab(ROOT / "config" / "topology.json")
            lab.start(port=port)
            time.sleep(at_s)
            action(lab)
            cut_at = time.monotonic() - t0
            time.sleep(end_s - at_s)
            if name == "cut":
                lab.restore("L24")
            restore_at = time.monotonic() - t0
            time.sleep(total_s - end_s)
        finally:
            ctrl.terminate()
            ctrl.wait(timeout=10)
        records = load(tmp / "metrics.jsonl")
        # t_monotonic_s counts from controller start (~1.5 s before t0)
        offset = 1.5
        return evaluate(records, cut_at + offset, restore_at + offset)

    def test_l24_cut_is_an_expected_failure(self):
        summary = self.run_scenario("cut", lambda lab: lab.cut("L24"), 8, 18, 26)
        self.assertEqual(summary["verdict"], "expected_failure", summary)
        self.assertEqual(summary["other_valid_ratio"], 1.0, summary)

    def test_silent_switches_are_a_global_failure(self):
        summary = self.run_scenario("freeze", lambda lab: lab.freeze(), 8, 16, 17)
        self.assertEqual(summary["verdict"], "global_collection_failure", summary)
        self.assertGreater(summary["other_with_global_flags"], 0, summary)


if __name__ == "__main__":
    unittest.main()
