"""FM-03 tests for generation ordering and InstallResult construction."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from jsonschema import Draft202012Validator

from controller.flow_manager.rules import FlowPlanError
from controller.flow_manager.transaction import (
    GenerationTransaction,
    TransactionPhase,
    compile_generation,
    generation_cookie,
    rolled_back_result,
    unavailable_result,
)

try:
    from controller.flow_manager.app import FlowManagerApp
except ModuleNotFoundError as exc:
    if exc.name != "os_ken":
        raise
    FlowManagerApp = None


ROOT = Path(__file__).resolve().parents[1]
INSTALL_RESULT_SCHEMA = Draft202012Validator(
    json.loads((ROOT / "contracts" / "InstallResult.schema.json").read_text(encoding="utf-8"))
)


def topology() -> dict:
    return json.loads((ROOT / "config" / "topology.json").read_text(encoding="utf-8"))


def decision(branch: str = "B", generation: int = 7, *, reason: str = "OPTIM_GAIN") -> dict:
    path = topology()["paths"][branch]
    return {
        "schema_version": "collective-1.1",
        "run_id": "run-fm03",
        "config_hash": "catalogue-hash",
        "flow_id": "h1-h2",
        "generation": generation,
        "reason": reason,
        "new_path": None if reason == "NO_PATH" else {"aller": path, "retour": list(reversed(path))},
    }


@unittest.skipIf(FlowManagerApp is None, "OS-Ken is required for adapter tests")
class FlowManagerAdapterTests(unittest.TestCase):
    def test_install_result_clock_uses_collector_origin(self) -> None:
        app = FlowManagerApp()
        with (
            patch("controller.flow_manager.app.time.monotonic", return_value=125.0),
            patch("controller.flow_manager.app.app_manager.lookup_service_brick",
                  return_value=SimpleNamespace(t0=120.0)),
        ):
            self.assertEqual(app._run_time(), 5.0)

    def test_timeout_restores_downstream_then_entries_before_confirmation(self) -> None:
        app = FlowManagerApp()
        app.generation_transaction = GenerationTransaction.from_decision(
            decision("A", generation=1), topology(), 10.0
        )
        app.generation_previous = ("A", 0, 0x1101)
        actions = Mock()
        with (
            patch.object(app, "_restore_previous_rules", actions.restore),
            patch.object(app, "_delete_service_cookie", actions.delete),
            patch.object(app, "_send_rollback_barriers", actions.barriers),
            patch.object(app, "_record_install_result", actions.record),
            patch.object(app, "_run_time", return_value=12.0),
        ):
            app._generation_timeout(1)
            self.assertEqual(actions.mock_calls, [
                call.restore("A", 0x1101, entries=False), call.barriers(),
            ])
            app._advance_rollback()
            self.assertEqual(actions.mock_calls[2:], [
                call.restore("A", 0x1101, entries=True),
                call.delete(generation_cookie(0x1101, 1)), call.barriers(),
            ])
            app._advance_rollback()
            result = actions.record.call_args.args[0]
        self.assertEqual(result["status"], "ROLLED_BACK")
        self.assertEqual(result["active_generation"], 0)
        INSTALL_RESULT_SCHEMA.validate(result)


class GenerationPlanTests(unittest.TestCase):
    def test_prepares_downstream_rules_before_two_entries(self) -> None:
        plan = compile_generation(decision(), topology())

        self.assertEqual(plan.branch, "B")
        self.assertEqual({item.switch for item in plan.activate}, {"s1", "s4"})
        self.assertEqual(len(plan.activate), 6)  # TCP, UDP and ICMP in both directions
        self.assertTrue(all(item.command == "add" for item in plan.activate))
        self.assertFalse(any(item.switch == "s1" and item.rule.match["in_port"] == 1 for item in plan.prepare))
        self.assertFalse(any(item.switch == "s4" and item.rule.match["in_port"] == 3 for item in plan.prepare))
        self.assertTrue(all(item.command == "add" for item in plan.prepare))
        self.assertTrue(all(item.rule.cookie == generation_cookie(0x1101, 7) for item in plan.prepare + plan.activate))

    def test_rejects_paths_not_in_the_catalogue(self) -> None:
        invalid = decision()
        invalid["new_path"] = {"aller": ["h1", "s1", "s4", "h2"], "retour": ["h2", "s4", "s1", "h1"]}

        with self.assertRaisesRegex(FlowPlanError, "catalogue branch"):
            compile_generation(invalid, topology())

    def test_unavailable_result_touches_no_switch(self) -> None:
        result = unavailable_result(decision(reason="NO_PATH"), 10.0, 10.1)

        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertEqual(result["verification_status"], "PASSED")
        self.assertIsNone(result["active_paths"])
        self.assertEqual(result["installed_switches"], [])
        INSTALL_RESULT_SCHEMA.validate(result)

    def test_rollback_reports_only_the_previous_generation_as_active(self) -> None:
        previous_paths = {"aller": topology()["paths"]["A"], "retour": list(reversed(topology()["paths"]["A"]))}
        result = rolled_back_result(
            decision(),
            10.0,
            10.2,
            active_generation=4,
            active_paths=previous_paths,
            error_code="BARRIER_TIMEOUT",
            error_message="Timed out waiting for OpenFlow barriers",
        )

        self.assertEqual(result["status"], "ROLLED_BACK")
        self.assertTrue(result["rollback_performed"])
        self.assertEqual(result["active_generation"], 4)
        self.assertEqual(result["active_paths"], previous_paths)
        self.assertEqual(result["installed_switches"], [])
        INSTALL_RESULT_SCHEMA.validate(result)


class GenerationTransactionTests(unittest.TestCase):
    def test_success_only_after_both_barrier_phases(self) -> None:
        transaction = GenerationTransaction.from_decision(decision("A", generation=8), topology(), 12.0)

        self.assertEqual(transaction.phase, TransactionPhase.PREPARE)
        self.assertEqual(set(transaction.affected_switches()), {"s1", "s2", "s4"})
        with self.assertRaisesRegex(FlowPlanError, "Activation barriers"):
            transaction.success_result(12.1)

        self.assertEqual(transaction.barriers_confirmed(), TransactionPhase.ACTIVATE)
        self.assertEqual(set(transaction.affected_switches()), {"s1", "s4"})
        self.assertEqual(transaction.barriers_confirmed(), TransactionPhase.COMPLETE)
        result = transaction.success_result(12.2)

        self.assertEqual(result["status"], "SUCCESS")
        self.assertEqual(result["active_generation"], 8)
        self.assertEqual(result["active_paths"], decision("A", generation=8)["new_path"])
        self.assertEqual(result["installed_switches"], ["s1", "s2", "s4"])
        INSTALL_RESULT_SCHEMA.validate(result)

    def test_generation_cookie_preserves_category_and_rejects_overflow(self) -> None:
        self.assertEqual(generation_cookie(0x1101, 3) & 0xFFFF, 0x1101)
        with self.assertRaisesRegex(FlowPlanError, "48 bits"):
            generation_cookie(0x1101, 1 << 48)


if __name__ == "__main__":
    unittest.main()
