import importlib.util
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
spec = importlib.util.spec_from_file_location("study_next", Path(sys.path[0]) / "next.py")
next_loop = importlib.util.module_from_spec(spec)
spec.loader.exec_module(next_loop)


class NextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = datetime(2026, 11, 29, tzinfo=timezone.utc)
        self.path = Path(self.tmp.name) / "attempts" / "synthetic"
        self.path.mkdir(parents=True)
        self.rows = []

    def attempt(self, item, correct, days=0, deck="vocab", **extra):
        self.rows.append({"id": f"{len(self.rows):026d}",
                          "ts": (self.now - timedelta(days=days)).isoformat(),
                          "student": "synthetic", "deck": deck, "item": item,
                          "correct": correct, "prompt": item, "expected": "yes",
                          "answer": "yes" if correct else "no", **extra})

    def read(self):
        (self.path / "2026-11.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in reversed(self.rows)))
        return next_loop.history(self.tmp.name, "synthetic", now=self.now)

    def test_selection_streak_due_and_missed_priority(self):
        for days in (6, 5, 4):
            self.attempt("mastered", True, days)
        self.attempt("reset", True, 8)
        self.attempt("reset", False, 7)
        self.attempt("reset", True, 1)
        self.attempt("missed", False)
        self.attempt("due", True, 2)
        self.attempt("not-due", True, 1)
        self.attempt("twice-due", True, 5)
        self.attempt("twice-due", True, 4)
        self.attempt("twice-fresh", True, 2)
        self.attempt("twice-fresh", True, 1)
        started = time.perf_counter()
        rows = self.read()
        selected = next_loop.next_deck(rows, "synthetic", "vocab")["items"]
        elapsed = time.perf_counter() - started
        self.assertEqual([i["item"] for i in selected], ["missed", "twice-due", "due"])
        self.assertLess(elapsed, 2)
        self.assertEqual(next(r["streak"] for r in rows if r["item"] == "reset"), 1)
        self.assertEqual(len(next_loop.next_deck(rows, "synthetic", "vocab", 1)["items"]), 1)
        print(f"mastered_absent=PASS missed_first=PASS query_s={elapsed:.4f} (<2)")

    def test_student_deck_isolation_optional_fields_and_months(self):
        self.attempt("vocab-item", False)
        self.attempt("math-item", False, deck="math")
        self.attempt("other-student", False, student="other")
        self.read()
        (self.path / "2026-10.jsonl").write_text(json.dumps(
            {"id": "old", "ts": "2026-10-01T00:00:00Z", "student": "synthetic",
             "deck": "vocab", "item": "sparse", "correct": False}) + "\n")
        rows = next_loop.history(self.tmp.name, "synthetic", "vocab", self.now)
        self.assertEqual({r["item"] for r in rows}, {"vocab-item", "sparse"})
        self.assertEqual(next_loop.next_deck(rows, "synthetic", "vocab")["items"][0]["prompt"],
                         "sparse")

    def test_tied_timestamps_and_missing_latest_metadata(self):
        self.attempt("word", False)
        self.attempt("word", True, prompt=None, expected=None)
        rows = self.read()
        self.assertEqual(rows[0]["streak"], 1)
        self.assertEqual(rows[0]["expected"], "yes")

    def test_summary_metrics_and_byte_limit(self):
        self.attempt("miss", False)
        self.attempt("miss", True)
        result = next_loop.summary(self.read(), "synthetic")
        self.assertEqual(result["decks"][0]["correct_pct"], 50.0)
        self.assertEqual(result["decks"][0]["top_missed"][0]["answer"], "no")
        for i in range(50):
            self.attempt(f"item-{i}", False, deck=f"deck-{i}", answer="\U0001f600" * 120)
        result = next_loop.summary(self.read(), "synthetic")
        self.assertLess(len(next_loop.compact(result).encode()) + 1, 2048)
        self.assertGreater(result["omitted_decks"], 0)

    def test_empty_history_and_invalid_student(self):
        self.assertEqual(next_loop.history(self.tmp.name, "synthetic"), [])
        with self.assertRaises(ValueError):
            next_loop.history(self.tmp.name, "../escape")

    def test_lark_normalized_grading_and_validation(self):
        question = {"item": "word", "prompt": "Say yes", "expected": "Yes Please"}
        rec = next_loop.grade(question, "  YES\tplease\n", "synthetic", "vocab")
        self.assertTrue(rec["correct"])
        self.assertEqual((rec["source"], rec["grader"]), ("lark", "auto"))
        self.assertFalse(next_loop.grade(question, "yes", "synthetic", "vocab")["correct"])
        with self.assertRaises(ValueError):
            next_loop.grade({"item": "word", "expected": ""}, "", "synthetic", "vocab")
        with self.assertRaises(ValueError):
            next_loop.grade({**question, "student": "other"}, "yes", "synthetic", "vocab")

    def test_cli_grade_record_push_and_next(self):
        root = Path(self.tmp.name)
        bare, repo = root / "origin.git", root / "data"

        def run(*args, **kwargs):
            return subprocess.run(args, capture_output=True, text=True, check=True, **kwargs)

        run("git", "init", "--bare", "--initial-branch=master", str(bare))
        run("git", "clone", str(bare), str(repo))
        run("git", "-C", str(repo), "config", "user.name", "Synthetic test")
        run("git", "-C", str(repo), "config", "user.email", "synthetic@example.invalid")
        (repo / "README").write_text("Synthetic private data repository.\n")
        run("git", "-C", str(repo), "add", "README")
        run("git", "-C", str(repo), "commit", "-m", "Initialize synthetic data")
        run("git", "-C", str(repo), "push", "origin", "master")
        question = root / "question.json"
        question.write_text(json.dumps({"item": "mastered", "expected": "Yes"}))
        script = str(Path(sys.path[0]) / "next.py")
        recorder = str(Path(sys.path[0]) / "record.py")
        attempts = []
        for _ in range(3):
            output = run(sys.executable, script, "synthetic", "vocab",
                         "--grade", str(question), input=" YES \n").stdout
            attempts.append(json.loads(output))
        attempts.append(next_loop.grade({"item": "missed", "expected": "Yes"},
                                         "no", "synthetic", "vocab"))
        recorded = run(sys.executable, recorder, "--repo", str(repo),
                       input="".join(json.dumps(r) + "\n" for r in attempts))
        self.assertIn("4 written, 0 rejected, push rc=0", recorded.stdout)
        started = time.perf_counter()
        output = run(sys.executable, script, "synthetic", "vocab", "--repo", str(repo))
        elapsed = time.perf_counter() - started
        self.assertEqual([r["item"] for r in json.loads(output.stdout)["items"]], ["missed"])
        self.assertLess(elapsed, 2)
        report = run(sys.executable, script, "--summary", "synthetic", "--repo", str(repo))
        data = json.loads(report.stdout)
        self.assertEqual(data["decks"][0]["mastered"], 1)
        self.assertEqual(data["decks"][0]["correct_pct"], 75)
        self.assertLess(len(report.stdout.encode()), 2048)
        head = run("git", "-C", str(repo), "rev-parse", "HEAD").stdout.strip()
        remote = run("git", "-C", str(repo), "ls-remote", "origin", "HEAD").stdout.split()[0]
        self.assertEqual(head, remote)
        print(f"lark_roundtrip=PASS attempts=4 push_rc=0 cli_query_s={elapsed:.4f} "
              f"summary_bytes={len(report.stdout.encode())} mastered_absent=PASS")
        deck = {"student": "synthetic", "deck": "html-sample", "mode": "flip",
                "items": [{"item": f"word-{i}", "prompt": f"word {i}",
                           "expected": f"meaning {i}"} for i in range(50)]}
        deck_file, html, result = (root / name for name in ("deck.json", "deck.html", "result.json"))
        deck_file.write_text(json.dumps(deck))
        study = Path(sys.path[0]).parent
        run(sys.executable, str(study / "bin/gen.py"), "flashcard", str(deck_file),
            "-o", str(html))
        run("node", str(study / "templates/flashcard.test.cjs"), str(html), str(result))
        sample = json.loads(result.read_text())
        repeated = [dict(a, id=f"{a['id']}-{repeat}")
                    for repeat in range(3) for a in sample["attempts"]]
        result.write_text(json.dumps({"attempts": repeated}))
        recorded = run(sys.executable, recorder, "--repo", str(repo),
                       "--result-json", str(result))
        self.assertIn("150 written, 0 rejected, push rc=0", recorded.stdout)
        started = time.perf_counter()
        output = run(sys.executable, script, "synthetic", "html-sample",
                     "--repo", str(repo), "-n", "50")
        elapsed = time.perf_counter() - started
        selected = json.loads(output.stdout)
        self.assertEqual({a["item"] for a in selected["items"]},
                         {f"word-{i}" for i in range(1, 50, 2)})
        self.assertLess(elapsed, 2)
        deck_file.write_text(output.stdout)
        run(sys.executable, str(study / "bin/gen.py"), "flashcard", str(deck_file),
            "-o", str(html))
        print(f"c4_sample=PASS attempts=150 mastered_skipped=25 next_items=25 "
              f"cli_query_s={elapsed:.4f} gen_contract=PASS")

    def test_pile_loop_on_synthetic_yqe_clone(self):
        root = Path(self.tmp.name)
        bare, repo = root / "origin.git", root / "yqe"

        def run(*args, **kwargs):
            return subprocess.run(args, capture_output=True, text=True, check=True, **kwargs)

        run("git", "init", "--bare", "--initial-branch=master", str(bare))
        run("git", "clone", str(bare), str(repo))
        run("git", "-C", str(repo), "config", "user.name", "Synthetic test")
        run("git", "-C", str(repo), "config", "user.email", "synthetic@example.invalid")
        (repo / "README").write_text("Synthetic private data repository.\n")
        run("git", "-C", str(repo), "add", "README")
        run("git", "-C", str(repo), "commit", "-m", "Initialize synthetic data")
        run("git", "-C", str(repo), "push", "origin", "master")
        script = str(Path(sys.path[0]) / "next.py")
        recorder = str(Path(sys.path[0]) / "record.py")

        def pick():
            started = time.perf_counter()
            out = run(sys.executable, script, "synthetic", "gaokao3500", "--pile",
                      "--repo", str(repo))
            elapsed = time.perf_counter() - started
            self.assertLess(elapsed, 2)
            return json.loads(out.stderr), json.loads(out.stdout), elapsed

        def answer(deck, wrong=()):
            recs = []
            for item in deck["items"]:
                q = {k: item[k] for k in ("item", "prompt", "expected")}
                recs.append(next_loop.grade(q, "no" if item["item"] in wrong else q["expected"],
                                            "synthetic", "gaokao3500"))
            run(sys.executable, recorder, "--repo", str(repo),
                input="".join(json.dumps(r) + "\n" for r in recs))

        info, deck, _ = pick()
        self.assertEqual((info["pile"], info["reason"]), ("root:ject", "next unseen"))
        words = [i["item"] for i in deck["items"]]
        self.assertIn("reject", words)
        self.assertIn("ject", deck["items"][0]["hint"])
        study = Path(sys.path[0]).parent
        deck_file = root / "deck.json"
        deck_file.write_text(json.dumps(deck))
        run(sys.executable, str(study / "bin/gen.py"), "flashcard", str(deck_file),
            "-o", str(root / "deck.html"))
        for _ in range(3):
            answer({"items": deck["items"]})
            info, nxt, _ = pick()
        self.assertNotEqual(info["pile"], "root:ject")
        self.assertEqual(info["pile"], "root:port")
        answer(nxt, wrong={nxt["items"][0]["item"]})
        missed = nxt["items"][0]["item"]
        info, again, elapsed = pick()
        self.assertEqual(info["pile"], "root:port")
        self.assertEqual(info["missed"], 1)
        self.assertEqual(again["items"][0]["item"], missed)
        print(f"pile_mastered_moves_on=PASS (ject -> port) missed_keeps_pile=PASS "
              f"missed_first=PASS gen_contract=PASS cli_query_s={elapsed:.4f} (<2)")


if __name__ == "__main__":
    unittest.main()
