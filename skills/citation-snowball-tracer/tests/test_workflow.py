#!/usr/bin/env python3
"""End-to-end verification tests for citation-snowball-tracer (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "citation_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


class TestCitationSnowballTracer(unittest.TestCase):
    def _cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)

    def test_e2e_init_build_bfs_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)
            (in_dir / "broken_graph.json").write_text("", encoding="utf-8")

            r_init = self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)
            m_idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertEqual(m_idx["identity_clusters_count"], 1)
            self.assertEqual(len(m_idx["unreadable_files"]), 1)

            ans_p = work / "answer.md"
            ans_p.write_text("No live remote coverage, global novelty/latest-publication, or fabricated full-text/citation status is claimed.\n", encoding="utf-8")
            spec = {
                "case_id": "DEMO_CITATION_TRACER_SYNTHETIC_01",
                "status": "answered",
                "scope_boundary": "Finite retained reference graph only.",
                "executive_summary": "Verified 2-hop backward/forward/coupling lineage from SEED_01 and merged preprint FOLLOW_01_PREPRINT into FOLLOW_01_JRNL.",
                "seed_papers": [{"paper_id": "SEED_01", "title": "Equivariant Message Passing for Interatomic Potentials", "source_rel": "retained_reference_graph.json"}],
                "citation_edges": [
                    {"source_paper_id": "SEED_01", "target_paper_id": "ORIGIN_01", "relation_type": "backward_reference", "hop_level": 1, "evidence_source": "retained_reference_graph.json", "context_clue": "Spherical harmonics origin."},
                    {"source_paper_id": "SEED_01", "target_paper_id": "FOLLOW_01_JRNL", "relation_type": "forward_citation", "hop_level": 1, "evidence_source": "retained_reference_graph.json", "context_clue": "Higher-order extension."},
                    {"source_paper_id": "FOLLOW_01_JRNL", "target_paper_id": "HOP2_01", "relation_type": "forward_citation", "hop_level": 2, "evidence_source": "retained_reference_graph.json", "context_clue": "Li-ion diffusion application."},
                    {"source_paper_id": "ORIGIN_01", "target_paper_id": "PARALLEL_01", "relation_type": "bibliographic_coupling", "hop_level": 2, "evidence_source": "retained_reference_graph.json", "context_clue": "Shared reference ORIGIN_01."},
                ],
                "discovered_papers": [
                    {"paper_id": "ORIGIN_01", "node_role": "foundational_origin", "relevance_rationale": "Backward methodological origin."},
                    {"paper_id": "FOLLOW_01_JRNL", "node_role": "followup_improvement", "relevance_rationale": "Higher-order extension."},
                    {"paper_id": "HOP2_01", "node_role": "followup_improvement", "relevance_rationale": "2-hop simulation application."},
                    {"paper_id": "PARALLEL_01", "node_role": "parallel_method_work", "relevance_rationale": "Coupled via ORIGIN_01."},
                ],
                "evidence_paths": [
                    {"target_paper_id": "HOP2_01", "path_nodes": ["SEED_01", "FOLLOW_01_JRNL", "HOP2_01"], "hop_count": 2},
                    {"target_paper_id": "PARALLEL_01", "path_nodes": ["SEED_01", "ORIGIN_01", "PARALLEL_01"], "hop_count": 2},
                ],
                "identity_merges": [
                    {"canonical_paper_id": "FOLLOW_01_JRNL", "merged_alias_ids": ["FOLLOW_01_PREPRINT"], "merge_evidence": "Same title & arXiv 2306.04444."}
                ],
                "stopping_decision": {"criterion": "retained_graph_exhausted", "max_hops_explored": 2, "justification": "Explored all reachable 2-hop edges.", "missing_citation_coverage_notes": ["HOP2_01 has 0 forward citations in snapshot."]},
                "evidence_quotes": [{"source_rel": "seed_paper_notes.md", "verbatim_quote": "extends SEED_01 to higher-order many-body interactions"}],
                "exceptions": [{"source_rel": "broken_graph.json", "issue": "empty_file", "impact": "Quarantined."}],
                "uncertainties": ["Finite retained reference graph only."],
                "change_log": ["Ran full E2E citation snowball test."],
                "contract_fields": {},
            }
            sp = work / "citation-spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")

            r_bld = self._cli([
                "build", "--spec", str(sp), "--answer-file", str(ans_p),
                "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir),
                "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict",
            ])
            self.assertEqual(r_bld.returncode, 0, r_bld.stdout + r_bld.stderr)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["status"], "PASS", val)
            self.assertEqual(val["quotes_grounded"], 1)

            r_ver = subprocess.run(
                [sys.executable, str(out / "verify_citation_graph.py"), "--output-dir", str(out), "--input-dir", str(in_dir)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)


if __name__ == "__main__":
    unittest.main()
