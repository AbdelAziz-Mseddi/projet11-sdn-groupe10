"""CTL-03 · Probe format, matching, corrected delay, loss and calibration (synthetic)."""

import unittest

from controller.collector.probes import (
    PROBE_FRAME_BYTES,
    EchoTracker,
    ProbeFormatError,
    ProbeTracker,
    calibration_report,
    decode_payload,
    encode_payload,
)

ARCS = ("L12:s1>s2", "L12:s2>s1", "L13:s1>s3")


class FormatTest(unittest.TestCase):
    def test_roundtrip_and_size(self):
        payload = encode_payload(2, 0xDEADBEEF, 41)
        self.assertEqual(len(payload) + 14, PROBE_FRAME_BYTES)
        self.assertEqual(decode_payload(payload), (2, 0xDEADBEEF, 41))

    def test_foreign_payload_rejected(self):
        with self.assertRaises(ProbeFormatError):
            decode_payload(b"\x00" * 50)


class TrackerTest(unittest.TestCase):
    def setUp(self):
        self.tracker = ProbeTracker(arc_ids=ARCS, nonce=7, timeout_s=1.0)

    def _send(self, arc, t):
        return self.tracker.next_probe(arc, t)

    def test_corrected_one_way_delay(self):
        _, payload = self._send("L12:s1>s2", 10.0)
        # 0.6 ms + 0.4 ms of controller legs (RTT/2 each) + 2 ms link
        self.tracker.on_packet_in(payload, 10.0 + 0.003, rtt_src=0.0012, rtt_dst=0.0008)
        win = self.tracker.window("L12:s1>s2", 10.5, 12.5)
        self.assertAlmostEqual(win.delay_ms, 2.0, places=6)
        self.assertEqual((win.sent_due, win.received, win.loss_ratio), (1, 1, 0.0))

    def test_loss_counts_only_matured_probes(self):
        payloads = [self._send("L12:s1>s2", t)[1] for t in (10.0, 10.5, 11.0, 11.5)]
        for p, t in zip(payloads[:2], (10.002, 10.502)):
            self.tracker.on_packet_in(p, t, 0.0, 0.0)
        # window (10.5, 12.5]: due = probes sent in (9.5, 11.5] -> 4 probes
        win = self.tracker.window("L12:s1>s2", 10.5, 12.5)
        self.assertEqual((win.sent_due, win.received), (4, 2))
        self.assertAlmostEqual(win.loss_ratio, 0.5)
        # probe sent at 11.5 is still in flight for window ending at 12.0
        self.assertEqual(self.tracker.window("L12:s1>s2", 10.0, 12.0).sent_due, 3)

    def test_late_duplicate_and_foreign_probes(self):
        _, p = self._send("L13:s1>s3", 0.0)
        self.tracker.on_packet_in(p, 1.5, 0.0, 0.0)  # after 1 s timeout -> lost
        self.assertIsNone(self.tracker.on_packet_in(p, 1.6, 0.0, 0.0))  # duplicate
        other_run = ProbeTracker(arc_ids=ARCS, nonce=8)
        _, foreign = other_run.next_probe("L13:s1>s3", 0.0)
        self.assertIsNone(self.tracker.on_packet_in(foreign, 0.1, 0.0, 0.0))
        win = self.tracker.window("L13:s1>s3", 0.0, 2.0)
        self.assertEqual((win.loss_ratio, win.delay_ms), (1.0, None))
        self.assertIn("probes_all_lost", win.flags)

    def test_missing_echo_gives_no_delay_but_loss(self):
        _, p = self._send("L12:s2>s1", 5.0)
        self.tracker.on_packet_in(p, 5.003, None, 0.001)
        win = self.tracker.window("L12:s2>s1", 4.5, 6.5)
        self.assertIsNone(win.delay_ms)
        self.assertEqual(win.loss_ratio, 0.0)
        self.assertIn("echo_missing", win.flags)

    def test_no_probe_due(self):
        self.assertEqual(self.tracker.window("L12:s1>s2", 0.0, 2.0).flags, ("no_probe_due",))

    def test_offset_applied_and_never_negative(self):
        tracker = ProbeTracker(arc_ids=ARCS, nonce=1, offsets_ms={"L12:s1>s2": 0.5})
        _, p = tracker.next_probe("L12:s1>s2", 0.0)
        tracker.on_packet_in(p, 0.0003, 0.0, 0.0)
        self.assertEqual(tracker.window("L12:s1>s2", 0.0, 2.0).delay_ms, 0.0)


class EchoTest(unittest.TestCase):
    def test_minimum_and_expiry(self):
        echo = EchoTracker(max_age_s=5.0)
        for token, (t, rtt) in enumerate([(0.0, 0.001), (1.0, 0.003), (2.0, 0.002)]):
            echo.sent(1, token, t)
            echo.received(1, token, t + rtt)
        self.assertAlmostEqual(echo.rtt(1, 3.0), 0.001)  # least delayed leg
        self.assertIsNone(echo.rtt(1, 20.0))
        self.assertIsNone(echo.received(1, 99, 1.0))


class CalibrationTest(unittest.TestCase):
    def test_bias_against_profile(self):
        samples = [("L12:s1>s2", d) for d in (2.2, 2.3, 2.1)] + [("L13:s1>s3", 5.1)]
        report = calibration_report(samples, {"L12:s1>s2": 2.0, "L13:s1>s3": 5.0, "L34:s3>s4": 5.0})
        self.assertAlmostEqual(report["L12:s1>s2"]["bias_ms"], 0.2)
        self.assertEqual(report["L34:s3>s4"]["n"], 0)


if __name__ == "__main__":
    unittest.main()
