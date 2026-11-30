"""RSK-02 · Risk memory: half-life, freeze on silence/invalidity, reset, contract."""

from pathlib import Path
import json
import math
import unittest

from jsonschema import Draft202012Validator

from controller.risk import ContractError, RiskMemory, crossing_time_s

ROOT = Path(__file__).resolve().parents[2]
VALIDATOR = Draft202012Validator(
    json.loads((ROOT / "contracts" / "RiskSnapshot.schema.json").read_text(encoding="utf-8"))
)
ARCS = ["s1->s2", "s2->s1", "s2->s4", "s4->s2", "s1->s3", "s3->s1", "s3->s4", "s4->s3"]
RUN, CFG = "synthetic-rsk02", "synthetic-config"


def anomaly(t, score=0.0, *, confirmed=False, valid=True, entity="s2->s4", role="active",
            detector="threshold", run=RUN):
    return {
        "schema_version": "collective-1.1", "run_id": run, "config_hash": CFG,
        "entity_id": entity, "t_monotonic_s": t, "detector_id": detector,
        "model_version": "threshold-test", "role": role,
        "raw_score": score if valid else None,
        "normalized_score": score if valid else None,
        "confirmed": confirmed, "valid": valid,
    }


def memory(mode="decay", h=30.0, **kw):
    return RiskMemory(ARCS, run_id=RUN, config_hash=CFG, memory_mode=mode, half_life_s=h, **kw)


def calm_until(mem, start, end, step=2.0):
    """Valid, non-confirmed windows every ``step`` s in (start, end]."""
    t = start + step
    snap = None
    while t <= end + 1e-9:
        snap = mem.update(anomaly(t, 0.1), t)
        mem.tick(t)
        t += step
    return snap


class HalfLife(unittest.TestCase):
    def test_0_8_becomes_0_4_after_h_valid_seconds(self):
        for h in (15.0, 30.0, 60.0):
            mem = memory(h=h)
            mem.update(anomaly(60.0, 0.8, confirmed=True), 60.0)
            step = h / math.ceil(h / 2.0)  # windows of at most 2 s that end exactly at H
            snap = calm_until(mem, 60.0, 60.0 + h, step)
            self.assertEqual(snap["risk"], 0.4, h)
            self.assertEqual(snap["last_alert_time"], 60.0)
            self.assertFalse(snap["stale"])

    def test_crossing_0_15_matches_report(self):
        self.assertEqual([round(crossing_time_s(0.8, 0.15, h), 1) for h in (15, 30, 60)], [36.2, 72.5, 144.9])
        for h, first_sample in ((15, 38), (30, 74), (60, 146)):
            mem = memory(h=h)
            mem.update(anomaly(0.0, 0.8, confirmed=True), 0.0)
            t = 0.0
            while mem.state("s2->s4").risk >= 0.15:
                t += 2.0
                mem.update(anomaly(t, 0.0), t)
            self.assertEqual(t, first_sample, h)

    def test_new_alert_raises_the_maximum_only(self):
        mem = memory()
        mem.update(anomaly(2.0, 0.7, confirmed=True), 2.0)
        mem.update(anomaly(4.0, 0.9, confirmed=True), 4.0)
        self.assertEqual(mem.state("s2->s4").risk, 0.9)
        snap = mem.update(anomaly(6.0, 0.65, confirmed=True), 6.0)
        self.assertAlmostEqual(snap["risk"], round(0.9 * 2 ** (-2 / 30), 6))
        self.assertEqual(snap["last_alert_time"], 6.0)

    def test_unconfirmed_high_score_is_not_an_alert(self):
        mem = memory()
        snap = mem.update(anomaly(2.0, 0.95, confirmed=False), 2.0)
        self.assertEqual(snap["risk"], 0.0)
        self.assertIsNone(snap["last_alert_time"])

    def test_persistent_memory_keeps_the_maximum(self):
        mem = memory(mode="persistent", h=None)
        mem.update(anomaly(60.0, 0.8, confirmed=True), 60.0)
        snap = calm_until(mem, 60.0, 300.0)
        self.assertEqual(snap["risk"], 0.8)
        self.assertIsNone(snap["half_life_s"])
        self.assertEqual(snap["memory_mode"], "persistent")


