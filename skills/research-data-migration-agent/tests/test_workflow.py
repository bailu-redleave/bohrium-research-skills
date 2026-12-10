#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True

import http.server
import json
import pathlib
import sqlite3
import subprocess
import tempfile
import threading
import unittest

SKILL_DIR = pathlib.Path(__file__).resolve().parents[1]
ENGINE = SKILL_DIR / "scripts" / "sqlite_datasette_engine.py"


class _MiniDatasetteHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path.startswith("/papers.csv"):
            body = b"doi,title,year\n10.1000/a,Paper A,2024\n10.1000/b,Paper B,2025\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
        elif self.path.startswith("/papers?page=2"):
            body = b"<html><head><title>Papers Page 2</title></head><body><table><tr><td>10.1000/b</td></tr></table></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
        elif self.path.startswith("/papers"):
            body = (
                b"<html><head><title>Papers Page 1</title></head><body>"
                b"<a href='/papers.csv'>CSV</a><a href='/papers?page=2'>Next</a>"
                b"<table><tr><td>10.1000/a</td></tr></table></body></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format: str, *args) -> None:
        return


class TestSqliteDatasetteWorkflow(unittest.TestCase):
    def test_e2e_init_sync_datasette_build_and_verify(self) -> None:
        srv = http.server.HTTPServer(("127.0.0.1", 0), _MiniDatasetteHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                root = pathlib.Path(td)
                inp = root / "input"
                work = root / "work"
                out = root / "output"
                inp.mkdir()

                # Create real initial SQLite DB
                db_p = inp / "library.sqlite"
                conn = sqlite3.connect(str(db_p))
                conn.execute("CREATE TABLE papers (doi TEXT PRIMARY KEY, title TEXT, year INTEGER)")
                conn.execute("INSERT INTO papers VALUES ('10.1000/seed', 'Seed Paper', 2023)")
                conn.commit()
                conn.close()

                # Source records JSON with 1 new, 1 alias dup, 1 conflict
                src_p = inp / "batch_records.json"
                src_p.write_text(
                    json.dumps([
                        {"doi": "10.1000/new1", "title": "New Paper 1", "year": 2025},
                        {"doi": "10.1000/seed-alias", "title": "Seed Paper Alias", "year": 2023},
                        {"doi": "10.1000/conflict", "title": "Conflict Paper", "year": 2024, "_force_conflict": "year_mismatch"},
                    ]),
                    encoding="utf-8",
                )
                alias_p = inp / "aliases.json"
                alias_p.write_text(json.dumps({"10.1000/seed-alias": "10.1000/seed"}), encoding="utf-8")

                case_p = inp / "case.json"
                case_p.write_text(
                    json.dumps({
                        "case_id": "C01-test",
                        "datasette_url": f"http://127.0.0.1:{port}/papers",
                        "output_contract": {"required_fields": ["case_id", "status", "source_records", "sqlite_operations"]},
                    }),
                    encoding="utf-8",
                )

                # 1. init
                r1 = subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(case_p), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
                self.assertEqual(r1.returncode, 0, r1.stderr)

                # 2. sync
                work_db = work / "target.sqlite"
                work_db.write_bytes(db_p.read_bytes())
                sync_rep = work / "sync_report.json"
                r2 = subprocess.run([sys.executable, str(ENGINE), "sync", "--db", str(work_db), "--table", "papers", "--key-col", "doi", "--records", str(src_p), "--aliases", str(alias_p), "--out-report", str(sync_rep)], capture_output=True, text=True)
                self.assertEqual(r2.returncode, 0, r2.stderr)
                sr = json.loads(sync_rep.read_text(encoding="utf-8"))
                self.assertEqual(sr["pass1"]["inserted"], 1)
                self.assertEqual(sr["pass1"]["alias_merged"], 1)
                self.assertEqual(len(sr["pass1"]["conflicts"]), 1)
                self.assertTrue(sr["pass2_idempotence"]["idempotent"])
                self.assertTrue(sr["rollback_restoration_verified"])

                # 3. fetch-datasette
                r3 = subprocess.run([sys.executable, str(ENGINE), "fetch-datasette", "--url", f"http://127.0.0.1:{port}/papers", "--out-dir", str(work), "--max-pages", "3"], capture_output=True, text=True)
                self.assertEqual(r3.returncode, 0, r3.stderr)
                ds = json.loads((work / "datasette-traces.json").read_text(encoding="utf-8"))
                self.assertEqual(ds["pages_visited"], 2)

                # 4. build --strict
                spec = json.loads((work / "workflow-spec.starter.json").read_text(encoding="utf-8"))
                for rec in spec["source_records"]:
                    rec["attribution"] = f"Verified organizer-local fixture {rec['source_rel']}"
                spec["sqlite_operations"].update({
                    "post_sha256": sr["post_sha256"],
                    "post_row_counts": sr["post_row_counts"],
                    "conflicts_quarantined": sr["pass1"]["conflicts"],
                })
                spec["dedup_and_alias_decisions"] = sr["pass1"]["decisions"]
                spec["datasette_http_traces"] = ds["traces"]
                spec["operation_trace"].append({
                    "step_id": "S2",
                    "action": "transactional_sync_and_datasette_verify",
                    "target": "papers",
                    "before_state": "1_row",
                    "after_state": "2_rows_idempotent_rollback_ok",
                    "status": "ok",
                })
                spec_p = work / "workflow-spec.json"
                spec_p.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")

                r4 = subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(spec_p), "--case", str(case_p), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"], capture_output=True, text=True)
                self.assertEqual(r4.returncode, 0, r4.stderr)

                # 5. standalone verify_workflow.py
                r5 = subprocess.run([sys.executable, str(out / "verify_workflow.py")], capture_output=True, text=True)
                self.assertEqual(r5.returncode, 0, r5.stderr)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
