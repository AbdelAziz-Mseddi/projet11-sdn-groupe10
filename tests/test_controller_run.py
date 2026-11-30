"""Tests for FM-05 launch argument wiring that do not require OS-Ken."""

from __future__ import annotations

from unittest.mock import patch
import unittest

from controller import run


class ControllerRunTests(unittest.TestCase):
    def test_explicit_run_id_and_strategy_reach_collector(self) -> None:
        received: list[list[str]] = []

        def fake_collector(argv: list[str]) -> None:
            received.append(argv)

        with patch.dict("sys.modules", {"controller.collector.run": type("M", (), {"main": fake_collector})}):
            run.main(["--strategy", "RD30", "--run-id", "pilot-42", "--port", "7777", "--verbose"])

        self.assertEqual(run.os.environ["P11_RUN_ID"], "pilot-42")
        self.assertEqual(run.os.environ["P11_STRATEGY"], "RD30")
        self.assertEqual(
            received,
            [[
                "--host", "127.0.0.1", "--port", "7777",
                "--extra-app", "controller.flow_manager.app",
                "--extra-app", "controller.integration_app", "--verbose",
            ]],
        )


if __name__ == "__main__":
    unittest.main()
