"""RSK-01 · QoS cost: report examples reproduced by hand, missing data never zero."""

import unittest

from controller.qos import (
    STATUS_DOWN,
    STATUS_INCOMPLETE,
    STATUS_OK,
    arc_weight,
    catalogue_hash,
    cost_from_metric,
    costs_equal,
    load_transit_arcs,
    path_arcs,
    path_cost,
    qos_cost,
)

CAP = 10_000_000.0
A_ALLER = ["s1->s2", "s2->s4"]
A_RETOUR = ["s4->s2", "s2->s1"]
B_ALLER = ["s1->s3", "s3->s4"]
B_RETOUR = ["s4->s3", "s3->s1"]


def q(delay_ms, *, data_bps=0.0, flow_bps=0.0, loss=0.0):
    return qos_cost(
        data_bps=data_bps, flow_bps=flow_bps, capacity_bps=CAP,
        delay_ms=delay_ms, loss_ratio=loss,
    ).q


def nominal():
    """Profile N of the report: 2 ms on L12/L24, 5 ms on L13/L34, no load or loss."""
    return {
        "s1->s2": q(2), "s2->s1": q(2), "s2->s4": q(2), "s4->s2": q(2),
        "s1->s3": q(5), "s3->s1": q(5), "s3->s4": q(5), "s4->s3": q(5),
    }


def joint(weights, aller, retour):
    return round(path_cost(aller, weights) + path_cost(retour, weights), 6)


class ReportExamples(unittest.TestCase):
    """Table « Vérifier le coût sur des cas simples » of the design report."""

    def test_single_arc_terms(self):
        self.assertEqual(q(2), 0.041)  # 0.001 + 0.4 * 2/20
        self.assertEqual(q(5), 0.101)  # 0.001 + 0.4 * 5/20

    def test_nominal_branch_costs(self):
        w = nominal()
        self.assertEqual(path_cost(A_ALLER, w), 0.082)
        self.assertEqual(path_cost(B_ALLER, w), 0.202)
        self.assertEqual(joint(w, A_ALLER, A_RETOUR), 0.164)
        self.assertEqual(joint(w, B_ALLER, B_RETOUR), 0.404)

    def test_f6_external_load_without_the_service(self):
        w = nominal()
        # 3 ms, u = 0.6 of external load; the 1 Mbit/s service is removed.
        w["s2->s4"] = q(3, data_bps=7_000_000, flow_bps=1_000_000)
        self.assertEqual(w["s2->s4"], 0.241)
        self.assertEqual(path_cost(A_ALLER, w), 0.282)
        self.assertEqual(joint(w, A_ALLER, A_RETOUR), 0.364)
        self.assertEqual(joint(w, B_ALLER, B_RETOUR), 0.404)  # joint cost still favours A

    def test_f12_saturated_and_lossy(self):
        w = nominal()
        w["s2->s4"] = q(18, data_bps=10_000_000, flow_bps=0, loss=0.15)
        self.assertEqual(path_cost(A_ALLER, w), 1.002)
        ja, jb = joint(w, A_ALLER, A_RETOUR), joint(w, B_ALLER, B_RETOUR)
        self.assertEqual(ja, 1.084)
        self.assertAlmostEqual((ja - jb) / ja, 0.627, places=3)

    def test_f6_with_risk_lambda_half(self):
        w_q = nominal()
        w_q["s2->s4"] = q(3, data_bps=6_000_000)
        # Aggregated risk (RSK-03): s1->s2, s2->s4 and s4->s2 carry 0.8.
        r = {arc: 0.0 for arc in w_q}
        r.update({"s1->s2": 0.8, "s2->s4": 0.8, "s4->s2": 0.8})
        w = {arc: arc_weight(w_q[arc], r[arc], 0.5) for arc in w_q}
        ja, jb = joint(w, A_ALLER, A_RETOUR), joint(w, B_ALLER, B_RETOUR)
        self.assertEqual(ja, 1.564)
        self.assertEqual(jb, 0.404)
        self.assertAlmostEqual((ja - jb) / ja, 0.742, places=3)

    def test_return_needs_r_below_0_1331(self):
        """J(A) = 0.164 + 1.5 R against J(B) = 0.404 needs a 10 % gain."""
        for risk, expected in ((0.1330, True), (0.1332, False)):
            w = {a: arc_weight(c, 0.0, 0.5) for a, c in nominal().items()}
            for arc in ("s1->s2", "s2->s4", "s4->s2"):
                w[arc] = arc_weight(nominal()[arc], risk, 0.5)
            ja, jb = joint(w, A_ALLER, A_RETOUR), joint(w, B_ALLER, B_RETOUR)
            self.assertEqual((jb - ja) / jb >= 0.10, expected, (risk, ja))


