#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True

import hashlib
import http.server
import json
import pathlib
import subprocess
import tempfile
import threading
import unittest

SKILL_DIR = pathlib.Path(__file__).resolve().parents[1]
ENGINE = SKILL_DIR / "scripts" / "browser_cua_engine.py"

PAPER_BYTES = b"PDF-SIM-DATA-V1-EXACT-CONTENT"
PAPER_SHA = hashlib.sha256(PAPER_BYTES).hexdigest()


class _LocalSnapHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/paper1.pdf":
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.end_headers()
            self.wfile.write(PAPER_BYTES)
        elif self.path == "/changed.pdf":
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.end_headers()
            self.wfile.write(b"TAMPERED-DIFFERENT-CONTENT")
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format: str, *args) -> None:
        return


class TestBrowserCuaWorkflow(unittest.TestCase):
    def test_e2e_html_mv3_checkpoint_idempotence_404_changed_identity_build(self) -> None:
        srv = http.server.HTTPServer(("127.0.0.1", 0), _LocalSnapHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as td:
                root = pathlib.Path(td)
                inp = root / "input"
                work = root / "work"
                out = root / "output"
                (inp / "ext").mkdir(parents=True)

                # Scientific HTML snapshot with nav noise + formula sub/sup + citation meta
                html_p = inp / "article.html"
                html_p.write_text(
                    "<html><head><title>Quantum Transport in MoS2</title>"
                    "<meta name='citation_doi' content='10.1000/qmos2'/></head><body>"
                    "<nav>Site Navigation Menu</nav>"
                    "<div class='related-articles'>Related Article Spam</div>"
                    "<h1 id='sec-1'>1. Introduction</h1>"
                    "<p id='p-1'>Carrier mobility in MoS<sub>2</sub> reached 1.4x10<sup>3</sup> cm<sup>2</sup>/Vs.</p>"
                    "</body></html>",
                    encoding="utf-8",
                )
                # Real MV3 manifest
                (inp / "ext" / "manifest.json").write_text(
                    json.dumps({
                        "manifest_version": 3,
                        "name": "Academic Capture MV3",
                        "version": "1.0.0",
                        "permissions": ["activeTab", "storage"],
                        "host_permissions": [f"http://127.0.0.1:{port}/*"],
                        "background": {"service_worker": "sw.js"},
                    }),
                    encoding="utf-8",
                )
                case_p = inp / "case.json"
                case_p.write_text(json.dumps({"case_id": "C01-browser", "base_url": f"http://127.0.0.1:{port}/paper1.pdf"}), encoding="utf-8")

                # 1. init
                r1 = subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(case_p), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
                self.assertEqual(r1.returncode, 0, r1.stderr)

                # 2. extract-html verifies nav/related stripped & sub/sup preserved
                r2 = subprocess.run([sys.executable, str(ENGINE), "extract-html", "--html", str(html_p), "--out", str(work / "extracted.json")], capture_output=True, text=True)
                self.assertEqual(r2.returncode, 0, r2.stderr)
                ex = json.loads((work / "extracted.json").read_text(encoding="utf-8"))
                joined = " ".join(b["text"] for b in ex["blocks"])
                self.assertIn("MoS_(2)", joined)
                self.assertIn("10^(3)", joined)
                self.assertNotIn("Related Article Spam", joined)
                self.assertNotIn("Site Navigation Menu", joined)

                # 3. download-checkpoint (valid + 404 + changed identity) + 2nd-run idempotence
                man_p = work / "dl_manifest.json"
                man_p.write_text(json.dumps([
                    {"id": "D1", "url": f"http://127.0.0.1:{port}/paper1.pdf", "filename": "paper1.pdf", "expected_sha256": PAPER_SHA},
                    {"id": "D2", "url": f"http://127.0.0.1:{port}/missing.pdf", "filename": "missing.pdf"},
                    {"id": "D3", "url": f"http://127.0.0.1:{port}/changed.pdf", "filename": "changed.pdf", "expected_sha256": PAPER_SHA},
                ]), encoding="utf-8")
                r3a = subprocess.run([sys.executable, str(ENGINE), "download-checkpoint", "--manifest", str(man_p), "--out-dir", str(work / "dl")], capture_output=True, text=True)
                self.assertEqual(r3a.returncode, 0, r3a.stderr)
                r3b = subprocess.run([sys.executable, str(ENGINE), "download-checkpoint", "--manifest", str(man_p), "--out-dir", str(work / "dl")], capture_output=True, text=True)
                self.assertEqual(r3b.returncode, 0, r3b.stderr)
                self.assertIn("idempotent_skipped=1", r3b.stdout)
                ck = json.loads((work / "dl" / "download_checkpoint.json").read_text(encoding="utf-8"))
                ev_types = {e["event"] for e in ck["events"]}
                self.assertIn("committed_download", ev_types)
                self.assertIn("idempotent_skip_already_committed", ev_types)
                self.assertIn("http_404_recorded", ev_types)
                self.assertIn("changed_identity_refused", ev_types)

                # 4. build --strict & standalone verifier
                spec = json.loads((work / "cua-spec.starter.json").read_text(encoding="utf-8"))
                spec["extracted_items"] = [{"item_id": "P1", "title": ex["title"], "source_anchor": "p-1", "source_rel": "article.html", "sha256": PAPER_SHA}]
                spec["downloads_and_checkpoints"]["downloaded_files"] = [{"filename": "paper1.pdf", "sha256": PAPER_SHA}]
                spec["downloads_and_checkpoints"]["refused_or_404_events"] = [e for e in ck["events"] if "404" in e["event"] or "refused" in e["event"]]
                spec["operation_trace"].append({"step_id": "S2", "action": "extract_and_checkpoint_download", "url_or_path": f"http://127.0.0.1:{port}", "status": "ok"})
                spec_p = work / "cua-spec.json"
                spec_p.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")

                r4 = subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(spec_p), "--case", str(case_p), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"], capture_output=True, text=True)
                self.assertEqual(r4.returncode, 0, r4.stderr)
                r5 = subprocess.run([sys.executable, str(out / "verify_browser_cua.py")], capture_output=True, text=True)
                self.assertEqual(r5.returncode, 0, r5.stderr)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
