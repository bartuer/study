#!/usr/bin/env python3
"""Plan 15 C: model-free predicate, schema-overlay and timeout re-plan regressions."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("twins", HERE / "ask-twins.py")
twins = importlib.util.module_from_spec(spec)
spec.loader.exec_module(twins)


class Predicates(unittest.TestCase):
    cols = {"orders": {"customer", "customer__key", "day", "day__dt"},
            "dim": {"customer", "customer__key", "region"}}

    def rw(self, sql):
        return twins.rewrite(sql, "orders", self.cols)

    def test_key_and_date(self):
        sql = self.rw("""UPPER(TRIM(t."customer")) = 'c-0007' AND t.day BETWEEN '2024-11-04' AND '2024-11-17'""")
        self.assertIn('t."customer__key" = \'C7\'', sql)
        self.assertIn('t."day__dt" BETWEEN', sql)
        self.assertEqual(self.rw(sql), sql)

    def test_like_is_only_narrowed_for_a_whole_id(self):
        self.assertIn("= 'C7'", self.rw("LOWER(t.customer) LIKE '%c-0007%'"))
        for value in ("C%", "%C-00_7%", "%Customer seven%", "%O''Brien%"):
            sql = f"LOWER(t.customer) LIKE '{value}'"
            self.assertEqual(self.rw(sql), sql)
        sql = "t.customer LIKE '%C7%' ESCAPE '\\'"
        self.assertEqual(self.rw(sql), sql)

    def test_no_twin_no_rewrite(self):
        sql = "UPPER(TRIM(t.region)) = 'WEST'"
        self.assertEqual(self.rw(sql), sql)
        self.assertEqual(twins.canon("007"), None)
        self.assertEqual(twins.canon("C0000"), "C0")
        self.assertEqual(twins.canon("ABCDEF-000001"), "ABCDEF1")

    def test_unrelated_sql_is_preserved_verbatim(self):
        tail = "1050 AND t.day > 1.05e-3 AND 'x'||'y'='xy'"
        sql = self.rw("t.customer = 'C-0007' AND t.qty=" + tail)
        self.assertTrue(sql.endswith(tail), sql)
        self.assertIn('t."customer__key" = \'C7\'', sql)

    def test_literals_and_comments_are_not_sql(self):
        for sql in ("t.customer = 't.day > 2024-01-01'", "t.customer = 'C7' -- keep this\n"):
            self.assertEqual(self.rw(sql), sql)

    def test_ambiguous_date_bounds_unchanged(self):
        for sql in ("t.day < '10/1/2024'", "t.day BETWEEN '2024-01-01' AND '2/1/2024'"):
            self.assertEqual(self.rw(sql), sql)

    def test_transposed_period_uses_existing_start_twin(self):
        cols = {"targets": {"customer", "customer__start", "customer__end"}}
        sql = twins.rewrite("t.customer >= '2024-03-01' AND t.customer < '2024-04-01'", "targets", cols)
        self.assertEqual(sql.count('t."customer__start"'), 2)
        midmonth = "t.customer > '2024-03-15'"
        self.assertEqual(twins.rewrite(midmonth, "targets", cols), midmonth)

    def test_exists_becomes_uncorrelated_in(self):
        sql = self.rw("""t.day >= '2024-09-01' AND EXISTS (SELECT 1 FROM dim c WHERE
            UPPER(TRIM(c.customer)) = LOWER(t.customer) AND c.region = 'West')""")
        self.assertNotIn("EXISTS", sql)
        self.assertIn('IN (SELECT "c"."customer__key"', sql)
        self.assertIn('t."day__dt"', sql)
        self.assertNotIn('t .', sql)
        db = sqlite3.connect(":memory:")
        db.executescript("""CREATE TABLE orders(customer,customer__key,day,day__dt);
          CREATE TABLE dim(customer,customer__key,region);
          INSERT INTO orders VALUES('c0007 ','C7','mixed','2024-09-15'),('C-0008','C8','mixed','2024-08-01');
          INSERT INTO dim VALUES('C-0007','C7','West'),('C-0007','C7','West');""")
        self.assertEqual(db.execute("SELECT count(*) FROM orders t WHERE " + sql).fetchone()[0], 1)
        self.assertFalse(any("CORRELATED" in r[3] for r in db.execute("EXPLAIN QUERY PLAN SELECT * FROM orders t WHERE " + sql)))
        db.close()

    def test_complex_exists_is_not_flattened(self):
        for tail in ("c.region = 'West' OR c.customer__key = t.customer__key",
                     "c.customer__key = t.customer__key AND t.day = c.region",
                     "NOT (c.customer__key = t.customer__key)"):
            sql = "EXISTS (SELECT 1 FROM dim c WHERE " + tail + ")"
            self.assertIn("EXISTS", self.rw(sql))
        sql = "NOT EXISTS (SELECT 1 FROM dim c WHERE c.customer__key = t.customer__key)"
        self.assertIn("NOT EXISTS", self.rw(sql))
        for sql in ("NOT (" + sql[4:] + ")", "(" + sql[4:] + ") = 0"):
            self.assertIn("EXISTS", self.rw(sql))

    def test_in_projection_uses_both_twins(self):
        sql = self.rw("UPPER(t.customer) IN (SELECT TRIM(c.customer) FROM dim c WHERE c.region = 'West')")
        self.assertIn('t."customer__key" IN (SELECT c."customer__key"', sql)

    def test_typed_date_survives_every_relax_rung(self):
        for suffix in ("dt", "start", "end"):
            for date in (f"t.day__{suffix} BETWEEN '2024-09-01' AND '2024-09-30'",
                         f"t.day__{suffix} = '2024'"):
                result = subprocess.check_output(["node", HERE / "ask-relax.js", "t.customer = 'C7' AND " + date], text=True)
                self.assertTrue(result)
                for line in result.splitlines():
                    self.assertIn(date, line)
                    self.assertNotIn("nodate\t", line)

    def test_spec_schema_overlay_preserves_cache_key(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            base = 'CREATE TABLE "orders" (\n  "customer" TEXT,\n  "day" TEXT\n);\n'
            (out / "schema.prg.sql").write_text(base)
            (out / "schema.prg.json").write_text('{"tables":[]}')
            db = sqlite3.connect(out / "case.prg.db")
            db.executescript(base + 'ALTER TABLE orders ADD COLUMN day__dt TEXT; CREATE INDEX ix_day ON orders(day__dt);')
            db.close()
            (out / "clean.prg.json").write_text(json.dumps({"applied": [{"did": "added orders.day__dt"}]}))
            ddl = twins.schema(out)
            self.assertIn('"day__dt" TEXT', ddl)
            self.assertIn("CREATE INDEX ix_day", ddl)
            check = sqlite3.connect(":memory:")
            check.executescript(ddl)
            check.close()
            self.assertEqual((out / "schema.prg.sql").read_text(), base)
            self.assertEqual((out / "schema.prg.json").read_text(), '{"tables":[]}')


class TimeoutReplan(unittest.TestCase):
    def test_small_zero_row_period_filter_survives_whole_table_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "data"
            src.mkdir()
            (src / "fixture.csv").write_text("id,day,qty\n" + "".join(
                f"C-{i:04d},9/{i}/2024,{i}\n" for i in range(1, 11)))
            plan = root / "plan.json"
            plan.write_text(json.dumps({"tables": [{"table": "fixture_csv",
                                                   "where": "t.day__dt = '2024-10-01'",
                                                   "agg": "COUNT(*) AS n"}], "on": []}))
            env = dict(os.environ, PURL_HOME=str(root / "purl"), PRG_ASK_PLAN=str(plan),
                       PRG_ASK_NO_MODEL="1", PRG_ASK_NO_PURL="1", PRG_ASK_PLAN_CACHE="0",
                       PRG_ASK_ANSWER_CACHE="0", PRG_ASK_SCHEMA="off", PRG_ASK_TERMS="0",
                       PRG_ASK_PLAN_MINROWS="1000", PRG_ASK_WIDE_BUDGET="inf",
                       PRG_ASK_OUT=str(root / "answer.json"))
            run = subprocess.run(["bash", HERE / "prg-ask.sh", src, "count October orders"],
                                 env=env, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr[-4000:])
            answer = json.loads((root / "answer.json").read_text())
            picks = [p for p in answer["sql"] if p["table"] == "fixture_csv"]
            self.assertTrue(picks, run.stderr[-4000:])
            self.assertTrue(all("day__dt" in p["sql"] and "2024-10-01" in p["sql"] for p in picks), picks)

    def test_timeout_replans_once_with_actionable_result(self):
        for always_timeout in (False, True):
            with self.subTest(always_timeout=always_timeout), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                src = root / "data"
                src.mkdir()
                (src / "fixture.csv").write_text("note,id,qty\n" + "".join(f"ready,C-{i:04d},{i}\n" for i in range(1, 11)))
                real = shutil.which("bin2md")
                self.assertIsNotNone(real)
                bindir = root / "bin"
                bindir.mkdir()
                shim = bindir / "bin2md"
                shim.write_text(f'#!/bin/bash\ncase "$*" in *slow_token*) echo timeout >> "{root}/timeouts"; echo "bin2md: query timeout 10" >&2; exit 1;; esac\nexec "{real}" "$@"\n')
                shim.chmod(0o755)
                requests = []
                class Handler(BaseHTTPRequestHandler):
                    def log_message(self, *args):
                        pass

                    def do_GET(self):
                        self.send_response(200)
                        self.end_headers()
                        self.wfile.write(b'{"data":[]}')

                    def do_POST(self):
                        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                        requests.append(body["messages"][-1]["content"])
                        slow = len(requests) == 1 or always_timeout
                        plan = {"tables": [{"table": "fixture_csv",
                                            "where": "t.note = 'slow_token'" if slow else "t.id__key = 'C1'",
                                            "cols": ["qty"], "agg": "COUNT(*) AS n"}],
                                "on": [], "cover": []}
                        response = {"choices": [{"message": {"tool_calls": [{"function": {"arguments": json.dumps(plan)}}]}}]}
                        self.send_response(200)
                        self.end_headers()
                        self.wfile.write(json.dumps(response).encode())
                server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ["PATH"],
                           PURL_HOME=str(root / "purl"), PRG_LLM_URL=f"http://127.0.0.1:{server.server_port}",
                           PRG_ASK_NO_PURL="1", PRG_ASK_ONECALL="1", PRG_ASK_PLAN_CACHE="1",
                           PRG_ASK_ANSWER_CACHE="0", PRG_ASK_SCHEMA="off", PRG_ASK_NO_GRAPH="1",
                           PRG_ASK_NO_JOIN="1", PRG_ASK_NO_WIDEN="1", PRG_ASK_NO_COVER="1",
                           PRG_ASK_TERMS="0", PRG_ASK_PLAN_MINROWS="0", PRG_ASK_WIDE_BUDGET="0",
                           PRG_ASK_ROUNDS="3",
                           PRG_ASK_OUT=str(root / "answer.json"))
                for key in ("PRG_ASK_NO_MODEL", "PRG_ASK_NO_PLAN", "PRG_ASK_PLAN", "PRG_LLM_URLS"):
                    env.pop(key, None)
                try:
                    run = subprocess.run(["bash", HERE / "prg-ask.sh", src, "how many ready orders"], env=env,
                                         capture_output=True, text=True)
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join()
                self.assertEqual(len(requests), 2, run.stderr[-4000:])
                self.assertIn("RESULT per table", requests[1])
                self.assertIn("timeout: use the __key / __dt twin", requests[1])
                self.assertEqual(run.stderr.count("hard error -> one retry"), 1)
                self.assertEqual(len((root / "timeouts").read_text().splitlines()), 2 if always_timeout else 1)
                if not always_timeout:
                    self.assertEqual(run.returncode, 0, run.stderr[-4000:])
                    answer = json.loads((root / "answer.json").read_text())
                    self.assertEqual(answer["meta"]["rounds"], 2)
                    cite = next(p["sql"] for p in answer["sql"] if p.get("kind") == "cite")
                    self.assertIn('t."id"', cite)
                    self.assertIn("t.id__key = 'C1'", cite)


if __name__ == "__main__":
    unittest.main()
