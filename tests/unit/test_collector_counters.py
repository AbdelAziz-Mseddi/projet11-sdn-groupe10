"""CTL-02 · Deltas, units, probe removal and flow_bps (synthetic counters)."""

import unittest

from controller.collector.counters import (
    arc_flow_baseline,
    FlowSample,
    PortSample,
    ProbeLedger,
    entries_for_arc,
    flow_rate,
    is_service_flow,
    port_rate,
)


class PortRateTest(unittest.TestCase):
    def test_bits_per_second_from_switch_duration(self):
        prev = PortSample(t_rx=10.0, tx_bytes=1_000, tx_packets=10, duration_s=100.0)
        cur = PortSample(t_rx=12.3, tx_bytes=251_000, tx_packets=260, duration_s=102.0)  # reply jitter ignored
        rate = port_rate(prev, cur)
        self.assertAlmostEqual(rate.data_bps, 8 * 250_000 / 2.0)
        self.assertAlmostEqual(rate.data_pps, 125.0)
        self.assertAlmostEqual(rate.mean_packet_bytes, 1000.0)
        self.assertEqual(rate.flags, ())

    def test_probe_bytes_are_removed(self):
        prev = PortSample(0, 0, 0, 0.0)
        cur = PortSample(2, 64 * 4 + 1500 * 10, 14, 2.0)
        rate = port_rate(prev, cur, probe_bytes=64 * 4, probe_packets=4)
        self.assertAlmostEqual(rate.data_bps, 8 * 15_000 / 2.0)
        self.assertAlmostEqual(rate.mean_packet_bytes, 1500.0)

    def test_empty_window_is_a_valid_zero(self):
        prev = PortSample(0, 5_000, 5, 10.0)
        cur = PortSample(2, 5_000 + 128, 7, 12.0)  # only the two probes went out
        rate = port_rate(prev, cur, probe_bytes=128, probe_packets=2)
        self.assertTrue(rate.valid)
        self.assertEqual(rate.data_bps, 0.0)
        self.assertIsNone(rate.mean_packet_bytes)
        self.assertIn("empty_window", rate.flags)

    def test_replaced_counter_is_not_zero(self):
        prev = PortSample(0, 9_000_000, 9_000, 500.0)
        cur = PortSample(2, 1_200, 3, 1.5)  # port recreated: counters and duration restart
        rate = port_rate(prev, cur)
        self.assertFalse(rate.valid)
        self.assertIsNone(rate.data_bps)
        self.assertEqual(rate.flags, ("counter_replaced",))

    def test_no_baseline_and_same_sample(self):
        cur = PortSample(0, 10, 1, 1.0)
        self.assertEqual(port_rate(None, cur).flags, ("no_baseline",))
        self.assertEqual(port_rate(cur, cur).flags, ("no_new_sample",))

    def test_probes_dropped_before_leaving_port(self):
        prev = PortSample(0, 0, 0, 0.0)
        cur = PortSample(2, 0, 0, 2.0)
        rate = port_rate(prev, cur, probe_bytes=256, probe_packets=4)
        self.assertEqual(rate.data_bps, 0.0)
        self.assertIn("probe_overhead_exceeds_tx", rate.flags)


