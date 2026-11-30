"""CTL-05 / EVA-02 · Shared time origin P11_T0_MONOTONIC_S."""

import unittest

from controller.collector.clock import ClockError, resolve_t0


class ResolveT0Test(unittest.TestCase):
    def test_without_variable_uses_collector_start(self):
        self.assertEqual(resolve_t0(None, 500.0), (500.0, "collector"))
        self.assertEqual(resolve_t0("  ", 500.0), (500.0, "collector"))

    def test_with_variable_uses_runner_origin(self):
        # runner started 12.5 s before the collector: snapshots count from the runner's t0
        self.assertEqual(resolve_t0(repr(487.5), 500.0), (487.5, "runner"))

    def test_runner_repr_round_trips_exactly(self):
        t0 = 123456.78901234567
        self.assertEqual(resolve_t0(repr(t0), t0 + 1.0)[0], t0)

    def test_invalid_values_stop_the_collector(self):
        for value in ("abc", "nan", "inf", "-1"):
            with self.subTest(value=value), self.assertRaises(ClockError):
                resolve_t0(value, 500.0)

    def test_future_origin_is_rejected(self):
        with self.assertRaises(ClockError):
            resolve_t0("600", 500.0)


if __name__ == "__main__":
    unittest.main()
