#!/usr/bin/env python3
"""Offline terminal and completion tests; never contact a model provider."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid


SCRIPT = Path(__file__).resolve().parents[1] / "agent-interactive.py"
spec = importlib.util.spec_from_file_location("interactive", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class InteractiveTest(unittest.TestCase):
    def test_completion(self):
        state = module.Completion()
        def event(kind, **data):
            return state.feed({"type": kind, "data": data})
        self.assertFalse(event("assistant.turn_start", turnId="0"))
        self.assertFalse(event("assistant.message", turnId="0", content="Checking.", toolRequests=[{}]))
        self.assertFalse(event("assistant.turn_end", turnId="0"))
        event("assistant.turn_start", turnId="1")
        event("assistant.message", turnId="1", content="Working.", phase="commentary")
        self.assertFalse(event("assistant.turn_end", turnId="1"))
        event("assistant.turn_start", turnId="2")
        event("assistant.message", turnId="2", content="Done.", phase="final")
        self.assertTrue(event("assistant.turn_end", turnId="2"))

    def test_error(self):
        state = module.Completion()
        self.assertTrue(state.feed({"type": "session.error", "data": {}}))
        self.assertTrue(state.failed)

    def test_real_pty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake = root / "copilot"
            fake.write_text(f"""#!{sys.executable}
import json, os, pathlib, sys, tty
assert "-i" in sys.argv and "-p" not in sys.argv
assert os.isatty(0) and os.isatty(1)
tty.setraw(0)
sid=sys.argv[sys.argv.index("--session-id")+1]
events=pathlib.Path.home()/".copilot/session-state"/sid/"events.jsonl"
with events.open("a", buffering=1) as f:
 for kind,data in [
  ("assistant.turn_start",{{"turnId":"0"}}),
  ("assistant.message",{{"turnId":"0","content":"Done","phase":"final"}}),
  ("assistant.turn_end",{{"turnId":"0"}})]:
  f.write(json.dumps({{"type":kind,"data":data}})+"\\n")
 assert os.read(0,1)==b"\\x04"
 f.write(json.dumps({{"type":"session.shutdown","data":{{}}}})+"\\n")
""")
            fake.chmod(0o700)
            sid = str(uuid.uuid4())
            run = subprocess.run(
                [sys.executable, str(SCRIPT), "-p", "same prompt", "--session-id", sid],
                env={**os.environ, "HOME": tmp, "PATH": f"{tmp}:{os.environ['PATH']}"},
                capture_output=True,
            )
            self.assertEqual(run.returncode, 0, run.stderr.decode())
            events = root / ".copilot/session-state" / sid / "events.jsonl"
            self.assertEqual(json.loads(events.read_text().splitlines()[-1])["type"], "session.shutdown")
            rerun = subprocess.run(
                [sys.executable, str(SCRIPT), "-p", "same prompt", "--session-id", sid],
                env={**os.environ, "HOME": tmp}, capture_output=True,
            )
            self.assertNotEqual(rerun.returncode, 0)
            self.assertIn(b"requires a new session", rerun.stderr)


if __name__ == "__main__":
    unittest.main()