class FlowRateTest(unittest.TestCase):
    key_tcp = (0, 400, 0, (("ip_proto", "6"),))
    key_udp = (0, 400, 0, (("ip_proto", "17"),))

    def test_sum_of_service_entries(self):
        prev = {self.key_tcp: FlowSample(self.key_tcp, 1_000, 1, 50.0), self.key_udp: FlowSample(self.key_udp, 0, 0, 50.0)}
        cur = {self.key_tcp: FlowSample(self.key_tcp, 101_000, 70, 52.0), self.key_udp: FlowSample(self.key_udp, 25_000, 20, 52.0)}
        self.assertAlmostEqual(flow_rate(prev, cur, 2.0).flow_bps, 8 * 125_000 / 2.0)

    def test_flow_rate_uses_entry_interval_not_port_interval(self):
        # RSK-04 review: 5 Mbit/s service, flow reply covers 1.52 s while the
        # port interval is 2.0 s -> the old code reported 0.76 x the real rate.
        key = self.key_tcp
        prev = {key: FlowSample(key, 1_000_000, 800, 50.00)}
        cur = {key: FlowSample(key, 1_000_000 + 950_000, 1_430, 51.52)}  # 5 Mbit/s over 1.52 s
        fr = flow_rate(prev, cur, 2.0)
        self.assertAlmostEqual(fr.flow_bps, 5_000_000.0)

    def test_entries_with_different_intervals_are_summed_as_rates(self):
        a, b = self.key_tcp, self.key_udp
        prev = {a: FlowSample(a, 0, 0, 10.0), b: FlowSample(b, 0, 0, 10.0)}
        cur = {a: FlowSample(a, 250_000, 0, 12.0), b: FlowSample(b, 150_000, 0, 11.5)}
        self.assertAlmostEqual(flow_rate(prev, cur, 2.0).flow_bps, 1_000_000.0 + 800_000.0)

    def test_entry_installed_at_end_of_window_does_not_spike(self):
        # INT-02 lab run: route change, new entry 0.03 s old with 31 kB
        key = self.key_tcp
        fr = flow_rate({}, {key: FlowSample(key, 31_250, 25, 0.03)}, 2.0)
        self.assertAlmostEqual(fr.flow_bps, 125_000.0)  # not 8.3 Mbit/s
        self.assertLess(fr.flow_bps, 5_000_000)

    def test_readded_rule_keeps_counter_and_restarts_age(self):
        # INT-02 lab run: at 288 s the re-added rule still carries ~181 MB of the
        # whole run; only the 2 s difference is service traffic.
        key = ("table0", 400, "match")
        prev = {key: FlowSample(key, 180_000_000, 0, 286.0)}
        cur = {key: FlowSample(key, 181_250_000, 0, 0.05)}  # age restarted, bytes kept
        fr = flow_rate(prev, cur, 2.0)
        self.assertAlmostEqual(fr.flow_bps, 5_000_000.0)
        self.assertIn("flow_entry_readded", fr.flags)

    def test_really_new_rule_with_same_match_resets_counter(self):
        key = ("table0", 400, "match")
        prev = {key: FlowSample(key, 9_000_000, 0, 100.0)}
        cur = {key: FlowSample(key, 500_000, 0, 0.8)}
        fr = flow_rate(prev, cur, 2.0)
        self.assertAlmostEqual(fr.flow_bps, 2_000_000.0)
        self.assertIn("flow_entry_new", fr.flags)

    def test_same_entry_sample_twice_is_unknown(self):
        key = self.key_tcp
        same = {key: FlowSample(key, 10, 1, 5.0)}
        fr = flow_rate(same, same, 2.0)
        self.assertIsNone(fr.flow_bps)
        self.assertEqual(fr.flags, ("flow_no_new_sample",))

    def test_service_on_other_branch_is_measured_zero(self):
        fr = flow_rate({}, {}, 2.0)
        self.assertEqual(fr.flow_bps, 0.0)
        self.assertIn("service_not_on_arc", fr.flags)

    def test_new_generation_entry_counts_since_install(self):
        cur = {self.key_tcp: FlowSample(self.key_tcp, 40_000, 30, 0.8)}
        fr = flow_rate({}, cur, 2.0)
        # all its bytes arrived inside this 2 s window: averaged like data_bps
        self.assertAlmostEqual(fr.flow_bps, 8 * 40_000 / 2.0)
        self.assertIn("flow_entry_new", fr.flags)

    def test_unbaselined_or_replaced_entry_is_unknown(self):
        old_entry = {self.key_tcp: FlowSample(self.key_tcp, 40_000, 30, 30.0)}
        self.assertIsNone(flow_rate({}, old_entry, 2.0).flow_bps)
        prev = {self.key_tcp: FlowSample(self.key_tcp, 90_000, 30, 30.0)}
        self.assertIsNone(flow_rate(prev, old_entry, 2.0).flow_bps)

    def test_classifier_keeps_only_service_pair_on_arc_port(self):
        is_service = is_service_flow(("10.11.0.11", "10.11.0.12"))
        s = lambda k: FlowSample(k, 0, 0, 1.0)  # noqa: E731
        flows = [
            ({"ipv4_src": "10.11.0.11", "ipv4_dst": "10.11.0.12"}, 2, s("svc")),
            ({"ipv4_src": "10.11.0.13", "ipv4_dst": "10.11.0.14"}, 2, s("fixed")),
            ({"eth_type": 0x88B5, "in_port": 1}, 0xFFFFFFFD, s("probe")),
            ({"ipv4_src": "10.11.0.11", "ipv4_dst": "10.11.0.12"}, 3, s("other_port")),
        ]
        self.assertEqual(set(entries_for_arc(flows, 2, is_service)), {"svc"})


class LedgerTest(unittest.TestCase):
    def test_between_is_half_open(self):
        ledger = ProbeLedger()
        for t in (1.0, 1.5, 2.0, 2.5):
            ledger.record(2, 2, t, 64)
        self.assertEqual(ledger.between(2, 2, 1.0, 2.0), (128, 2))
        self.assertEqual(ledger.between(2, 3, 0.0, 9.0), (0, 0))
        ledger.forget_before(2.0)
        self.assertEqual(ledger.between(2, 2, 0.0, 9.0), (128, 2))


class RouteChangeTest(unittest.TestCase):
    """INT-02 lab run: the h1->h2 rule on s1 moves from port 2 (L12) to port 3
    (L13) at a route change; OVS keeps its 180 MB counter and restarts its age."""

    key = ("t0", 400, "h1->h2")

    def test_rule_moving_to_another_port_is_not_counted_from_zero(self):
        switch_prev = {self.key: FlowSample(self.key, 180_000_000, 0, 286.0)}  # was on port 2
        moved = {self.key: FlowSample(self.key, 181_250_000, 0, 0.05)}          # now on port 3
        # arc s1->s3 (port 3): never had the rule before
        prev_l13 = arc_flow_baseline(switch_prev, set(), moved)
        fr = flow_rate(prev_l13, moved, 2.0)
        self.assertAlmostEqual(fr.flow_bps, 5_000_000.0)  # not 725 Mbit/s
        self.assertIn("flow_entry_readded", fr.flags)
        # arc s1->s2 (port 2): the rule left
        prev_l12 = arc_flow_baseline(switch_prev, {self.key}, {})
        fr12 = flow_rate(prev_l12, {}, 2.0)
        self.assertEqual(fr12.flow_bps, 0.0)
        self.assertIn("flow_entry_removed", fr12.flags)

    def test_first_reply_has_no_baseline(self):
        self.assertIsNone(arc_flow_baseline(None, set(), {}))


if __name__ == "__main__":
    unittest.main()
