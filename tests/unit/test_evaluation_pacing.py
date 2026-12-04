import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from evaluation.runner import scenario


class PacingTest(unittest.TestCase):
    def test_short_wakeup_delays_do_not_accumulate_as_rate_loss(self):
        now = 10.0

        def sleep(seconds):
            nonlocal now
            now += seconds + .00025

        def sendto(payload, address):
            nonlocal now
            now += .000012
            return len(payload)

        with TemporaryDirectory() as temporary, patch.object(scenario.time, "monotonic", lambda: now), \
                patch.object(scenario.time, "sleep", sleep), patch.object(scenario.socket, "socket") as socket:
            socket.return_value.__enter__.return_value.sendto.side_effect = sendto
            receipt = Path(temporary) / "traffic.jsonl"
            scenario._send("127.0.0.1", "F6", 10, [(0, 1)], receipt)
            row = json.loads(receipt.read_text())
        self.assertAlmostEqual(row["sent_packets"] * 128 * 8, 6_000_000, delta=60_000)
