import json
from pathlib import Path
import tempfile
import unittest

from check_probe import collect, METRICS
from check_probe import ACCEPTED as CONTAINERS


def report(container):
    return {"report": {
        "kind": "foundation", "schema_version": 1, "container": container,
        "user_agent": "fixture-browser",
        "metrics": {
            **{name: {"api": False} for name in METRICS},
            "frame_time": {"status": "complete", "duration_ms": 5000,
                           "samples": 300, "p50_ms": 16.7, "p95_ms": 17.0},
        },
    }}


class ProbeReportsTest(unittest.TestCase):
    def collect_rows(self, rows):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / "day.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
            return collect(path)

    def test_duplicates_count_once_and_use_latest_complete_row(self):
        rows = [report(name) for name in CONTAINERS]
        rows.append(report(CONTAINERS[0]))
        rows[-1]["report"]["metrics"]["tts"] = {"api": True}
        found = self.collect_rows(rows)
        self.assertEqual(len(found), 5)
        self.assertTrue(found[CONTAINERS[0]][0]["metrics"]["tts"]["api"])
        self.assertEqual(found[CONTAINERS[0]][1], "day.jsonl:6")

    def test_incomplete_unlabeled_and_unit_test_rows_do_not_count(self):
        rows = [report(name) for name in CONTAINERS]
        rows[0]["report"]["metrics"]["frame_time"]["status"] = "interrupted-hidden"
        rows[1]["report"]["container"] = ""
        rows[2]["report"]["user_agent"] = "UNIT TEST - not a device report"
        del rows[3]["report"]["metrics"]["wasm"]
        rows[4]["report"]["metrics"]["frame_time"]["p50_ms"] = None
        rows.append({"report": {"kind": "other-probe"}})
        self.assertEqual(self.collect_rows(rows), {})

    def test_malformed_json_fails_with_file_and_line(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / "bad.jsonl").write_text("{")
            with self.assertRaisesRegex(ValueError, "bad.jsonl:1"):
                collect(path)


if __name__ == "__main__":
    unittest.main()
