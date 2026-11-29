import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "switch_evidence", Path(__file__).parents[1] / "switch-evidence.py"
)
evidence = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(evidence)


class SwitchEvidenceTest(unittest.TestCase):
    def test_bounds_and_payload_redaction(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("16-59-59-000Z_old", "17-00-00-000Z_first", "17-00-01-000Z_last",
                         "17-00-02-000Z_future", "17-00-00-000Z_first.response"):
                (root / f"2026-11-09T{name}.json").write_text(
                    json.dumps({"model": "mai-code-1-flash", "input": "PRIVATE"})
                )
            rows = evidence.model_lines(root, evidence.timestamp("2026-11-09T17:00:00Z"),
                                        evidence.timestamp("2026-11-09T17:00:01Z"))
            self.assertEqual(len(rows), 2)
            self.assertTrue(all("PRIVATE" not in row for row in rows))

    def test_collects_markers_and_refuses_missing_model_evidence(self):
        logs = SimpleNamespace(stdout=(
            "irrelevant\nswitch-at-tool:tool@1\n"
            'MonitoredResources, monitoredProcesses={"args":"grep switch-at-tool"}\n'
        ),
                               stderr="Using ghcp orchestrator for model=mai-code-1-flash\n")
        with tempfile.TemporaryDirectory() as directory, patch.object(
            evidence.subprocess, "run", return_value=logs
        ):
            root = Path(directory)
            with self.assertRaisesRegex(RuntimeError, "No per-request"):
                evidence.collect("side", root, "2026-11-09T17:00:00Z", "2026-11-09T17:00:01Z")
            (root / "2026-11-09T17-00-00-000Z_call.json").write_text('{"model":"mai-code-1-flash"}')
            rows = evidence.collect("side", root, "2026-11-09T17:00:00Z", "2026-11-09T17:00:01Z")
            self.assertEqual(sum("switch-at-tool" in row for row in rows), 1)
            self.assertIn("agent-model model=mai-code-1-flash", rows)


if __name__ == "__main__":
    unittest.main()