class MissingValues(unittest.TestCase):
    def test_each_missing_input_gives_no_cost(self):
        base = dict(data_bps=1e6, flow_bps=0.0, capacity_bps=CAP, delay_ms=2.0, loss_ratio=0.0)
        for field in ("data_bps", "flow_bps", "delay_ms", "loss_ratio"):
            result = qos_cost(**{**base, field: None})
            self.assertIsNone(result.q, field)
            self.assertEqual(result.status, STATUS_INCOMPLETE)
            self.assertIn(field, result.missing)

    def test_measured_zero_is_kept(self):
        result = qos_cost(data_bps=0.0, flow_bps=0.0, capacity_bps=CAP, delay_ms=0.0, loss_ratio=0.0)
        self.assertEqual(result.q, 0.001)
        self.assertEqual(result.status, STATUS_OK)

    def test_metric_snapshot_validity_groups(self):
        snap = {
            "data_bps": 2e6, "flow_bps": 1e6, "delay_ms": 2.0, "loss_ratio": 0.0,
            "data_valid": True, "qos_valid": False, "quality_flags": ["probes_all_lost"],
        }
        result = cost_from_metric(snap, CAP)
        self.assertIsNone(result.q)
        self.assertIn("qos_valid", result.missing)
        snap["qos_valid"] = True
        self.assertEqual(cost_from_metric(snap, CAP).q, 0.071)  # 0.001 + 0.04 + 0.3 * 0.1

    def test_link_down_is_not_a_missing_measure(self):
        snap = {"data_valid": False, "qos_valid": False, "quality_flags": ["link_down"]}
        self.assertEqual(cost_from_metric(snap, CAP).status, STATUS_DOWN)

    def test_flow_above_data(self):
        small = qos_cost(data_bps=1_000_000, flow_bps=1_020_000, capacity_bps=CAP, delay_ms=2, loss_ratio=0)
        self.assertEqual(small.u_ext, 0.0)
        self.assertIn("flow_above_data_clipped", small.flags)
        large = qos_cost(data_bps=1_000_000, flow_bps=2_000_000, capacity_bps=CAP, delay_ms=2, loss_ratio=0)
        self.assertIsNone(large.q)
        self.assertIn("flow_exceeds_data", large.flags)
        # Real steady-state jitter (ctl0203-A-01) reaches 6.8 %: still clipped.
        jitter = qos_cost(data_bps=112_784, flow_bps=120_972, capacity_bps=CAP, delay_ms=2, loss_ratio=0)
        self.assertEqual((jitter.status, jitter.u_ext), (STATUS_OK, 0.0))
        # The window where iperf3 stops (35 %) is inconsistent.
        stop = qos_cost(data_bps=2_103_872, flow_bps=3_206_552, capacity_bps=CAP, delay_ms=2, loss_ratio=0)
        self.assertEqual(stop.status, STATUS_INCOMPLETE)

    def test_bounds_and_errors(self):
        r = qos_cost(data_bps=50e6, flow_bps=0, capacity_bps=CAP, delay_ms=500, loss_ratio=1.0)
        self.assertEqual(r.q, 1.001)  # every term clipped to 1
        with self.assertRaises(ValueError):
            qos_cost(data_bps=-1, flow_bps=0, capacity_bps=CAP, delay_ms=1, loss_ratio=0)
        with self.assertRaises(ValueError):
            qos_cost(data_bps=1, flow_bps=0, capacity_bps=0, delay_ms=1, loss_ratio=0)
        with self.assertRaises(ValueError):
            qos_cost(data_bps=float("nan"), flow_bps=0, capacity_bps=CAP, delay_ms=1, loss_ratio=0)


class Helpers(unittest.TestCase):
    def test_weights_and_paths(self):
        self.assertEqual(arc_weight(0.041, None, 0.0), 0.041)  # Q ignores risk
        self.assertIsNone(arc_weight(0.041, None, 0.5))
        self.assertIsNone(arc_weight(None, 0.0, 0.5))
        self.assertEqual(path_arcs(["h1", "s1", "s2", "s4", "h2"]), A_ALLER)
        self.assertIsNone(path_cost(A_ALLER, {"s1->s2": 0.041}))
        self.assertTrue(costs_equal(0.1640000001, 0.164))

    def test_config_hash_ignores_checkout_line_endings(self):
        lf = b'{\n  "a": 1\n}\n'
        crlf = lf.replace(b"\n", b"\r\n")
        self.assertNotEqual(lf, crlf)
        self.assertEqual(catalogue_hash(lf), catalogue_hash(crlf))
        self.assertTrue(catalogue_hash(lf).startswith("sha256:"))
        self.assertEqual(len(catalogue_hash(lf)), len("sha256:") + 16)

    def test_catalogue_arcs(self):
        arcs = load_transit_arcs()
        self.assertEqual(len(arcs), 8)
        self.assertEqual(set(arcs), set(A_ALLER + A_RETOUR + B_ALLER + B_RETOUR))
        self.assertTrue(all(a.capacity_bps == CAP for a in arcs.values()))


if __name__ == "__main__":
    unittest.main()