class Freeze(unittest.TestCase):
    def test_silence_is_not_forgotten_retroactively(self):
        mem = memory()
        mem.update(anomaly(60.0, 0.8, confirmed=True), 60.0)
        for t in range(62, 92, 2):  # 30 s of silence, the periodic control still runs
            snaps = {s["entity_id"]: s for s in mem.tick(float(t))}
        self.assertEqual(snaps["s2->s4"]["risk"], 0.8)
        self.assertTrue(snaps["s2->s4"]["stale"])  # > 6 s without a valid observation
        self.assertTrue(snaps["s2->s4"]["valid"])  # an estimate still exists
        self.assertGreater(mem.state("s2->s4").frozen_cycles, 0)
        snap = mem.update(anomaly(92.0, 0.0), 92.0)
        self.assertAlmostEqual(snap["risk"], round(0.8 * 2 ** (-2 / 30), 6))  # one window, not 32 s
        self.assertFalse(snap["stale"])

    def test_silence_without_tick_is_still_bounded_by_one_window(self):
        mem = memory()
        mem.update(anomaly(60.0, 0.8, confirmed=True), 60.0)
        snap = mem.update(anomaly(100.0, 0.0), 100.0)
        self.assertAlmostEqual(snap["risk"], round(0.8 * 2 ** (-2 / 30), 6))

    def test_invalid_windows_freeze_the_risk(self):
        mem = memory()
        mem.update(anomaly(60.0, 0.8, confirmed=True), 60.0)
        for t in range(62, 72, 2):
            snap = mem.update(anomaly(float(t), valid=False), float(t))
            self.assertEqual(snap["risk"], 0.8)
        self.assertEqual(mem.state("s2->s4").invalid_inputs, 5)
        snap = mem.update(anomaly(72.0, 0.0), 72.0)
        self.assertAlmostEqual(snap["risk"], round(0.8 * 2 ** (-2 / 30), 6))

    def test_stale_boundary_is_strictly_more_than_6_s(self):
        mem = memory()
        mem.update(anomaly(10.0, 0.0), 10.0)
        self.assertFalse(mem.snapshot("s2->s4", 16.0)["stale"])
        self.assertTrue(mem.snapshot("s2->s4", 16.01)["stale"])


class StartResetAndContract(unittest.TestCase):
    def test_start_of_run_is_unknown_then_first_sample(self):
        mem = memory()
        snaps = mem.tick(0.0)
        self.assertTrue(all(s["risk"] is None and not s["valid"] for s in snaps))
        self.assertEqual(mem.update(anomaly(2.0, valid=False), 2.0)["risk"], None)
        self.assertEqual(mem.update(anomaly(4.0, 0.3), 4.0)["risk"], 0.0)  # R = A(t)
        for snap in mem.tick(4.0):
            VALIDATOR.validate(snap)

    def test_duplicates_and_old_timestamps_are_ignored_and_recorded(self):
        mem = memory()
        mem.update(anomaly(10.0, 0.8, confirmed=True), 10.0)
        mem.update(anomaly(10.0, 0.0), 10.0)
        mem.update(anomaly(8.0, 0.9, confirmed=True), 10.0)
        self.assertEqual(mem.state("s2->s4").risk, 0.8)
        self.assertEqual([r.reason for r in mem.rejections], ["duplicate", "older_than_previous"])

    def test_reset_forgets_everything(self):
        mem = memory()
        mem.update(anomaly(10.0, 0.8, confirmed=True), 10.0)
        mem.reset("synthetic-rsk02-b", CFG)
        snap = mem.snapshot("s2->s4", 0.0)
        self.assertIsNone(snap["risk"])
        self.assertIsNone(snap["last_alert_time"])
        self.assertEqual(snap["run_id"], "synthetic-rsk02-b")
        with self.assertRaises(ContractError):  # record of the previous run
            mem.update(anomaly(12.0, 0.0), 12.0)

    def test_contract_errors_do_not_mutate(self):
        mem = memory()
        bad = [
            anomaly(2.0, 0.5, confirmed=True),  # confirmed requires > 0.6
            {**anomaly(2.0, valid=False), "normalized_score": 0.2},  # invalid with a score
            anomaly(2.0, 0.1, entity="H1:h1>s1"),  # access link excluded
            anomaly(2.0, 0.1, role="observation"),  # only the active role feeds memory
            {**anomaly(2.0, 0.1), "schema_version": "1.0"},
        ]
        for record in bad:
            with self.assertRaises(ContractError):
                mem.update(record, 2.0)
        self.assertTrue(all(s.risk is None and s.last_input_time is None for s in mem.states.values()))

    def test_active_detector_cannot_change_during_a_run(self):
        mem = memory()
        mem.update(anomaly(2.0, 0.1), 2.0)
        with self.assertRaises(ContractError):
            mem.update(anomaly(4.0, 0.1, detector="iforest"), 4.0)

    def test_arcs_are_independent(self):
        mem = memory()
        mem.update(anomaly(2.0, 0.8, confirmed=True), 2.0)
        mem.update(anomaly(2.0, 0.0, entity="s1->s3"), 2.0)
        self.assertEqual(mem.state("s1->s3").risk, 0.0)
        self.assertEqual(mem.state("s2->s4").risk, 0.8)

    def test_parameters(self):
        with self.assertRaises(ValueError):
            memory(h=0)
        with self.assertRaises(ValueError):
            memory(mode="linear")


if __name__ == "__main__":
    unittest.main()
