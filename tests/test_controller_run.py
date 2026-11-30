"""Tests for FM-05 launch argument wiring that do not require OS-Ken."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from controller import run


class ControllerRunTests(unittest.TestCase):
    def test_ml_strategy_requires_a_model_before_starting(self) -> None:
        with patch.dict(run.os.environ, {}, clear=True), patch("sys.stderr"):
            with self.assertRaises(SystemExit) as result:
                run.main(["--strategy", "RDML30"])
        self.assertEqual(result.exception.code, 2)

    def test_ml_model_path_reaches_controller_application(self) -> None:
        with TemporaryDirectory() as directory, patch.dict(run.os.environ, {}, clear=True):
            model = Path(directory) / "model.joblib"
            model.touch()
            with patch.dict("sys.modules", {"controller.collector.run": type("M", (), {"main": lambda _: None})}):
                run.main(["--strategy", "RDML30", "--iforest-model", str(model)])
            self.assertEqual(run.os.environ["P11_IFOREST_MODEL"], str(model.resolve()))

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
