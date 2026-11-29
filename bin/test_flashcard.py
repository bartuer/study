"""Focused Phase C checks; all session data stays in a temporary bare repository."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen", ROOT / "bin/gen.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)


class FlashcardTest(unittest.TestCase):
    def setUp(self):
        self.template = (ROOT / "templates/flashcard.html").read_text()
        self.deck = {"deck": "synthetic-smoke", "student": "_html_smoke", "mode": "flip",
                     "items": [{"item": f"word-{n}", "prompt": f"word {n}",
                                "expected": f"meaning {n}"} for n in range(50)]}

    def test_reject_invalid_decks(self):
        for change in ({"student": "../escape"}, {"mode": "unknown"}, {"items": []},
                       {"fx": {"webgl": "yes"}}, {"send": {"name": "../bad.result.json"}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                gen.generate(self.template, self.deck | change)
        self.deck["items"][1]["item"] = "word-0"
        with self.assertRaisesRegex(ValueError, "duplicate item"):
            gen.generate(self.template, self.deck)

    def test_ui_language(self):
        """deck.ui=zh switches every interface label to Chinese; unknown ui values are rejected."""
        html = gen.generate(self.template, self.deck | {"ui": "zh"})
        self.assertEqual(json.loads(html.split('id="deck">', 1)[1].split("</script>", 1)[0])["ui"], "zh")
        for label in ("看词义", "不会", "会", "听发音", "发送结果", "下载结果", "本轮完成"):
            self.assertIn(label, html)
        for tag in ('data-t="reveal"', 'data-t="knew"', 'data-t="missed"', 'data-t="send"'):
            self.assertIn(tag, html)
        with self.assertRaises(ValueError):
            gen.generate(self.template, self.deck | {"ui": "fr"})

    def test_choice_contract_and_script_escape(self):
        self.deck["mode"] = "choice"
        with self.assertRaisesRegex(ValueError, "expected answer"):
            gen.generate(self.template, self.deck)
        for item in self.deck["items"]:
            item["choices"] = ["wrong", item["expected"]]
        self.deck["items"][0]["prompt"] = "</script><img src=x onerror=alert(1)>"
        html = gen.generate(self.template, self.deck)
        self.assertNotIn("</script><img", html)
        payload = html.split('id="deck">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(payload)["items"][0]["prompt"], self.deck["items"][0]["prompt"])

    def test_50_card_result_pushed(self):
        with tempfile.TemporaryDirectory(prefix="study-flashcard-") as directory:
            work = Path(directory)
            data, html, result = (work / name for name in ("deck.json", "deck.html", "test.result.json"))
            data.write_text(json.dumps(self.deck))
            start = time.perf_counter()
            subprocess.run(["python3", str(ROOT / "bin/gen.py"), "flashcard", str(data),
                            "-o", str(html)], check=True)
            elapsed = time.perf_counter() - start
            self.assertLess(elapsed, 1)
            subprocess.run(["node", str(ROOT / "templates/flashcard.test.cjs"),
                            str(html), str(result)], check=True)
            bare, repo = work / "origin.git", work / "clone"
            def git(*args):
                return subprocess.run(["git", *map(str, args)], check=True, capture_output=True, text=True).stdout.strip()
            git("init", "--bare", bare)
            git("clone", bare, repo)
            git("-C", repo, "config", "user.name", "Synthetic test")
            git("-C", repo, "config", "user.email", "test@example.invalid")
            (repo / "README").write_text("Synthetic recording test.\n")
            git("-C", repo, "add", "README")
            git("-C", repo, "commit", "-m", "Seed test data repository")
            branch = git("-C", repo, "branch", "--show-current")
            git("-C", repo, "push", "-u", "origin", branch)
            command = ["python3", str(ROOT / "bin/record.py"), "--repo", str(repo), "--result-json"]
            invalid = json.loads(result.read_text())
            invalid["attempts"][-1]["student"] = "../bad"
            bad = work / "invalid.json"
            bad.write_text(json.dumps(invalid))
            rejected = subprocess.run(command + [str(bad)], capture_output=True, text=True)
            self.assertEqual(rejected.returncode, 3)
            self.assertFalse((repo / "attempts").exists())
            duplicated = subprocess.run(command + [str(result), str(result)], capture_output=True, text=True)
            self.assertEqual(duplicated.returncode, 3)
            self.assertFalse((repo / "attempts").exists())
            subprocess.run(command + [str(result)], check=True)
            lines = next((repo / "attempts/_html_smoke").glob("*.jsonl")).read_text().splitlines()
            self.assertEqual(len(lines), 50)
            self.assertEqual(len({json.loads(line)["id"] for line in lines}), 50)
            head = git("-C", repo, "rev-parse", "HEAD")
            self.assertEqual(git("--git-dir", bare, "rev-parse", "HEAD"), head)
            print(f"generation={elapsed:.4f}s; recorded=50 unique=50 rejected_batch_writes=0 duplicate_batch_writes=0 push_rc=0")


if __name__ == "__main__":
    unittest.main()
