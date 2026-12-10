import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def load_module(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


material_index = load_module("material_index")
analyze_corpus = load_module("analyze_corpus")
prepare_fragment = load_module("prepare_fragment")
merge_graphs = load_module("merge_graphs")
audit_graph = load_module("audit_graph")
query_graph = load_module("query_graph")
suggest_alignments = load_module("suggest_alignments")
validate_graph = load_module("validate_graph")
assemble_result = load_module("assemble_result")
validate_result = load_module("validate_result")
export_graph = load_module("export_graph")
kg_engine = load_module("kg_engine")


def ev(source, paragraph, quote, section="Methods"):
    return {
        "source_id": source,
        "paragraph_id": paragraph,
        "section": section,
        "quote": quote,
        "strength": "direct",
    }


def node(node_id, kind, name, scope, source, evidence, aliases=None):
    return {
        "node_id": node_id,
        "type": kind,
        "canonical_name": name,
        "scope": scope,
        "aliases": aliases or [],
        "source_ids": [source],
        "attributes": [],
        "evidence": [evidence],
    }


def edge(edge_id, subject, predicate, obj, source, evidence, conditions="Synthetic study conditions"):
    return {
        "edge_id": edge_id,
        "subject": subject,
        "predicate": predicate,
        "object": obj,
        "conditions": conditions,
        "claim_type": "author_result",
        "evidence_strength": "direct",
        "source_ids": [source],
        "evidence": [evidence],
    }


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        external_root = os.environ.get("LEG_TEST_ROOT")
        if external_root:
            self.temp = None
            self.root = Path(external_root) / self._testMethodName
        else:
            self.temp = tempfile.TemporaryDirectory()
            self.root = Path(self.temp.name)
        self.input_dir = self.root / "input"
        self.input_dir.mkdir(parents=True, exist_ok=True)
        self.manifest = {
            "papers": [
                {
                    "source_id": "demo-a",
                    "doi": "10.0000/synthetic-a",
                    "title": "Synthetic paper A",
                    "authors": ["Example Author A"],
                    "license": "CC-BY-4.0",
                },
                {
                    "source_id": "demo-b",
                    "doi": "10.0000/synthetic-b",
                    "title": "Synthetic paper B",
                    "authors": ["Example Author B"],
                    "license": "CC-BY-4.0",
                },
            ]
        }
        self.primary_material = {
            "source_id": "demo-a",
            "doi": "10.0000/synthetic-a",
            "title": "Synthetic paper A",
            "authors": ["Example Author A"],
            "paragraphs": [
                {
                    "paragraph_id": "a-p1",
                    "section": "Methods",
                    "text": "Alpha is a method for classifying spectra. Alpha uses the Beta transform.",
                },
                {
                    "paragraph_id": "a-p2",
                    "section": "Methods",
                    "text": "The Gamma sample was synthesized only in synthetic paper A.",
                },
            ],
        }
        self.secondary_material = {
            "source_id": "demo-b",
            "doi": "10.0000/synthetic-b",
            "title": "Synthetic paper B",
            "authors": ["Example Author B"],
            "paragraphs": [
                {
                    "paragraph_id": "b-p1",
                    "section": "Methods",
                    "text": "The Alpha method classifies spectra in this synthetic study.",
                },
                {
                    "paragraph_id": "b-p2",
                    "section": "Methods",
                    "text": "The Gamma sample was synthesized only in synthetic paper B.",
                },
            ],
        }
        self.write_json(self.input_dir / "corpus-manifest.json", self.manifest)
        self.write_json(self.input_dir / "primary-material.json", self.primary_material)
        self.write_json(self.input_dir / "secondary-material.json", self.secondary_material)
        self.index = material_index.build_index(self.input_dir, None)
        self.assertEqual([], self.index["errors"])
        source_map = {item["source_id"]: item for item in self.index["sources"]}
        a1 = ev("demo-a", "a-p1", "Alpha is a method for classifying spectra.")
        a1b = ev("demo-a", "a-p1", "Alpha uses the Beta transform.")
        a2 = ev("demo-a", "a-p2", "The Gamma sample was synthesized only in synthetic paper A.")
        b1 = ev("demo-b", "b-p1", "The Alpha method classifies spectra")
        b2 = ev("demo-b", "b-p2", "The Gamma sample was synthesized only in synthetic paper B.")
        self.primary = self.empty_graph(source_map["demo-a"])
        self.primary["nodes"] = [
            node("p-alpha", "Method", "Alpha", "concept", "demo-a", a1),
            node("p-beta", "Method", "Beta transform", "concept", "demo-a", a1b),
            node("p-task", "Task", "Classifying spectra", "concept", "demo-a", a1),
            node("p-sample", "Sample", "Gamma sample", "study_instance", "demo-a", a2),
        ]
        self.primary["edges"] = [
            edge("p-e1", "p-alpha", "uses", "p-beta", "demo-a", a1b),
            edge("p-e2", "p-alpha", "applied_to", "p-task", "demo-a", a1),
        ]
        self.secondary = self.empty_graph(source_map["demo-b"])
        self.secondary["nodes"] = [
            node("s-alpha", "Method", "Alpha method", "concept", "demo-b", b1, ["Alpha"]),
            node("s-task", "Task", "Classifying spectra", "concept", "demo-b", b1),
            node("s-sample", "Sample", "Gamma sample", "study_instance", "demo-b", b2),
        ]
        self.secondary["edges"] = [
            edge("s-e1", "s-alpha", "applied_to", "s-task", "demo-b", b1),
            edge("s-e2", "s-alpha", "applied_to", "s-sample", "demo-b", b1),
        ]
        self.decisions = {
            "decisions": [
                {
                    "secondary_node_id": "s-alpha",
                    "primary_node_id": "p-alpha",
                    "decision": "merged",
                    "rationale": "Both synthetic passages define the same general Alpha method, not a model instance.",
                    "evidence": [a1, b1],
                },
                {
                    "secondary_node_id": "s-task",
                    "primary_node_id": "p-task",
                    "decision": "merged",
                    "rationale": "Both synthetic passages explicitly name the same general classification task.",
                    "evidence": [a1, b1],
                },
                {
                    "secondary_node_id": "s-sample",
                    "primary_node_id": "p-sample",
                    "decision": "kept_distinct",
                    "rationale": "The shared sample name refers to specimens synthesized independently in two synthetic papers.",
                    "evidence": [a2, b2],
                },
            ],
            "conflicts": [
                {
                    "conflict_id": "x-gamma",
                    "kind": "identity",
                    "description": "Same display name but independently synthesized study instances.",
                    "resolution": "kept_distinct",
                    "related_node_ids": ["p-sample", "s-sample"],
                    "related_edge_ids": [],
                    "evidence": [a2, b2],
                }
            ],
        }
        self.plan = {
            "queries": [
                {"query_id": "q1", "question": "What is connected to Alpha?", "type": "neighbors", "node": "p-alpha"},
                {"query_id": "q2", "question": "What does Alpha use?", "type": "relation", "subject": "Alpha", "predicate": "uses"},
                {"query_id": "q3", "question": "Compare Alpha across papers.", "type": "compare", "node": "p-alpha"},
                {"query_id": "q4", "question": "Is an outperform relation reported?", "type": "relation", "predicate": "outperforms"},
            ]
        }

    def tearDown(self):
        if self.temp is not None:
            self.temp.cleanup()

    @staticmethod
    def write_json(path, payload):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def empty_graph(source):
        return {
            "schema_version": "1.0",
            "case_id": "synthetic-demo",
            "topic": "Synthetic interface test",
            "sources": [source],
            "nodes": [],
            "edges": [],
            "alignments": [],
            "conflicts": [],
            "uncertainties": [],
            "change_log": [],
        }

    def merged(self):
        return merge_graphs.merge_graphs(self.primary, self.secondary, self.decisions)

    def executed_queries(self, graph):
        results = [
            query_graph.execute_query(
                spec,
                {item["node_id"]: item for item in graph["nodes"]},
                {item["edge_id"]: item for item in graph["edges"]},
                graph["alignments"],
                graph.get("conflicts", []),
                graph.get("uncertainties", []),
            )
            for spec in self.plan["queries"]
        ]
        return {
            "case_id": graph["case_id"],
            "graph_sha256": query_graph.graph_hash(graph),
            "query_count": len(results),
            "queries": results,
            "invalid_query_count": sum(item["status"] == "invalid_query" for item in results),
        }

    def test_end_to_end_validation(self):
        graph = self.merged()
        self.assertEqual(5, len(graph["nodes"]))
        self.assertEqual(4, len(graph["edges"]))
        self.assertEqual("p-alpha", graph["nodes"][0]["node_id"])
        self.assertIn("demo-b", graph["nodes"][0]["source_ids"])
        self.assertIn("p-sample", {item["node_id"] for item in graph["nodes"]})
        self.assertIn("s-sample", {item["node_id"] for item in graph["nodes"]})
        self.assertEqual(2, graph["metadata"]["incremental_update"]["merged_nodes"])
        results = {
            "graph_sha256": query_graph.graph_hash(graph),
            "queries": [
                query_graph.execute_query(
                    spec,
                    {item["node_id"]: item for item in graph["nodes"]},
                    {item["edge_id"]: item for item in graph["edges"]},
                    graph["alignments"],
                )
                for spec in self.plan["queries"]
            ],
        }
        self.assertEqual("answered", results["queries"][2]["status"])
        self.assertEqual(2, results["queries"][2]["comparison"]["source_count"])
        self.assertEqual("not_reported_in_supplied_corpus", results["queries"][3]["status"])
        errors, warnings, checks = validate_graph.validate(
            graph, self.index, results, self.plan, "synthetic-demo", False
        )
        self.assertEqual([], errors, msg=json.dumps(errors, ensure_ascii=False))
        self.assertEqual(4, checks[-1]["queries"])

    def test_duplicate_paragraph_conflict_must_be_recorded(self):
        index = copy.deepcopy(self.index)
        index["duplicate_conflicts"] = [
            {"source_id": "demo-a", "paragraph_id": "a-p1", "material_path": "aggregate.json", "json_path": "$.p[0]"}
        ]
        errors, _, _ = validate_graph.validate(self.primary, index, None, None, "synthetic-demo", True)
        self.assertIn("unrecorded_source_conflict", {item["code"] for item in errors})
        documented = copy.deepcopy(self.primary)
        documented["uncertainties"].append(
            {
                "uncertainty_id": "u-source",
                "kind": "source_conflict",
                "description": "The aggregate and primary serializations conflict at a-p1.",
                "source_ids": ["demo-a"],
                "paragraph_ids": ["a-p1"],
                "related_node_ids": [],
                "related_edge_ids": [],
                "evidence": [],
            }
        )
        errors, _, _ = validate_graph.validate(documented, index, None, None, "synthetic-demo", True)
        self.assertNotIn("unrecorded_source_conflict", {item["code"] for item in errors})

    def test_cross_source_instance_merge_is_rejected(self):
        decisions = {
            "decisions": [
                {
                    "secondary_node_id": "s-sample",
                    "primary_node_id": "p-sample",
                    "decision": "merged",
                    "rationale": "Invalid name-only merge used to test the safeguard.",
                    "evidence": [
                        ev("demo-a", "a-p2", "The Gamma sample"),
                        ev("demo-b", "b-p2", "The Gamma sample"),
                    ],
                }
            ]
        }
        with self.assertRaisesRegex(ValueError, "study instances are protected"):
            merge_graphs.merge_graphs(self.primary, self.secondary, decisions)

    def test_bad_quote_is_rejected(self):
        broken = copy.deepcopy(self.primary)
        broken["nodes"][0]["evidence"][0]["quote"] = "This quotation is absent from the source."
        errors, _, _ = validate_graph.validate(broken, self.index, None, None, "synthetic-demo", True)
        self.assertIn("evidence_quote", {item["code"] for item in errors})

    def test_ambiguous_name_and_no_result(self):
        graph = self.merged()
        nodes = {item["node_id"]: item for item in graph["nodes"]}
        edges = {item["edge_id"]: item for item in graph["edges"]}
        ambiguous = query_graph.execute_query(
            {"query_id": "qa", "type": "neighbors", "node": "Gamma sample"},
            nodes,
            edges,
            graph["alignments"],
        )
        self.assertEqual("ambiguous", ambiguous["status"])
        self.assertEqual(2, len(ambiguous["candidates"]))
        absent = query_graph.execute_query(
            {"query_id": "qn", "type": "relation", "predicate": "outperforms"},
            nodes,
            edges,
            graph["alignments"],
        )
        self.assertEqual("not_reported_in_supplied_corpus", absent["status"])
        self.assertIn("search_scope", absent)

    def test_candidate_generation_does_not_merge(self):
        module = load_module("suggest_alignments")
        result = module.suggest(self.primary, self.secondary)
        self.assertGreaterEqual(result["candidate_count"], 3)
        self.assertTrue(all(item["decision_required"] for item in result["candidates"]))
        gamma = next(item for item in result["candidates"] if item["secondary_node_id"] == "s-sample")
        self.assertIn("study_instance_cross_source_merge_protected", gamma["match_reasons"])

    def test_nested_doi_document_boundaries(self):
        aggregate = {
            "doi": "10.0000/synthetic-a",
            "title": "Synthetic paper A",
            "authors": ["Example Author A"],
            "documents": [
                {
                    "doi": "10.0000/synthetic-a",
                    "paragraphs": copy.deepcopy(self.primary_material["paragraphs"]),
                },
                {
                    "doi": "10.0000/synthetic-b",
                    "paragraphs": copy.deepcopy(self.secondary_material["paragraphs"]),
                },
            ],
        }
        self.write_json(self.input_dir / "material.json", aggregate)
        index = material_index.build_index(self.input_dir, None)
        self.assertEqual([], index["errors"])
        self.assertEqual({"demo-a", "demo-b"}, {item["source_id"] for item in index["sources"]})
        for source_id in ("demo-a", "demo-b"):
            own = [item for item in index["paragraphs"] if item["source_id"] == source_id]
            self.assertEqual(2, len(own))
            self.assertTrue(all(item["paragraph_id"].startswith("a-" if source_id == "demo-a" else "b-") for item in own))

    def test_conflicting_paragraph_variants_remain_quotable(self):
        changed = copy.deepcopy(self.primary_material["paragraphs"][0])
        changed["text"] = "Alpha is a method for classifying spectra with altered wording."
        aggregate = {
            "documents": [
                {"source_id": "demo-a", "paragraphs": [changed]},
                {"source_id": "demo-b", "paragraphs": copy.deepcopy(self.secondary_material["paragraphs"])},
            ]
        }
        self.write_json(self.input_dir / "material.json", aggregate)
        index = material_index.build_index(self.input_dir, None)
        conflict = next(item for item in index["duplicate_conflicts"] if item["paragraph_id"] == "a-p1")
        self.assertEqual(2, len(conflict["variants"]))
        graph = copy.deepcopy(self.primary)
        graph["nodes"][0]["evidence"].append(ev("demo-a", "a-p1", "with altered wording."))
        graph["uncertainties"].append(
            {
                "uncertainty_id": "u-source",
                "kind": "source_conflict",
                "description": "Two supplied serializations differ at a-p1; both variants are retained.",
                "source_ids": ["demo-a"],
                "paragraph_ids": ["a-p1"],
                "related_node_ids": ["p-alpha"],
                "related_edge_ids": [],
                "evidence": [],
            }
        )
        errors, _, _ = validate_graph.validate(graph, index, None, None, "synthetic-demo", True)
        self.assertNotIn("evidence_quote", {item["code"] for item in errors})
        self.assertNotIn("unrecorded_source_conflict", {item["code"] for item in errors})

    def test_one_secondary_to_two_primary_candidates(self):
        primary = copy.deepcopy(self.primary)
        primary["nodes"].append(
            node("p-alpha-2", "Method", "Alpha", "concept", "demo-a", ev("demo-a", "a-p1", "Alpha is a method for classifying spectra."))
        )
        decisions = copy.deepcopy(self.decisions)
        decisions["decisions"].append(
            {
                "secondary_node_id": "s-alpha",
                "primary_node_id": "p-alpha-2",
                "decision": "kept_distinct",
                "rationale": "The second same-label primary candidate is a deliberately distinct synthetic concept.",
                "evidence": [
                    ev("demo-a", "a-p1", "Alpha is a method for classifying spectra."),
                    ev("demo-b", "b-p1", "The Alpha method classifies spectra"),
                ],
            }
        )
        graph = merge_graphs.merge_graphs(primary, self.secondary, decisions)
        alignment = next(item for item in graph["alignments"] if item.get("candidate_node_ids") == ["p-alpha-2", "s-alpha"])
        self.assertEqual("kept_distinct", alignment["decision"])
        candidate_doc = suggest_alignments.suggest(primary, self.secondary)
        errors, _, _ = validate_graph.validate(
            graph, self.index, None, None, "synthetic-demo", False, candidate_doc
        )
        self.assertNotIn("alignment_candidate_coverage", {item["code"] for item in errors})
        decisions["decisions"][-1]["decision"] = "merged"
        with self.assertRaisesRegex(ValueError, "multiple merged targets"):
            merge_graphs.merge_graphs(primary, self.secondary, decisions)

    def test_scope_and_boolean_override_are_strict(self):
        secondary = copy.deepcopy(self.secondary)
        secondary["nodes"][0]["scope"] = "study_instance"
        decisions = copy.deepcopy(self.decisions)
        decisions["decisions"][0]["allow_instance_merge"] = True
        with self.assertRaisesRegex(ValueError, "concept with study_instance"):
            merge_graphs.merge_graphs(self.primary, secondary, decisions)
        decisions = {
            "decisions": [
                {
                    "secondary_node_id": "s-sample",
                    "primary_node_id": "p-sample",
                    "decision": "merged",
                    "allow_instance_merge": "false",
                    "rationale": "Invalid string-valued override used for the regression test.",
                    "evidence": [ev("demo-a", "a-p2", "The Gamma sample"), ev("demo-b", "b-p2", "The Gamma sample")],
                }
            ]
        }
        with self.assertRaisesRegex(ValueError, "study instances are protected"):
            merge_graphs.merge_graphs(self.primary, self.secondary, decisions)

    def test_source_metadata_and_evidence_coverage(self):
        graph = self.merged()
        graph["nodes"][0]["evidence"] = [
            item for item in graph["nodes"][0]["evidence"] if item["source_id"] == "demo-a"
        ]
        graph["sources"][1]["title"] = graph["sources"][0]["title"]
        graph["sources"][1]["authors"] = graph["sources"][0]["authors"]
        errors, _, _ = validate_graph.validate(graph, self.index, None, None, "synthetic-demo", False)
        codes = {item["code"] for item in errors}
        self.assertIn("node_source_coverage", codes)
        self.assertIn("source_title_mismatch", codes)
        self.assertIn("source_authors_mismatch", codes)

    def test_query_replay_rejects_tampering(self):
        graph = self.merged()
        payload = self.executed_queries(graph)
        payload["queries"][1]["matches"] = []
        payload["queries"][1]["status"] = "not_reported_in_supplied_corpus"
        errors, _, _ = validate_graph.validate(
            graph, self.index, payload, self.plan, "synthetic-demo", False
        )
        self.assertIn("query_replay", {item["code"] for item in errors})

    def run_graph_query(self, graph, **spec):
        return query_graph.execute_query(
            {"query_id": "fixture-query", **spec},
            {item["node_id"]: item for item in graph["nodes"]},
            {item["edge_id"]: item for item in graph["edges"]},
            graph["alignments"],
        )

    def test_relation_uses_statement_evidence_instead_of_shared_endpoint_sources(self):
        graph = self.merged()
        result = self.run_graph_query(graph, type="relation", subject="Alpha", predicate="uses", source_id="demo-a")
        self.assertEqual("answered", result["status"])
        self.assertEqual(["demo-a"], result["source_ids"])
        self.assertEqual(["Alpha uses the Beta transform."], [item["quote"] for item in result["evidence"]])
        self.assertEqual(["demo-a", "demo-b"], result["matches"][0]["nodes"][0]["source_ids"])

    def test_compare_does_not_count_alignment_or_endpoint_sources(self):
        graph = self.merged()
        result = self.run_graph_query(graph, type="compare", node="p-alpha", predicate="uses")
        self.assertEqual("single_source_only", result["comparison"]["comparison_status"])
        self.assertEqual(["demo-a"], result["source_ids"])
        self.assertTrue(result["alignments"])

    def test_compare_reports_missing_requested_entities(self):
        result = self.run_graph_query(self.merged(), type="compare", nodes=["p-alpha", "unknown"])
        self.assertEqual("incomplete_selection", result["comparison"]["comparison_status"])
        self.assertEqual(["unknown"], result["comparison"]["missing_references"])

    def test_same_name_resolves_only_within_requested_source(self):
        graph = self.merged()
        result = self.run_graph_query(graph, type="neighbors", node="Gamma sample", source_id="demo-b")
        self.assertEqual("answered", result["status"])
        self.assertEqual("s-sample", result["anchor"]["node_id"])
        self.assertEqual(["demo-b"], result["source_ids"])

    def test_same_label_alias_is_not_shadowed_by_a_canonical_name(self):
        graph = self.merged()
        sample = next(item for item in graph["nodes"] if item["node_id"] == "s-sample")
        sample["aliases"].append("Alpha")
        result = self.run_graph_query(graph, type="neighbors", node="Alpha")
        self.assertEqual("ambiguous", result["status"])
        self.assertEqual({"p-alpha", "s-sample"}, {item["node_id"] for item in result["candidates"]})

    def test_attribute_query_keeps_source_specific_evidence(self):
        graph = self.merged()
        alpha = next(item for item in graph["nodes"] if item["node_id"] == "p-alpha")
        alpha["attributes"] = [
            {"name": "label", "value": "A", "source_id": "demo-a", "conditions": "Synthetic A",
             "evidence": [ev("demo-a", "a-p1", "Alpha is a method for classifying spectra.")]},
            {"name": "label", "value": "B", "source_id": "demo-b", "conditions": "Synthetic B",
             "evidence": [ev("demo-b", "b-p1", "The Alpha method classifies spectra")]},
        ]
        result = self.run_graph_query(graph, type="attribute", node="p-alpha", source_id="demo-b")
        self.assertEqual(["B"], [item["attribute"]["value"] for item in result["matches"]])
        self.assertEqual(["demo-b"], result["source_ids"])
        alpha["attributes"][1]["evidence"] = alpha["attributes"][0]["evidence"]
        errors, _, _ = validate_graph.validate(graph, self.index, None, None, "synthetic-demo", False)
        self.assertIn("evidence_source_binding", {error["code"] for error in errors})

    def test_edge_endpoints_must_exist_in_the_statement_source(self):
        graph = self.merged()
        graph["edges"][0]["object"] = "s-sample"
        errors, _, _ = validate_graph.validate(graph, self.index, None, None, "synthetic-demo", False)
        self.assertIn("edge_endpoint_scope", {item["code"] for item in errors})

    def test_paper_file_hash_mismatch_is_rejected(self):
        graph = self.merged()
        graph["sources"][0]["sha256"] = "0" * 64
        errors, _, _ = validate_graph.validate(graph, self.index, None, None, "synthetic-demo", False)
        self.assertIn("source_hash_mismatch", {item["code"] for item in errors})

    def test_registered_source_cannot_be_reused_for_a_different_doi(self):
        self.secondary_material['doi'] = '10.0000/different'
        self.write_json(self.input_dir / 'secondary-material.json', self.secondary_material)
        result = material_index.build_index(self.input_dir, None)
        self.assertEqual(['demo-a'], [item['source_id'] for item in result['sources']])
        self.assertTrue(any('registered DOI' in item for item in result['warnings']))

    def test_two_manifest_ids_cannot_claim_one_doi(self):
        self.manifest['papers'][1]['doi'] = self.manifest['papers'][0]['doi']
        self.write_json(self.input_dir / 'corpus-manifest.json', self.manifest)
        result = material_index.build_index(self.input_dir, None)
        self.assertTrue(any('multiple source IDs' in item for item in result['errors']))

    def test_conflicting_alignment_decisions_are_rejected(self):
        conflicting = copy.deepcopy(self.decisions)
        contradictory = dict(conflicting["decisions"][0], decision="kept_distinct")
        conflicting["decisions"].append(contradictory)
        with self.assertRaisesRegex(ValueError, "Only one decision"):
            merge_graphs.merge_graphs(self.primary, self.secondary, conflicting)

    def test_query_replays_payload_even_without_external_plan(self):
        graph = self.merged()
        payload = self.executed_queries(graph)
        payload["queries"][1]["evidence"] = []
        errors, _, _ = validate_graph.validate(graph, self.index, payload, None, "synthetic-demo", False)
        self.assertIn("query_replay", {item["code"] for item in errors})

    def test_output_result_rejects_tampering_after_query_replay(self):
        graph = self.merged()
        payload = self.executed_queries(graph)
        case = {"case_id": graph["case_id"], "output_contract": {"schema": {"properties": {"queries": {"type": "array"}}}}}
        validation = {"valid": True, "graph_sha256": query_graph.graph_hash(graph),
                      "query_results_sha256": query_graph.graph_hash(payload)}
        original = {"case_id": graph["case_id"], "queries": payload["queries"]}
        errors, _, _ = validate_result.validate_result(case, original, graph, payload, validation, self.root)
        self.assertEqual([], errors)
        missing = dict(original, queries=[])
        errors, _, _ = validate_result.validate_result(case, missing, graph, payload, validation, self.root)
        self.assertIn("embedded_queries", {item["code"] for item in errors})
        payload["queries"][0]["question"] = "Unvalidated replacement"
        errors, _, _ = validate_result.validate_result(case, original, graph, payload, validation, self.root)
        self.assertIn("query_validation_fingerprint", {item["code"] for item in errors})

    def test_svg_separates_parallel_edges_by_source(self):
        graph = self.merged()
        positions, edges, width, height = export_graph.layout(graph)
        preview = ET.fromstring(export_graph.svg(graph, positions, edges, width, height))
        ns = "{http://www.w3.org/2000/svg}"
        paths = {item.find(ns + "title").text.split(" | ")[0]: item.get("d")
                 for item in preview.findall(ns + "path")}
        self.assertIn("p-e2", paths)
        self.assertIn("s-e1", paths)
        self.assertNotEqual(paths["p-e2"], paths["s-e1"])

    def test_png_preview_is_real_when_svg_renderer_is_available(self):
        try:
            import pymupdf
        except ImportError:
            self.skipTest("optional PyMuPDF renderer unavailable")
        graph = self.merged()
        positions, edges, width, height = export_graph.layout(graph)
        png = self.root / "synthetic-preview.png"
        renderer = export_graph.render_preview(png, export_graph.svg(graph, positions, edges, width, height),
                                               graph, positions, edges, width, height)
        self.assertEqual("pymupdf_svg", renderer)
        with pymupdf.open(str(png)) as image:
            pix = image[0].get_pixmap()
            self.assertGreater(pix.width, 100)
            self.assertLess(min(pix.samples), 200)

    def test_path_returns_only_shortest_paths(self):
        graph = self.merged()
        template = graph["nodes"][0]
        nodes = {}
        for node_id in ("a", "b", "c"):
            item = copy.deepcopy(template)
            item["node_id"] = node_id
            item["source_ids"] = ["demo-a"]
            item["evidence"] = [ev("demo-a", "a-p1", "Alpha is a method for classifying spectra.")]
            nodes[node_id] = item
        direct = edge("e-direct", "a", "applied_to", "c", "demo-a", ev("demo-a", "a-p1", "Alpha is a method for classifying spectra."))
        first = edge("e-ab", "a", "applied_to", "b", "demo-a", ev("demo-a", "a-p1", "Alpha is a method for classifying spectra."))
        second = edge("e-bc", "b", "applied_to", "c", "demo-a", ev("demo-a", "a-p1", "Alpha is a method for classifying spectra."))
        edges = {item["edge_id"]: item for item in (direct, first, second)}
        result = query_graph.execute_query(
            {"query_id": "qp", "type": "path", "from": "a", "to": "c", "directed": True, "max_depth": 3},
            nodes, edges, []
        )
        self.assertEqual(1, len(result["matches"]))
        self.assertEqual(["e-direct"], result["matches"][0]["edge_ids"])

    def test_unresolved_identity_has_unresolved_change(self):
        decisions = {
            "decisions": [
                {
                    "secondary_node_id": "s-sample",
                    "primary_node_id": "p-sample",
                    "decision": "candidate_unresolved",
                    "rationale": "The shared synthetic label is insufficient to establish specimen identity.",
                    "evidence": [ev("demo-a", "a-p2", "The Gamma sample"), ev("demo-b", "b-p2", "The Gamma sample")],
                }
            ]
        }
        graph = merge_graphs.merge_graphs(self.primary, self.secondary, decisions)
        change = next(item for item in graph["change_log"] if item["target_ids"] == ["p-sample", "s-sample"])
        self.assertEqual("unresolved", change["operation"])
        self.assertEqual("unresolved_identity", graph["uncertainties"][0]["kind"])

    def test_output_contract_and_partial_status(self):
        graph = self.merged()
        payload = self.executed_queries(graph)
        self.write_json(self.root / "knowledge-graph.json", graph)
        self.write_json(self.root / "query-results.json", payload)
        case = {
            "case_id": "synthetic-demo",
            "output_contract": {
                "properties": {
                    "case_id": {"type": "string"},
                    "run_status": {"type": "string", "enum": ["success", "partial"]},
                    "summary": {"type": "string"},
                    "knowledge_graph": {"type": "object"},
                    "query_results": {"type": "array"},
                    "uncertainties": {"type": "array"},
                    "artifacts": {"type": "array"},
                }
            },
        }
        result = {
            "case_id": "synthetic-demo",
            "run_status": "success",
            "summary": "Synthetic contract test",
            "knowledge_graph": graph,
            "query_results": payload["queries"],
            "uncertainties": [],
            "artifacts": ["knowledge-graph.json", "query-results.json"],
        }
        validation = {"valid": True, "graph_sha256": query_graph.graph_hash(graph),
                      "query_results_sha256": query_graph.graph_hash(payload)}
        errors, _, _ = validate_result.validate_result(case, result, graph, payload, validation, self.root)
        self.assertEqual([], errors, msg=json.dumps(errors, ensure_ascii=False))
        missing = copy.deepcopy(result)
        del missing["summary"]
        errors, _, _ = validate_result.validate_result(case, missing, graph, payload, validation, self.root)
        self.assertIn("contract_field", {item["code"] for item in errors})
        partial = copy.deepcopy(result)
        partial["run_status"] = "partial"
        partial["uncertainties"] = [{"kind": "not_reported", "description": "Synthetic limitation"}]
        errors, _, _ = validate_result.validate_result(case, partial, graph, payload, validation, self.root)
        self.assertEqual([], errors, msg=json.dumps(errors, ensure_ascii=False))

    def test_root_and_change_record_constraints(self):
        graph = self.merged()
        graph["topic"] = ""
        graph["change_log"] = [{"operation": "invented", "target_ids": [], "details": ""}]
        errors, _, _ = validate_graph.validate(graph, self.index, None, None, "synthetic-demo", False)
        self.assertIn("root_metadata", {item["code"] for item in errors})
        graph["topic"] = "Synthetic interface test"
        errors, _, _ = validate_graph.validate(graph, self.index, None, None, "synthetic-demo", False)
        codes = {item["code"] for item in errors}
        self.assertIn("change_id", codes)
        self.assertIn("change_operation", codes)

    def test_command_line_and_exports(self):
        primary_path = self.root / "primary.json"
        secondary_path = self.root / "secondary.json"
        decisions_path = self.root / "decisions.json"
        graph_path = self.root / "graph.json"
        index_path = self.root / "index.json"
        plan_path = self.root / "plan.json"
        results_path = self.root / "results.json"
        markdown_path = self.root / "results.md"
        validation_path = self.root / "validation.json"
        case_path = self.root / "case.json"
        result_path = self.root / "result.json"
        result_validation_path = self.root / "result-validation.json"
        graph_for_result = self.merged()
        payload_for_result = self.executed_queries(graph_for_result)
        case_doc = {"case_id": "synthetic-demo"}
        result_doc = {
            "case_id": "synthetic-demo",
            "status": "success",
            "answer": "Synthetic CLI contract test",
            "sources": graph_for_result["sources"],
            "graph": graph_for_result,
            "queries": payload_for_result["queries"],
            "uncertainties": graph_for_result["uncertainties"],
            "change_records": graph_for_result["change_log"],
            "artifacts": [
                "graph.json", "results.json", "results.md", "validation.json",
                "export/knowledge-graph.graphml", "export/knowledge-graph.md", "export/knowledge-graph.svg",
            ],
            "validation": {"valid": True},
        }
        for path, payload in (
            (primary_path, self.primary), (secondary_path, self.secondary),
            (decisions_path, self.decisions), (index_path, self.index), (plan_path, self.plan),
            (case_path, case_doc), (result_path, result_doc),
        ):
            self.write_json(path, payload)
        commands = [
            [
                sys.executable, str(SCRIPTS / "merge_graphs.py"), "--primary", str(primary_path),
                "--secondary", str(secondary_path), "--decisions", str(decisions_path), "--output", str(graph_path),
            ],
            [
                sys.executable, str(SCRIPTS / "query_graph.py"), "--graph", str(graph_path),
                "--queries", str(plan_path), "--output", str(results_path), "--markdown", str(markdown_path),
            ],
            [
                sys.executable, str(SCRIPTS / "validate_graph.py"), "--graph", str(graph_path),
                "--index", str(index_path), "--query-plan", str(plan_path), "--query-results", str(results_path),
                "--case-id", "synthetic-demo", "--output", str(validation_path),
            ],
            [
                sys.executable, str(SCRIPTS / "export_graph.py"), "--graph", str(graph_path),
                "--output-dir", str(self.root / "export"), "--basename", "knowledge-graph",
            ],
            [
                sys.executable, str(SCRIPTS / "validate_result.py"), "--case", str(case_path),
                "--result", str(result_path), "--graph", str(graph_path), "--query-results", str(results_path),
                "--graph-validation", str(validation_path), "--output-dir", str(self.root),
                "--output", str(result_validation_path),
            ],
        ]
        for command in commands:
            completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(0, completed.returncode, msg=completed.stdout + completed.stderr)
        report = json.loads(validation_path.read_text(encoding="utf-8"))
        self.assertTrue(report["valid"], msg=json.dumps(report, ensure_ascii=False))
        result_report = json.loads(result_validation_path.read_text(encoding="utf-8"))
        self.assertTrue(result_report["valid"], msg=json.dumps(result_report, ensure_ascii=False))
        export_dir = self.root / "export"
        for suffix in ("graphml", "md", "svg"):
            self.assertTrue((export_dir / f"knowledge-graph.{suffix}").exists())
        ET.parse(export_dir / "knowledge-graph.graphml")
        ET.parse(export_dir / "knowledge-graph.svg")
        self.assertIn("demo-a", markdown_path.read_text(encoding="utf-8"))

    def test_bootstrap_case_indexes_and_checkpoints(self):
        case_path = self.root / "boot_case.json"
        case_path.write_text(json.dumps({
            "case_id": "boot-graph-01",
            "output_contract": {
                "type": "object",
                "properties": {"status": {"type": "string"}, "answer": {"type": "string"}, "graph": {"type": "object"}},
                "required": ["status", "answer", "graph"],
            },
        }), encoding="utf-8")
        work_dir = self.root / "bwork"
        out_dir = self.root / "bout"
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "bootstrap_case.py"), "--case", str(case_path), "--input", str(self.input_dir), "--work", str(work_dir), "--output", str(out_dir)],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(0, proc.returncode, msg=proc.stdout + proc.stderr)
        summary = json.loads(proc.stdout)
        self.assertEqual(summary["case_id"], "boot-graph-01")
        self.assertEqual(summary["result_checkpoint"], "created_partial")
        self.assertGreaterEqual(len(summary["sources"]), 1)
        self.assertGreater(sum(source["paragraph_count"] for source in summary["sources"]), 0)
        self.assertTrue((work_dir / "material-index.json").is_file())
        self.assertTrue((work_dir / "corpus-digest.md").is_file())
        self.assertTrue((work_dir / "extraction-hints.json").is_file())
        self.assertTrue((work_dir / "contract-summary.json").is_file())
        self.assertTrue((out_dir / "result.json").is_file())

    def test_path_predicate_filters_before_selecting_shortest_evidence(self):
        graph = self.merged()
        record = graph["edges"][0]
        same = self.run_graph_query(
            graph, type="path", **{"from": record["subject"], "to": record["object"]},
            predicate=record["predicate"], directed=True
        )
        self.assertEqual(same["status"], "answered")
        other = self.run_graph_query(
            graph, type="path", **{"from": record["subject"], "to": record["object"]},
            predicate="absent_relation", directed=True
        )
        self.assertEqual(other["status"], "not_reported_in_supplied_corpus")
        self.assertEqual(other["evidence"], [])

    def test_path_rejects_non_boolean_directed(self):
        graph = self.merged()
        res = self.run_graph_query(graph, type="path", **{"from": "p-alpha", "to": "p-beta"}, directed="false")
        self.assertEqual("invalid_query", res["status"])

    def test_analyze_corpus_detects_abbreviations_homonyms_and_signals(self):
        sub_dir = self.root / "homonym_case"
        self.write_json(
            sub_dir / "primary-material.json",
            {
                "source_id": "p1",
                "doi": "10.0000/h1",
                "title": "Study 1",
                "paragraphs": [
                    {
                        "paragraph_id": "p1-1",
                        "section": "Results",
                        "text": "Single crystal (SC) films outperform baselines with 240 mV overpotential; Gomez et al. [3] previously reported 290 mV.",
                    }
                ],
            },
        )
        self.write_json(
            sub_dir / "secondary-material.json",
            {
                "source_id": "p2",
                "doi": "10.0000/h2",
                "title": "Study 2",
                "paragraphs": [
                    {
                        "paragraph_id": "p2-1",
                        "section": "Discussion",
                        "text": "Spin coating (SC) films may increase durability, which we hypothesize is due to grain alignment.",
                    }
                ],
            },
        )
        idx = material_index.build_index(sub_dir, None)
        hints = analyze_corpus.analyze_index(idx)
        self.assertEqual(1, len(hints["homonym_alerts"]))
        self.assertEqual("SC", hints["homonym_alerts"][0]["abbreviation"])
        self.assertTrue(hints["quantitative_cues"])
        self.assertTrue(hints["comparative_cues"])
        self.assertTrue(hints["attribution_cues"])
        digest = analyze_corpus.render_digest_markdown(idx, hints)
        self.assertIn("HOMONYM COLLISION ALERT", digest)
        self.assertIn("[NUM]", digest)
        self.assertIn("[CITE]", digest)
        self.assertIn("[HEDGE]", digest)

    def test_material_index_tables_figures_abstract_and_supplementary_xml(self):
        sub_dir = self.root / "rich_case"
        self.write_json(
            sub_dir / "corpus-manifest.json",
            {
                "papers": [
                    {"source_id": "rich-a", "doi": "10.0000/rich-a", "title": "Rich Paper A"},
                    {"source_id": "rich-b", "doi": "10.0000/rich-b", "title": "Rich Paper B"},
                ]
            },
        )
        self.write_json(
            sub_dir / "primary-material.json",
            {
                "source_id": "rich-a",
                "doi": "10.0000/rich-a",
                "title": "Rich Paper A",
                "abstract": "Abstract mentions Catalyst-A achieving 95% yield.",
                "paragraphs": [{"paragraph_id": "a1", "section": "Methods", "text": "Catalyst-A was tested."}],
                "tables": [
                    {"table_id": "T1", "caption": "Summary metrics", "headers": ["Model", "F1"], "rows": [["M1", "0.92"]]}
                ],
                "figures": [{"figure_id": "F1", "caption": "XRD pattern of Catalyst-A."}],
            },
        )
        self.write_json(
            sub_dir / "secondary-material.json",
            {
                "source_id": "rich-b",
                "doi": "10.0000/rich-b",
                "title": "Rich Paper B",
                "paragraphs": [{"paragraph_id": "b1", "section": "Results", "text": "Catalyst-B achieved 88% yield."}],
            },
        )
        (sub_dir / "secondary-publisher.xml").write_text(
            '<article><front><article-meta><article-id pub-id-type="doi">10.0000/rich-b</article-id>'
            '<article-title>Rich Paper B</article-title></article-meta></front>'
            '<body><sec><title>Results</title><p id="b1">Catalyst-B achieved 88 percent yield.</p>'
            '<table-wrap id="xml-t1"><caption><p>XML Table 1</p></caption></table-wrap></sec></body></article>',
            encoding="utf-8",
        )
        idx = material_index.build_index(sub_dir, None)
        self.assertEqual([], idx["errors"])
        self.assertEqual(["rich-a", "rich-b"], [s["source_id"] for s in idx["sources"]])
        self.assertEqual([], idx["duplicate_conflicts"])
        self.assertEqual(1, len(idx["supplementary_xml"]))
        pids = {(p["source_id"], p["paragraph_id"]) for p in idx["paragraphs"]}
        self.assertIn(("rich-a", "abstract"), pids)
        self.assertIn(("rich-a", "T1"), pids)
        self.assertIn(("rich-a", "F1"), pids)
        self.assertIn(("rich-b", "xml-t1"), pids)

    def test_material_index_standalone_jats_xml_and_markdown(self):
        sub_dir = self.root / "xml_md_case"
        sub_dir.mkdir(parents=True, exist_ok=True)
        (sub_dir / "article1.xml").write_text(
            '<article><front><article-meta><article-id pub-id-type="doi">10.0000/xml1</article-id>'
            '<article-title>XML Article</article-title></article-meta></front>'
            '<body><sec><title>Methods</title><p id="xp1">Method Zeta evaluates spectra.</p></sec></body></article>',
            encoding="utf-8",
        )
        papers_dir = sub_dir / "papers"
        papers_dir.mkdir(parents=True, exist_ok=True)
        (papers_dir / "article2.md").write_text(
            "# Markdown Study\n\n## Results\n\nMethod Zeta improves accuracy to 91%.\n",
            encoding="utf-8",
        )
        idx = material_index.build_index(sub_dir, None)
        self.assertEqual([], idx["errors"])
        self.assertEqual(2, len(idx["sources"]))
        fmts = {s["format"] for s in idx["sources"]}
        self.assertEqual({"jats_xml", "markdown"}, fmts)

    def test_material_index_missing_manifest_file_and_corrupt_pdf_graceful_degradation(self):
        sub_dir = self.root / "degraded_case"
        self.write_json(
            sub_dir / "corpus-manifest.json",
            {
                "papers": [
                    {"source_id": "ok-a", "doi": "10.0000/ok-a", "title": "Valid A", "material_path": "primary-material.json"},
                    {"source_id": "missing-b", "doi": "10.0000/miss-b", "title": "Missing B", "material_path": "absent.json"},
                ]
            },
        )
        self.write_json(
            sub_dir / "primary-material.json",
            {
                "source_id": "ok-a",
                "doi": "10.0000/ok-a",
                "title": "Valid A",
                "paragraphs": [{"paragraph_id": "p1", "section": "Methods", "text": "Only valid source A is readable."}],
            },
        )
        (sub_dir / "broken.pdf").write_bytes(b"NOT A REAL PDF FILE")
        idx = material_index.build_index(sub_dir, None)
        self.assertEqual([], idx["errors"])
        self.assertEqual(["ok-a"], [s["source_id"] for s in idx["sources"]])
        self.assertEqual(1, len(idx["missing_materials"]))
        self.assertEqual("missing-b", idx["missing_materials"][0]["source_id"])
        self.assertEqual(1, len(idx["parse_failures"]))
        self.assertEqual("pdf", idx["parse_failures"][0]["format"])

    def test_prepare_fragment_hydrates_metadata_and_snaps_unicode_punctuation(self):
        sub_dir = self.root / "prep_case"
        self.write_json(
            sub_dir / "primary-material.json",
            {
                "source_id": "doc-1",
                "doi": "10.0000/doc-1",
                "title": "Unicode Punctuation Study",
                "authors": ["Alice Wu"],
                "paragraphs": [
                    {
                        "paragraph_id": "d1-p1",
                        "section": "Results",
                        "text": "The catalyst achieved 240 mV at 10 mA cm\u22122 with a \u201clow\u201d Tafel slope.",
                    }
                ],
            },
        )
        idx = material_index.build_index(sub_dir, None)
        draft = {
            "case_id": "prep-demo",
            "topic": "Unicode quote snapping",
            "nodes": [
                {
                    "node_id": "n1",
                    "type": "Material",
                    "canonical_name": "catalyst",
                    "scope": "concept",
                    "evidence": [
                        {
                            "source_id": "doc-1",
                            "paragraph_id": "d1-p1",
                            "quote": 'The catalyst achieved 240 mV at 10 mA cm-2 with a "low" Tafel slope.',
                        }
                    ],
                }
            ],
            "edges": [],
        }
        frag, report = prepare_fragment.prepare_fragment(draft, idx, source_ids=["doc-1"])
        self.assertEqual("success", report["status"])
        self.assertEqual(1, len(report["snapped_quotes"]))
        self.assertEqual(idx["sources"][0]["sha256"], frag["sources"][0]["sha256"])
        errors, _, _ = validate_graph.validate(frag, idx, None, None, "prep-demo", True)
        self.assertEqual([], errors, msg=json.dumps(errors, ensure_ascii=False))

    def test_suggest_alignments_multi_signal_and_homonym_alerts(self):
        p = copy.deepcopy(self.primary)
        s = copy.deepcopy(self.secondary)
        a1 = ev("demo-a", "a-p1", "Alpha is a method for classifying spectra.")
        b1 = ev("demo-b", "b-p1", "The Alpha method classifies spectra")
        p["nodes"].extend([
            node("p-co2", "Material", "CO_{2}", "concept", "demo-a", a1),
            node("p-res", "Method", "ResNet-50", "concept", "demo-a", a1),
            node("p-auth", "Researcher", "J. Zhang", "study_instance", "demo-a", a1),
            node("p-sc", "Sample", "SC", "study_instance", "demo-a", a1),
        ])
        s["nodes"].extend([
            node("s-co2", "Material", "CO₂", "concept", "demo-b", b1),
            node("s-res", "Method", "ResNet50", "concept", "demo-b", b1),
            node("s-auth", "Researcher", "Jian Zhang", "study_instance", "demo-b", b1),
            node("s-sc", "Method", "SC", "concept", "demo-b", b1),
        ])
        hints = {
            "abbreviations": [],
            "homonym_alerts": [
                {"abbreviation": "SC", "expansions_by_source": {"demo-a": ["single crystal"], "demo-b": ["spin coating"]}}
            ],
        }
        cand = suggest_alignments.suggest(p, s, hints=hints)
        pairs = {(c["primary_node_id"], c["secondary_node_id"]): c for c in cand["candidates"]}
        self.assertIn(("p-co2", "s-co2"), pairs)
        self.assertIn(("p-res", "s-res"), pairs)
        self.assertIn(("p-auth", "s-auth"), pairs)
        self.assertTrue(pairs[("p-auth", "s-auth")]["homonym_risk"])
        self.assertIn(("p-sc", "s-sc"), pairs)
        self.assertTrue(pairs[("p-sc", "s-sc")]["homonym_risk"])
        self.assertTrue(any("corpus_homonym_collision_detected" in r for r in pairs[("p-sc", "s-sc")]["match_reasons"]))
        tpl = suggest_alignments.build_decisions_template(cand)
        self.assertTrue(all(d["decision"] == "REVIEW_REQUIRED" for d in tpl["decisions"]))
        self.assertTrue(all(len(d["evidence"]) == 2 for d in tpl["decisions"]))

    def test_merge_rejects_unreviewed_placeholder_decision(self):
        unreviewed = {
            "decisions": [
                {
                    "primary_node_id": "p-alpha",
                    "secondary_node_id": "s-alpha",
                    "decision": "REVIEW_REQUIRED",
                    "rationale": "",
                    "evidence": [
                        ev("demo-a", "a-p1", "Alpha is a method for classifying spectra."),
                        ev("demo-b", "b-p1", "The Alpha method classifies spectra"),
                    ],
                }
            ]
        }
        with self.assertRaisesRegex(ValueError, "REVIEW_REQUIRED"):
            merge_graphs.merge_graphs(self.primary, self.secondary, unreviewed)

    def test_three_paper_incremental_merge_preserves_all_existing_ids(self):
        g12 = self.merged()
        third_source = {
            "source_id": "demo-c",
            "doi": "10.0000/synthetic-c",
            "title": "Synthetic paper C",
            "authors": ["Example Author C"],
            "material_path": str(self.input_dir / "third.json"),
            "sha256": None,
            "paragraph_count": 1,
        }
        c1 = ev("demo-c", "c-p1", "Alpha also analyzes infrared spectra.")
        third = self.empty_graph(third_source)
        third["nodes"] = [
            node("t-alpha", "Method", "Alpha", "concept", "demo-c", c1),
            node("t-ir", "Task", "Infrared spectra", "concept", "demo-c", c1),
        ]
        third["edges"] = [edge("t-e1", "t-alpha", "applied_to", "t-ir", "demo-c", c1)]
        dec3 = {
            "decisions": [
                {
                    "primary_node_id": "p-alpha",
                    "secondary_node_id": "t-alpha",
                    "decision": "merged",
                    "rationale": "Same Alpha method across third paper.",
                    "evidence": [ev("demo-a", "a-p1", "Alpha is a method for classifying spectra."), c1],
                }
            ]
        }
        g123 = merge_graphs.merge_graphs(g12, third, dec3)
        self.assertEqual(3, len(g123["sources"]))
        self.assertEqual(2, len(g123["metadata"]["incremental_updates"]))
        self.assertEqual(0, g123["metadata"]["incremental_update"]["primary_node_ids_renumbered"])
        alpha = next(n for n in g123["nodes"] if n["node_id"] == "p-alpha")
        self.assertEqual(["demo-a", "demo-b", "demo-c"], alpha["source_ids"])

    def test_audit_graph_detects_opposing_predicates_numeric_discrepancies_and_hallucinations(self):
        graph = self.merged()
        # Add opposing predicates between p-alpha and p-task across demo-a and demo-b
        graph["edges"].append(
            edge("e-inc", "p-alpha", "increases", "p-task", "demo-a", ev("demo-a", "a-p1", "Alpha is a method for classifying spectra."))
        )
        graph["edges"].append(
            edge("e-dec", "p-alpha", "decreases", "p-task", "demo-b", ev("demo-b", "b-p1", "The Alpha method classifies spectra"))
        )
        # Add cross-paper attribute discrepancy on p-alpha
        graph["nodes"][0]["attributes"] = [
            {"name": "score", "value": 92, "unit": "%", "source_id": "demo-a", "conditions": "T=25C", "evidence": [ev("demo-a", "a-p1", "Alpha is a method for classifying spectra.")]},
            {"name": "score", "value": 78, "unit": "%", "source_id": "demo-b", "conditions": "T=25C", "evidence": [ev("demo-b", "b-p1", "The Alpha method classifies spectra")]},
        ]
        # Add hallucinated ungrounded node
        graph["nodes"].append(
            node("p-halluc", "Method", "Quantum Transformer", "concept", "demo-a", ev("demo-a", "a-p1", "Alpha is a method for classifying spectra."))
        )
        report = audit_graph.audit_graph(graph)
        self.assertGreaterEqual(report["summary"]["opposing_relation_alerts"], 1)
        self.assertGreaterEqual(report["summary"]["attribute_discrepancies"], 1)
        self.assertGreaterEqual(report["summary"]["ungrounded_nodes"], 1)
        self.assertIn("p-halluc", {n["node_id"] for n in report["ungrounded_nodes"]})

    def test_validate_graph_checks_hypothesis_strength_grounding_and_citation_warnings(self):
        graph = copy.deepcopy(self.primary)
        # Bad hypothesis strength
        bad_hyp = edge("p-hyp", "p-alpha", "causes", "p-task", "demo-a", ev("demo-a", "a-p1", "Alpha is a method for classifying spectra."))
        bad_hyp["claim_type"] = "author_hypothesis"
        bad_hyp["evidence_strength"] = "direct"
        graph["edges"].append(bad_hyp)
        # Ungrounded node
        graph["nodes"].append(
            node("p-extra", "Concept", "Unmentioned Phenomenon", "concept", "demo-a", ev("demo-a", "a-p1", "Alpha is a method for classifying spectra."))
        )
        errors, warnings, _ = validate_graph.validate(graph, self.index, None, None, "synthetic-demo", True)
        self.assertIn("hypothesis_strength", {e["code"] for e in errors})
        self.assertIn("entity_not_grounded_in_quote", {w["code"] for w in warnings})

    def test_query_subgraph_and_conflicts_and_uncertainties_types(self):
        graph = self.merged()
        nodes = {n["node_id"]: n for n in graph["nodes"]}
        edges = {e["edge_id"]: e for e in graph["edges"]}
        sg = query_graph.execute_query(
            {"query_id": "qsg", "type": "subgraph", "node": "p-alpha", "max_depth": 1},
            nodes, edges, graph["alignments"], graph["conflicts"], graph["uncertainties"],
        )
        self.assertEqual("answered", sg["status"])
        self.assertGreaterEqual(sg["subgraph"]["edge_count"], 3)
        self.assertTrue(sg["answer_summary"])
        cu = query_graph.execute_query(
            {"query_id": "qcu", "type": "conflicts_and_uncertainties"},
            nodes, edges, graph["alignments"], graph["conflicts"], graph["uncertainties"],
        )
        self.assertEqual("answered", cu["status"])
        self.assertTrue(any(m["record_type"] == "conflict" for m in cu["matches"]))

    def test_assemble_result_respects_custom_contract_and_additional_properties_false(self):
        graph = self.merged()
        payload = self.executed_queries(graph)
        out_dir = self.root / "asm_out"
        out_dir.mkdir(parents=True, exist_ok=True)
        self.write_json(out_dir / "knowledge-graph.json", graph)
        self.write_json(out_dir / "query-results.json", payload)
        validation = {
            "valid": True,
            "mode": "complete",
            "graph_sha256": query_graph.graph_hash(graph),
            "query_results_sha256": query_graph.graph_hash(payload),
        }
        self.write_json(out_dir / "validation.json", validation)
        case = {
            "case_id": "synthetic-demo",
            "output_contract": {
                "type": "object",
                "additionalProperties": False,
                "required": ["case_id", "run_status", "summary", "knowledge_graph", "query_results", "artifacts"],
                "properties": {
                    "case_id": {"type": "string"},
                    "run_status": {"type": "string", "enum": ["success", "partial"]},
                    "summary": {"type": "string"},
                    "knowledge_graph": {"type": "object"},
                    "query_results": {"type": "array"},
                    "artifacts": {"type": "array"},
                },
            },
        }
        assembled = assemble_result.assemble_result(
            case, graph, payload, validation, out_dir, draft={"summary": "Custom synthesized answer."}
        )
        self.assertEqual(
            {"case_id", "run_status", "summary", "knowledge_graph", "query_results", "artifacts"},
            set(assembled.keys()),
        )
        errors, _, _ = validate_result.validate_result(case, assembled, graph, payload, validation, out_dir)
        self.assertEqual([], errors, msg=json.dumps(errors, ensure_ascii=False))

    def test_validate_result_allows_single_source_success_and_blocks_success_on_missing_material(self):
        single = copy.deepcopy(self.primary)
        plan3 = {
            "queries": [
                {"query_id": "q1", "type": "find_entity", "name": "Alpha"},
                {"query_id": "q2", "type": "neighbors", "node": "p-alpha"},
                {"query_id": "q3", "type": "relation", "predicate": "uses"},
            ]
        }
        nodes = {n["node_id"]: n for n in single["nodes"]}
        edges = {e["edge_id"]: e for e in single["edges"]}
        qres = [query_graph.execute_query(s, nodes, edges, []) for s in plan3["queries"]]
        payload = {"case_id": single["case_id"], "graph_sha256": query_graph.graph_hash(single), "query_count": 3, "queries": qres, "invalid_query_count": 0}
        validation = {"valid": True, "graph_sha256": query_graph.graph_hash(single), "query_results_sha256": query_graph.graph_hash(payload)}
        case = {"case_id": "synthetic-demo"}
        result = assemble_result.assemble_result(case, single, payload, validation, self.root)
        errors, _, _ = validate_result.validate_result(case, result, single, payload, validation, self.root)
        self.assertEqual([], errors, msg=json.dumps(errors, ensure_ascii=False))
        # Now add missing_material uncertainty and verify success is rejected
        single["uncertainties"].append(
            {"uncertainty_id": "u-miss", "kind": "missing_material", "description": "Second paper absent", "source_ids": [], "paragraph_ids": [], "related_node_ids": [], "related_edge_ids": [], "evidence": []}
        )
        payload["graph_sha256"] = query_graph.graph_hash(single)
        validation["graph_sha256"] = query_graph.graph_hash(single)
        validation["query_results_sha256"] = query_graph.graph_hash(payload)
        result["graph"] = single
        result["status"] = "success"
        errors, _, _ = validate_result.validate_result(case, result, single, payload, validation, self.root)
        self.assertIn("success_despite_material_failure", {e["code"] for e in errors})

    def test_export_svg_contains_legend_and_cross_paper_gold_ring(self):
        graph = self.merged()
        positions, edges, width, height = export_graph.layout(graph)
        svg_text = export_graph.svg(graph, positions, edges, width, height)
        self.assertIn("Gold ring = cross-paper merged", svg_text)
        self.assertIn('stroke="#f39c12"', svg_text)
        md_text = export_graph.markdown(graph)
        self.assertIn("```mermaid", md_text)
        self.assertIn("## Overview", md_text)

    def test_synthetic_3paper_demo_script_runs_cleanly(self):
        demo_script = SKILL_ROOT / "examples" / "synthetic-electrocatalysis-demo" / "run_demo.py"
        proc = subprocess.run([sys.executable, "-B", str(demo_script)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, proc.returncode, msg=proc.stdout + proc.stderr)
        self.assertIn("completed successfully", proc.stdout)

    def test_structured_abstract_and_bibliography_doi_isolation(self):
        sub_dir = self.root / "bib_case"
        self.write_json(
            sub_dir / "corpus-manifest.json",
            {
                "papers": [
                    {"source_id": "p-one", "doi": "10.0000/one", "title": "Paper One"},
                    {"source_id": "p-two", "doi": "10.0000/two", "title": "Paper Two"},
                ]
            },
        )
        self.write_json(
            sub_dir / "primary-material.json",
            {
                "source_id": "p-one",
                "metadata": {"doi": "10.0000/one", "title": "Paper One", "authors": ["Lin Wei"]},
                "abstract": [{"paragraph_id": "abs-1", "text": "Structured abstract paragraph for Paper One."}],
                "paragraphs": [{"paragraph_id": "p1", "section": "Body", "text": "Paper One body text."}],
            },
        )
        self.write_json(
            sub_dir / "secondary-material.json",
            {
                "source_id": "p-two",
                "doi": "10.0000/two",
                "title": "Paper Two",
                "paragraphs": [{"paragraph_id": "p2", "section": "Body", "text": "Paper Two cites Paper One."}],
                "references": [
                    {"id": "ref1", "doi": "10.0000/one", "text": "Bibliography citation to Paper One should never leak into p-one!"}
                ],
            },
        )
        idx = material_index.build_index(sub_dir, None)
        self.assertEqual([], idx["errors"])
        p1_pids = {p["paragraph_id"] for p in idx["paragraphs"] if p["source_id"] == "p-one"}
        self.assertIn("abs-1", p1_pids)
        self.assertNotIn("ref1", p1_pids)
        p1_src = next(s for s in idx["sources"] if s["source_id"] == "p-one")
        self.assertEqual(["Lin Wei"], p1_src["authors"])

    def test_supplementary_xml_table_does_not_overwrite_json_sha256(self):
        sub_dir = self.root / "xml_sha_case"
        self.write_json(
            sub_dir / "secondary-material.json",
            {
                "source_id": "sec-1",
                "doi": "10.0000/sec1",
                "title": "Secondary Paper",
                "paragraphs": [{"paragraph_id": "z-p1", "section": "Body", "text": "Body paragraph."}],
            },
        )
        (sub_dir / "secondary-publisher.xml").write_text(
            '<article><front><article-meta><article-id pub-id-type="doi">10.0000/sec1</article-id></article-meta></front>'
            '<body><table-wrap id="aaa-t1"><caption><p>Early sorting XML table</p></caption></table-wrap></body></article>',
            encoding="utf-8",
        )
        idx = material_index.build_index(sub_dir, None)
        src = idx["sources"][0]
        self.assertTrue(src["material_path"].endswith("secondary-material.json"))
        self.assertIsNotNone(src["sha256"])

    def test_chinese_abbreviations_and_short_formula_matching(self):
        sub_dir = self.root / "zh_case"
        self.write_json(
            sub_dir / "primary-material.json",
            {
                "source_id": "zh-a",
                "doi": "10.0000/zha",
                "title": "中文催化论文",
                "paragraphs": [{"paragraph_id": "z1", "section": "引言", "text": "析氧反应（OER）与H_{2}生成过程备受关注。"}],
            },
        )
        self.write_json(
            sub_dir / "secondary-material.json",
            {
                "source_id": "zh-b",
                "doi": "10.0000/zhb",
                "title": "English Paper",
                "paragraphs": [{"paragraph_id": "e1", "section": "Results", "text": "Oxygen evolution reaction (OER) and H₂ evolution."}],
            },
        )
        idx = material_index.build_index(sub_dir, None)
        hints = analyze_corpus.analyze_index(idx)
        zh_defs = [a for a in hints["abbreviations"] if a["source_id"] == "zh-a" and a["abbreviation"] == "OER"]
        self.assertTrue(zh_defs)
        p = {"nodes": [node("pa", "Task", "析氧反应（OER）", "concept", "zh-a", ev("zh-a", "z1", "析氧反应（OER）")),
                       node("ph2", "Material", "H_{2}", "concept", "zh-a", ev("zh-a", "z1", "H_{2}"))]}
        s = {"nodes": [node("sb", "Task", "OER", "concept", "zh-b", ev("zh-b", "e1", "OER")),
                       node("sh2", "Material", "H₂", "concept", "zh-b", ev("zh-b", "e1", "H₂"))]}
        cands = suggest_alignments.suggest(p, s, hints=hints)
        pairs = {(c["primary_node_id"], c["secondary_node_id"]) for c in cands["candidates"]}
        self.assertIn(("pa", "sb"), pairs)
        self.assertIn(("ph2", "sh2"), pairs)

    def test_prepare_fragment_micro_sign_and_cited_strength_inference(self):
        sub_dir = self.root / "micro_case"
        self.write_json(
            sub_dir / "primary-material.json",
            {
                "source_id": "m1",
                "doi": "10.0000/m1",
                "title": "Micro Study",
                "paragraphs": [{"paragraph_id": "mp1", "section": "Intro", "text": "Prior work reported 10 \u03bcm films."}],
            },
        )
        idx = material_index.build_index(sub_dir, None)
        draft = {
            "case_id": "micro",
            "topic": "Micro test",
            "nodes": [
                {"node_id": "n1", "type": "Material", "canonical_name": "films", "scope": "concept",
                 "evidence": [{"paragraph_id": "mp1", "quote": "10 \u00b5m films."}]},
                {"node_id": "n2", "type": "Metric", "canonical_name": "10 \u03bcm", "scope": "concept",
                 "evidence": [{"paragraph_id": "mp1", "quote": "10 \u00b5m films."}]},
            ],
            "edges": [
                {"edge_id": "e1", "subject": "n1", "predicate": "has_value", "object": "n2",
                 "claim_type": "cited_report",
                 "evidence": [{"paragraph_id": "mp1", "quote": "Prior work reported 10 \u00b5m films."}]}
            ],
        }
        frag, report = prepare_fragment.prepare_fragment(draft, idx, source_ids=["m1"])
        self.assertEqual("success", report["status"])
        self.assertEqual("secondary", frag["edges"][0]["evidence_strength"])
        self.assertEqual("secondary", frag["edges"][0]["evidence"][0]["strength"])
        errors, _, _ = validate_graph.validate(frag, idx, None, None, "micro", True)
        self.assertEqual([], errors, msg=json.dumps(errors, ensure_ascii=False))

    def test_paper_and_researcher_nodes_grounded_via_source_metadata(self):
        graph = copy.deepcopy(self.primary)
        graph["nodes"].append(
            node("p-author", "Researcher", "Example Author A", "study_instance", "demo-a", ev("demo-a", "a-p1", "Alpha is a method for classifying spectra."))
        )
        graph["nodes"].append(
            node("p-paper", "Paper", "Synthetic paper A", "study_instance", "demo-a", ev("demo-a", "a-p1", "Alpha is a method for classifying spectra."))
        )
        errors, warnings, _ = validate_graph.validate(graph, self.index, None, None, "synthetic-demo", True)
        self.assertEqual([], errors)
        self.assertNotIn("entity_not_grounded_in_quote", {w["code"] for w in warnings})

    def test_assemble_result_populates_evidence_field_for_evidence_only_contract(self):
        graph = self.merged()
        payload = self.executed_queries(graph)
        validation = {"valid": True, "graph_sha256": query_graph.graph_hash(graph), "query_results_sha256": query_graph.graph_hash(payload)}
        case = {
            "case_id": "synthetic-demo",
            "output_contract": {
                "type": "object",
                "additionalProperties": False,
                "required": ["case_id", "status", "answer", "evidence", "uncertainties"],
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string"},
                    "answer": {"type": "string"},
                    "evidence": {"type": "array"},
                    "uncertainties": {"type": "array"},
                },
            },
        }
        assembled = assemble_result.assemble_result(case, graph, payload, validation, self.root, draft={"answer": "Grounded answer."})
        self.assertGreater(len(assembled["evidence"]), 0)
        errors, _, _ = validate_result.validate_result(case, assembled, graph, payload, validation, self.root)
        self.assertEqual([], errors, msg=json.dumps(errors, ensure_ascii=False))

    def test_large_graph_export_avoids_node_overlap(self):
        big = copy.deepcopy(self.primary)
        base_ev = ev("demo-a", "a-p1", "Alpha is a method for classifying spectra.")
        big["nodes"] = [node(f"n{i:02d}", "Concept", f"Entity {i}", "concept", "demo-a", base_ev) for i in range(28)]
        big["edges"] = [edge(f"e{i:02d}", f"n{i:02d}", "uses", f"n{(i + 1) % 28:02d}", "demo-a", base_ev) for i in range(28)]
        positions, edges, width, height = export_graph.layout(big)
        self.assertGreater(width, 1600)
        svg_text = export_graph.svg(big, positions, edges, width, height)
        ET.fromstring(svg_text)

    def test_kg_engine_init_and_build_end_to_end_with_auto_relocate(self):
        work = self.root / "eng_work"
        out = self.root / "eng_out"
        case_path = self.root / "eng_case.json"
        self.write_json(case_path, {"case_id": "synthetic-demo"})
        proc_init = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "kg_engine.py"), "init",
             "--case", str(case_path), "--input", str(self.input_dir), "--work", str(work), "--output", str(out)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(0, proc_init.returncode, msg=proc_init.stdout + proc_init.stderr)
        init_json = json.loads(proc_init.stdout)
        self.assertEqual("multi_paper_build", init_json["case_mode"])
        self.assertTrue((work / "case-brief.md").is_file())
        self.assertTrue((work / "pre-extracted-seeds.json").is_file())

        # Intentionally mis-cite paragraph_id 'a-p2' for a quote that uniquely lives in 'a-p1' -> auto-relocates!
        spec = {
            "case_id": "synthetic-demo",
            "topic": "Unified engine auto-relocate test",
            "sources": {
                "demo-a": {
                    "nodes": [
                        {"id": "p-alpha", "type": "Method", "name": "Alpha", "scope": "concept", "ev": [{"p": "a-p2", "q": "Alpha is a method for classifying spectra."}]},
                        {"id": "p-beta", "type": "Method", "name": "Beta transform", "scope": "concept", "ev": [{"p": "a-p1", "q": "Alpha uses the Beta transform."}]},
                    ],
                    "edges": [
                        {"id": "p-e1", "s": "p-alpha", "p": "uses", "o": "p-beta", "cond": "Synthetic A", "claim": "author_result", "ev": [{"p": "a-p1", "q": "Alpha uses the Beta transform."}]}
                    ],
                },
                "demo-b": {
                    "nodes": [
                        {"id": "s-alpha", "type": "Method", "name": "Alpha method", "scope": "concept", "aliases": ["Alpha"], "ev": [{"p": "b-p1", "q": "The Alpha method classifies spectra"}]},
                        {"id": "s-sample", "type": "Sample", "name": "Gamma sample", "scope": "study_instance", "ev": [{"p": "b-p2", "q": "The Gamma sample was synthesized only in synthetic paper B."}]},
                    ],
                    "edges": [
                        {"id": "s-e1", "s": "s-alpha", "p": "applied_to", "o": "s-sample", "cond": "Synthetic B", "claim": "author_result", "ev": [{"p": "b-p1", "q": "The Alpha method classifies spectra"}]}
                    ],
                },
            },
            "alignments": [
                {"primary": "p-alpha", "secondary": "s-alpha", "decision": "merged", "rationale": "Same Alpha classification method."}
            ],
            "queries": [
                {"query_id": "q1", "question": "What does Alpha use?", "type": "relation", "subject": "p-alpha", "predicate": "uses"},
                {"query_id": "q2", "question": "Compare Alpha across sources.", "type": "compare", "node": "p-alpha"},
                {"query_id": "q3", "question": "Any contradicts?", "type": "relation", "predicate": "contradicts"},
            ],
            "answer": "Alpha uses Beta transform (demo-a/a-p1) and is applied to Gamma sample (demo-b/b-p1).",
        }
        spec_path = work / "kg-spec.json"
        self.write_json(spec_path, spec)
        proc_build = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "kg_engine.py"), "build",
             "--spec", str(spec_path), "--case", str(case_path), "--index", str(work / "material-index.json"),
             "--work", str(work), "--output", str(out)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(0, proc_build.returncode, msg=proc_build.stdout + proc_build.stderr)
        report = json.loads(proc_build.stdout)
        self.assertTrue(report["valid"])
        self.assertEqual("success", report["result_status"])

    def test_kg_engine_build_catches_undecided_alignment_candidates(self):
        work = self.root / "undec_work"
        out = self.root / "undec_out"
        case_path = self.root / "undec_case.json"
        self.write_json(case_path, {"case_id": "synthetic-demo"})
        subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "kg_engine.py"), "init",
             "--case", str(case_path), "--input", str(self.input_dir), "--work", str(work), "--output", str(out)],
            check=True, capture_output=True, text=True, encoding="utf-8",
        )
        spec = {
            "case_id": "synthetic-demo",
            "topic": "Undecided candidate check",
            "sources": {
                "demo-a": {"nodes": [{"id": "p-alpha", "type": "Method", "name": "Alpha", "scope": "concept", "ev": [{"p": "a-p1", "q": "Alpha is a method for classifying spectra."}]}], "edges": []},
                "demo-b": {"nodes": [{"id": "s-alpha", "type": "Method", "name": "Alpha", "scope": "concept", "ev": [{"p": "b-p1", "q": "The Alpha method classifies spectra"}]}], "edges": []},
            },
            "alignments": [],
            "queries": [],
        }
        self.write_json(work / "kg-spec.json", spec)
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "kg_engine.py"), "build",
             "--spec", str(work / "kg-spec.json"), "--strict-alignments",
             "--case", str(case_path), "--index", str(work / "material-index.json"),
             "--work", str(work), "--output", str(out)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(1, proc.returncode)
        rep = json.loads(proc.stdout)
        self.assertEqual("needs_alignment_review", rep["status"])
        self.assertEqual(1, len(rep["undecided_candidates"]))

    def test_kg_engine_incremental_update_on_existing_base_graph(self):
        inc_in = self.root / "inc_in"
        work = self.root / "inc_work"
        out = self.root / "inc_out"
        self.write_json(inc_in / "case.json", {"case_id": "synthetic-demo"})
        self.write_json(inc_in / "corpus-manifest.json", self.manifest)
        self.write_json(inc_in / "primary-material.json", self.primary_material)
        self.write_json(inc_in / "secondary-material.json", self.secondary_material)
        base_graph_path = inc_in / "existing-graph.json"
        self.write_json(base_graph_path, self.primary)

        proc_init = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "kg_engine.py"), "init",
             "--case", str(inc_in / "case.json"), "--input", str(inc_in), "--work", str(work), "--output", str(out)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(0, proc_init.returncode, msg=proc_init.stdout + proc_init.stderr)
        init_json = json.loads(proc_init.stdout)
        self.assertEqual("incremental_update", init_json["case_mode"])
        self.assertEqual(1, len(init_json["existing_graphs"]))

        spec = {
            "case_id": "synthetic-demo",
            "topic": "Incremental update onto existing graph",
            "sources": {
                "demo-b": {
                    "nodes": [
                        {"id": "s-alpha", "type": "Method", "name": "Alpha method", "scope": "concept", "aliases": ["Alpha"], "ev": [{"p": "b-p1", "q": "The Alpha method classifies spectra"}]},
                        {"id": "s-task", "type": "Task", "name": "Classifying spectra", "scope": "concept", "ev": [{"p": "b-p1", "q": "The Alpha method classifies spectra"}]},
                        {"id": "s-sample", "type": "Sample", "name": "Gamma sample", "scope": "study_instance", "ev": [{"p": "b-p2", "q": "The Gamma sample was synthesized only in synthetic paper B."}]},
                    ],
                    "edges": [
                        {"id": "s-e1", "s": "s-alpha", "p": "applied_to", "o": "s-task", "cond": "Synthetic B", "claim": "author_result", "ev": [{"p": "b-p1", "q": "The Alpha method classifies spectra"}]}
                    ],
                }
            },
            "alignments": [
                {"primary": "p-alpha", "secondary": "s-alpha", "decision": "merged", "rationale": "Same Alpha method."},
                {"primary": "p-task", "secondary": "s-task", "decision": "merged", "rationale": "Same classification task."},
                {"primary": "p-sample", "secondary": "s-sample", "decision": "kept_distinct", "rationale": "Distinct specimens synthesized in separate papers."},
            ],
            "queries": [
                {"query_id": "q1", "question": "Compare Alpha across sources.", "type": "compare", "node": "p-alpha"},
                {"query_id": "q2", "question": "What does Alpha use?", "type": "relation", "subject": "p-alpha", "predicate": "uses"},
                {"query_id": "q3", "question": "Check conflicts and boundaries.", "type": "conflicts_and_uncertainties"},
            ],
            "answer": "Incrementally added demo-b onto existing demo-a graph with zero ID renumbering.",
        }
        self.write_json(work / "kg-spec.json", spec)
        proc_build = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "kg_engine.py"), "build",
             "--spec", str(work / "kg-spec.json"), "--base-graph", str(base_graph_path),
             "--case", str(inc_in / "case.json"), "--index", str(work / "material-index.json"),
             "--work", str(work), "--output", str(out)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(0, proc_build.returncode, msg=proc_build.stdout + proc_build.stderr)
        rep = json.loads(proc_build.stdout)
        self.assertTrue(rep["valid"])
        merged = json.loads((out / "knowledge-graph.json").read_text(encoding="utf-8"))
        self.assertEqual(0, merged["metadata"]["incremental_update"]["primary_node_ids_renumbered"])
        self.assertEqual(2, len(merged["sources"]))

    def test_kg_engine_degraded_missing_and_corrupt_pdf_produces_valid_partial(self):
        deg_in = self.root / "deg_eng_in"
        work = self.root / "deg_eng_work"
        out = self.root / "deg_eng_out"
        self.write_json(deg_in / "case.json", {"case_id": "deg-case"})
        self.write_json(
            deg_in / "corpus-manifest.json",
            {"papers": [{"source_id": "ok-a", "doi": "10.0000/oka", "title": "Valid A", "material_path": "primary-material.json"},
                        {"source_id": "miss-b", "doi": "10.0000/missb", "title": "Missing B", "material_path": "absent.json"}]},
        )
        self.write_json(
            deg_in / "primary-material.json",
            {"source_id": "ok-a", "doi": "10.0000/oka", "title": "Valid A",
             "paragraphs": [{"paragraph_id": "p1", "section": "Methods", "text": "Alpha uses Beta transform."}]},
        )
        (deg_in / "broken.pdf").write_bytes(b"BAD_PDF")
        subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "kg_engine.py"), "init",
             "--case", str(deg_in / "case.json"), "--input", str(deg_in), "--work", str(work), "--output", str(out)],
            check=True, capture_output=True, text=True, encoding="utf-8",
        )
        spec = {
            "case_id": "deg-case",
            "topic": "Partial degraded corpus",
            "sources": {
                "ok-a": {
                    "nodes": [
                        {"id": "p-a", "type": "Method", "name": "Alpha", "scope": "concept", "ev": [{"p": "p1", "q": "Alpha uses Beta transform."}]},
                        {"id": "p-b", "type": "Method", "name": "Beta transform", "scope": "concept", "ev": [{"p": "p1", "q": "Alpha uses Beta transform."}]},
                    ],
                    "edges": [
                        {"id": "p-e1", "s": "p-a", "p": "uses", "o": "p-b", "cond": "所供正文未报告", "claim": "author_result", "ev": [{"p": "p1", "q": "Alpha uses Beta transform."}]}
                    ],
                }
            },
            "answer": "Partial graph built from ok-a; miss-b is missing and broken.pdf failed parsing.",
        }
        self.write_json(work / "kg-spec.json", spec)
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "kg_engine.py"), "build",
             "--spec", str(work / "kg-spec.json"), "--case", str(deg_in / "case.json"),
             "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(0, proc.returncode, msg=proc.stdout + proc.stderr)
        rep = json.loads(proc.stdout)
        self.assertTrue(rep["valid"])
        self.assertEqual("partial", rep["result_status"])
        self.assertEqual(3, rep["counts"]["queries"])  # auto-augmented to >=3!

    def test_builtin_ablation_benchmark_passes_all_scenarios(self):
        bench = SKILL_ROOT / "benchmarks" / "run_ablation.py"
        proc = subprocess.run([sys.executable, "-B", str(bench)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, proc.returncode, msg=proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["total"], data["passed"])

    def test_material_index_identical_text_different_section_has_no_duplicate_conflict(self):
        sub_dir = self.root / "dup_sec_case"
        self.write_json(
            sub_dir / "primary-material.json",
            {
                "source_id": "demo-x",
                "doi": "10.0000/dx",
                "title": "Section Test",
                "paragraphs": [{"paragraph_id": "p1", "section": "Results", "text": "Identical text across serializations."}],
            },
        )
        self.write_json(
            sub_dir / "material.json",
            {
                "documents": [
                    {
                        "source_id": "demo-x",
                        "doi": "10.0000/dx",
                        "paragraphs": [{"paragraph_id": "p1", "text": "Identical text across serializations."}],
                    }
                ]
            },
        )
        idx = material_index.build_index(sub_dir, None)
        self.assertEqual([], idx["errors"])
        self.assertEqual([], idx["duplicate_conflicts"])
        self.assertEqual(1, len(idx["paragraphs"]))
        self.assertEqual("Results", idx["paragraphs"][0]["section"])

    def test_material_index_non_jats_section_fallback_and_recursive_subdir(self):
        sub_dir = self.root / "non_jats_case"
        nested = sub_dir / "archive" / "sub"
        nested.mkdir(parents=True, exist_ok=True)
        self.write_json(
            nested / "study_alpha.json",
            {
                "title": "Non-JATS Section Study",
                "sections": [
                    {"heading": "Introduction", "text": "Section fallback extracts unlabeled section text cleanly."},
                    {"heading": "Methods", "paragraphs": ["Paragraph one in methods.", "Paragraph two in methods."]},
                ],
            },
        )
        idx = material_index.build_index(sub_dir, None)
        self.assertEqual([], idx["errors"])
        self.assertEqual(["study_alpha"], [s["source_id"] for s in idx["sources"]])
        self.assertEqual(3, len(idx["paragraphs"]))

    def test_prepare_fragment_snaps_jats_subscript_and_superscript_spacing(self):
        sub_dir = self.root / "jats_snap_case"
        self.write_json(
            sub_dir / "primary-material.json",
            {
                "source_id": "js1",
                "doi": "10.0000/js1",
                "title": "JATS Spacing",
                "paragraphs": [
                    {
                        "paragraph_id": "p1",
                        "section": "Results",
                        "text": "The CO 2 reduction catalyst achieved 240 mV at 10 mA cm \u22122 in Ref. [ 12 , 15 ].",
                    }
                ],
            },
        )
        idx = material_index.build_index(sub_dir, None)
        draft = {
            "case_id": "jats-snap",
            "topic": "JATS spacing snap",
            "nodes": [
                {
                    "node_id": "n1",
                    "type": "Material",
                    "canonical_name": "CO 2 reduction catalyst",
                    "scope": "concept",
                    "evidence": [
                        {"source_id": "js1", "paragraph_id": "p1", "quote": "The CO2 reduction catalyst achieved 240 mV at 10 mA cm-2 in Ref. [12, 15]."}
                    ],
                }
            ],
            "edges": [],
        }
        frag, report = prepare_fragment.prepare_fragment(draft, idx, source_ids=["js1"])
        self.assertEqual("success", report["status"])
        self.assertEqual("snapped_jats_spacing", report["snapped_quotes"][0]["before"] and "snapped_jats_spacing")
        errors, _, _ = validate_graph.validate(frag, idx, None, None, "jats-snap", True)
        self.assertEqual([], errors, msg=json.dumps(errors, ensure_ascii=False))

    def test_suggest_alignments_suppresses_distinct_numbers_and_demotes_jaccard(self):
        ev_a = ev("demo-a", "a-p1", "Alpha is a method for classifying spectra.")
        ev_b = ev("demo-b", "b-p1", "The Alpha method classifies spectra")
        p = {
            "nodes": [
                node("p-r18", "Method", "ResNet-18", "concept", "demo-a", ev_a),
                node("p-res1", "Result", "240 mV at 10 mA cm-2", "study_instance", "demo-a", ev_a),
                node("p-j1", "Concept", "electrochemical oxygen evolution rate", "concept", "demo-a", ev_a),
            ]
        }
        s = {
            "nodes": [
                node("s-r50", "Method", "ResNet-50", "concept", "demo-b", ev_b),
                node("s-res2", "Result", "215 mV at 10 mA cm-2", "study_instance", "demo-b", ev_b),
                node("s-j2", "Concept", "electrochemical oxygen evolution kinetics", "concept", "demo-b", ev_b),
            ]
        }
        cand = suggest_alignments.suggest(p, s)
        self.assertEqual([], cand["candidates"])
        self.assertEqual(1, cand["advisory_count"])
        self.assertEqual(("p-j1", "s-j2"), (cand["advisory_candidates"][0]["primary_node_id"], cand["advisory_candidates"][0]["secondary_node_id"]))

    def test_kg_engine_init_creates_starter_spec_with_paper_and_researcher(self):
        work = self.root / "starter_work"
        out = self.root / "starter_out"
        case_path = self.root / "starter_case.json"
        self.write_json(case_path, {"case_id": "synthetic-demo", "title": "Starter Demo"})
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "kg_engine.py"), "init",
             "--case", str(case_path), "--input", str(self.input_dir), "--work", str(work), "--output", str(out)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(0, proc.returncode, msg=proc.stdout + proc.stderr)
        starter = json.loads((work / "kg-spec.starter.json").read_text(encoding="utf-8"))
        self.assertIn("demo-a", starter["sources"])
        types_a = {n["type"] for n in starter["sources"]["demo-a"]["nodes"]}
        self.assertEqual({"Paper", "Researcher"}, types_a)
        self.assertEqual("authored_by", starter["sources"]["demo-a"]["edges"][0]["p"])

    def test_kg_engine_answer_file_and_cross_source_compare_rescue(self):
        work = self.root / "rescue_work"
        out = self.root / "rescue_out"
        case_path = self.root / "rescue_case.json"
        self.write_json(case_path, {"case_id": "synthetic-demo"})
        subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "kg_engine.py"), "init",
             "--case", str(case_path), "--input", str(self.input_dir), "--work", str(work), "--output", str(out)],
            check=True, capture_output=True, text=True, encoding="utf-8",
        )
        ans_path = work / "answer.md"
        ans_path.write_text("# Detailed Answer\n\nAlpha uses Beta transform (demo-a/a-p1) and classifies spectra (demo-b/b-p1).", encoding="utf-8")
        spec = {
            "case_id": "synthetic-demo",
            "topic": "Compare rescue & answer file",
            "sources": {
                "demo-a": {
                    "nodes": [
                        {"id": "p-alpha", "type": "Method", "name": "Alpha", "scope": "concept", "ev": [{"p": "a-p1", "q": "Alpha is a method for classifying spectra."}]},
                        {"id": "p-beta", "type": "Method", "name": "Beta transform", "scope": "concept", "ev": [{"p": "a-p1", "q": "Alpha uses the Beta transform."}]},
                    ],
                    "edges": [
                        {"id": "p-e1", "s": "p-alpha", "p": "uses", "o": "p-beta", "cond": "Synthetic A", "claim": "author_result", "ev": [{"p": "a-p1", "q": "Alpha uses the Beta transform."}]}
                    ],
                },
                "demo-b": {
                    "nodes": [
                        {"id": "s-alpha", "type": "Method", "name": "Alpha method", "scope": "concept", "aliases": ["Alpha"], "ev": [{"p": "b-p1", "q": "The Alpha method classifies spectra"}]},
                        {"id": "s-sample", "type": "Sample", "name": "Gamma sample", "scope": "study_instance", "ev": [{"p": "b-p2", "q": "The Gamma sample was synthesized only in synthetic paper B."}]},
                    ],
                    "edges": [
                        {"id": "s-e1", "s": "s-alpha", "p": "applied_to", "o": "s-sample", "cond": "Synthetic B", "claim": "author_result", "ev": [{"p": "b-p1", "q": "The Alpha method classifies spectra"}]}
                    ],
                },
            },
            "alignments": [{"primary": "p-alpha", "secondary": "s-alpha", "decision": "merged", "rationale": "Same Alpha method."}],
            "queries": [
                # Deliberately compare a single-source node (p-beta) so rescue must trigger
                {"query_id": "q1", "question": "Compare Beta transform", "type": "compare", "node": "p-beta"},
                {"query_id": "q2", "question": "What does Alpha use?", "type": "relation", "subject": "p-alpha", "predicate": "uses"},
                {"query_id": "q3", "question": "Any contradicts?", "type": "relation", "predicate": "contradicts"},
            ],
        }
        self.write_json(work / "kg-spec.json", spec)
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "kg_engine.py"), "build",
             "--spec", str(work / "kg-spec.json"), "--answer-file", str(ans_path),
             "--case", str(case_path), "--index", str(work / "material-index.json"),
             "--work", str(work), "--output", str(out)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(0, proc.returncode, msg=proc.stdout + proc.stderr)
        rep = json.loads(proc.stdout)
        self.assertTrue(rep["valid"])
        self.assertTrue(rep["auto_added_queries"])
        res_doc = json.loads((out / "result.json").read_text(encoding="utf-8"))
        self.assertIn("Detailed Answer", res_doc["answer"])
        q0_summary = res_doc["queries"][1]["answer_summary"]
        self.assertIn("Beta transform", q0_summary)
        self.assertIn("demo-a/a-p1", q0_summary)

    def test_kg_engine_default_non_blocking_defers_undecided_candidates_cleanly(self):
        work = self.root / "defer_work"
        out = self.root / "defer_out"
        case_path = self.root / "defer_case.json"
        self.write_json(case_path, {"case_id": "synthetic-demo"})
        subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "kg_engine.py"), "init",
             "--case", str(case_path), "--input", str(self.input_dir), "--work", str(work), "--output", str(out)],
            check=True, capture_output=True, text=True, encoding="utf-8",
        )
        spec = {
            "case_id": "synthetic-demo",
            "topic": "Non-blocking candidate deferral",
            "sources": {
                "demo-a": {
                    "nodes": [
                        {"id": "p-alpha", "type": "Method", "name": "Alpha", "scope": "concept", "ev": [{"p": "a-p1", "q": "Alpha is a method for classifying spectra."}]},
                        {"id": "p-beta", "type": "Method", "name": "Beta transform", "scope": "concept", "ev": [{"p": "a-p1", "q": "Alpha uses the Beta transform."}]},
                    ],
                    "edges": [
                        {"id": "p-e1", "s": "p-alpha", "p": "uses", "o": "p-beta", "cond": "Synthetic A", "claim": "author_result", "ev": [{"p": "a-p1", "q": "Alpha uses the Beta transform."}]}
                    ],
                },
                "demo-b": {
                    "nodes": [
                        {"id": "s-alpha", "type": "Method", "name": "Alpha", "scope": "concept", "ev": [{"p": "b-p1", "q": "The Alpha method classifies spectra"}]},
                        {"id": "s-spec", "type": "Task", "name": "spectra", "scope": "concept", "ev": [{"p": "b-p1", "q": "classifies spectra"}]},
                    ],
                    "edges": [
                        {"id": "s-e1", "s": "s-alpha", "p": "applied_to", "o": "s-spec", "cond": "Synthetic B", "claim": "author_result", "ev": [{"p": "b-p1", "q": "The Alpha method classifies spectra"}]}
                    ],
                },
            },
            "alignments": [],
            "queries": [
                {"query_id": "q1", "question": "Uses edge?", "type": "relation", "predicate": "uses"},
                {"query_id": "q2", "question": "Applied edge?", "type": "relation", "predicate": "applied_to"},
                {"query_id": "q3", "question": "Compare Alpha", "type": "compare", "nodes": ["p-alpha", "s-alpha"]},
            ],
        }
        self.write_json(work / "kg-spec.json", spec)
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "kg_engine.py"), "build",
             "--spec", str(work / "kg-spec.json"), "--case", str(case_path), "--index", str(work / "material-index.json"),
             "--work", str(work), "--output", str(out)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(0, proc.returncode, msg=proc.stdout + proc.stderr)
        rep = json.loads(proc.stdout)
        self.assertTrue(rep["valid"])
        self.assertEqual(1, len(rep["deferred_alignment_candidates"]))
        kg = json.loads((out / "knowledge-graph.json").read_text(encoding="utf-8"))
        self.assertTrue(any(a["decision"] == "candidate_unresolved" for a in kg["alignments"]))
        self.assertTrue(any(u["kind"] == "unresolved_identity" for u in kg["uncertainties"]))

    def test_kg_engine_shared_author_merge_and_natural_ontology_aliases(self):
        sub_in = self.root / "alias_in"
        work = self.root / "alias_work"
        out = self.root / "alias_out"
        self.write_json(sub_in / "case.json", {"case_id": "alias-demo"})
        self.write_json(
            sub_in / "corpus-manifest.json",
            {"papers": [{"source_id": "p1", "doi": "10.0000/al1"}, {"source_id": "p2", "doi": "10.0000/al2"}]},
        )
        self.write_json(
            sub_in / "primary-material.json",
            {"source_id": "p1", "doi": "10.0000/al1", "title": "Paper 1", "authors": ["Wei Lin"],
             "paragraphs": [{"paragraph_id": "a1", "section": "Results", "text": "The VisionModel improves F1 on ChestX by 4%."}]},
        )
        self.write_json(
            sub_in / "secondary-material.json",
            {"source_id": "p2", "doi": "10.0000/al2", "title": "Paper 2", "authors": ["Wei Lin"],
             "paragraphs": [{"paragraph_id": "b1", "section": "Results", "text": "VisionModel achieves strong recall while Brown et al. [4] reported 80%."}]},
        )
        subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "kg_engine.py"), "init",
             "--case", str(sub_in / "case.json"), "--input", str(sub_in), "--work", str(work), "--output", str(out)],
            check=True, capture_output=True, text=True, encoding="utf-8",
        )
        starter = json.loads((work / "kg-spec.starter.json").read_text(encoding="utf-8"))
        self.assertEqual("concept", starter["sources"]["p1"]["nodes"][1]["scope"])
        self.assertTrue(any(c["kind"] == "shared_author" for c in starter["_starter_notes"]["pre_detected_cross_paper_candidates"]))
        starter["sources"]["p1"]["nodes"].extend([
            {"id": "m1", "type": "Model", "name": "VisionModel", "scope": "concept", "ev": [{"p": "a1", "q": "The VisionModel improves F1"}]},
            {"id": "c1", "type": "Conclusion", "name": "F1 on ChestX", "scope": "study_instance", "ev": [{"p": "a1", "q": "F1 on ChestX by 4%."}]},
        ])
        starter["sources"]["p1"]["edges"].append(
            {"id": "e1", "s": "m1", "p": "improves", "o": "c1", "cond": "ChestX", "claim": "direct_result", "ev": [{"p": "a1", "q": "The VisionModel improves F1 on ChestX by 4%."}]}
        )
        starter["sources"]["p2"]["nodes"].extend([
            {"id": "m2", "type": "Architecture", "name": "VisionModel", "scope": "concept", "ev": [{"p": "b1", "q": "VisionModel achieves strong recall"}]},
            {"id": "c2", "type": "Outcome", "name": "strong recall", "scope": "study_instance", "ev": [{"p": "b1", "q": "achieves strong recall"}]},
        ])
        starter["sources"]["p2"]["edges"].append(
            {"id": "e2", "s": "m2", "p": "cites", "o": "c2", "cond": "Brown benchmark", "claim": "cited", "ev": [{"p": "b1", "q": "Brown et al. [4] reported 80%."}]}
        )
        starter["alignments"] = [
            {"primary": "p1-auth1", "secondary": "p2-auth1", "decision": "merged", "rationale": "Same researcher Wei Lin."},
            {"primary": "m1", "secondary": "m2", "decision": "merged", "rationale": "Same VisionModel architecture."},
        ]
        starter["queries"] = [
            {"query_id": "q1", "question": "What does VisionModel improve?", "type": "relation", "subject": "VisionModel", "predicate": "increases"},
            {"query_id": "q2", "question": "Compare VisionModel", "type": "compare", "node": "m1"},
            {"query_id": "q3", "question": "Find Wei Lin", "type": "find_entity", "node": "Wei Lin"},
        ]
        self.write_json(work / "kg-spec.json", starter)
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "kg_engine.py"), "build",
             "--spec", str(work / "kg-spec.json"), "--case", str(sub_in / "case.json"), "--index", str(work / "material-index.json"),
             "--work", str(work), "--output", str(out)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(0, proc.returncode, msg=proc.stdout + proc.stderr)
        rep = json.loads(proc.stdout)
        self.assertTrue(rep["valid"])
        kg = json.loads((out / "knowledge-graph.json").read_text(encoding="utf-8"))
        e2 = next(e for e in kg["edges"] if e["edge_id"] == "e2")
        self.assertEqual(("other", "cites", "cited_report", "secondary"), (e2["predicate"], e2["predicate_label"], e2["claim_type"], e2["evidence_strength"]))

    def test_five_tier_quote_grounder_and_numeric_safety(self):
        pf = load_module("prepare_fragment")
        para = "First sentence covers Cu electrode stability. The CO 2 reduction catalyst achieved 240 mV at 10 mA cm −2 under 1 M KOH. Last note gives outlook."
        s1, m1 = pf.snap_quote_in_text("CO2", para)
        self.assertEqual(("CO 2", "snapped_jats_spacing"), (s1, m1))
        s2, m2 = pf.snap_quote_in_text("First sentence covers ... 240 mV at 10 mA cm-2", para)
        self.assertEqual("snapped_ellipsis_anchor", m2)
        self.assertIn(s2, para)
        s3, m3 = pf.snap_quote_in_text("The CO2 catalyst in 1 M KOH reached 240 mV overpotential at 10 mA cm-2", para)
        self.assertEqual("snapped_sentence_anchor", m3)
        self.assertIn("240 mV", s3)
        s_bad, m_bad = pf.snap_quote_in_text("The CO2 catalyst in 1 M KOH reached 999 mV overpotential at 10 mA cm-2", para)
        self.assertIsNone(s_bad)
        self.assertEqual("not_found", m_bad)

    def test_metadata_heavy_output_contract_and_no_manifest_doi_indexing(self):
        case_obj = {
            "case_id": "meta-contract",
            "output_contract": {
                "format": "json",
                "output_file": "/app/output/result.json",
                "notes": "Keep verbatim spans.",
                "required_fields": ["case_id", "status", "answer", "knowledge_graph", "provenance_audit", "artifacts"],
            },
        }
        fields = validate_result.contract_fields(case_obj["output_contract"])
        self.assertNotIn("notes", fields)
        self.assertNotIn("format", fields)
        self.assertEqual({"case_id", "status", "answer", "knowledge_graph", "provenance_audit", "artifacts"}, set(fields.keys()))

        no_man = self.root / "no_man_doi"
        self.write_json(
            no_man / "material.json",
            {
                "documents": [
                    {"doi": "10.1000/nm-1", "title": "Alpha Doc", "authors": ["A. Kim"], "paragraphs": [{"paragraph_id": "d1p1", "text": "NiFe oxide reaches 250 mV."}]},
                    {"doi": "10.1000/nm-2", "title": "Beta Doc", "authors": ["B. Chen"], "paragraphs": [{"paragraph_id": "d2p1", "text": "CoFe oxide reaches 270 mV."}]},
                ]
            },
        )
        idx = material_index.build_index(no_man, None)
        self.assertEqual([], idx["errors"])
        self.assertEqual(2, len(idx["sources"]))
        self.assertEqual({"Alpha Doc", "Beta Doc"}, {s["title"] for s in idx["sources"]})

    def test_v5_html_csv_report_and_audit_scorecard(self):
        audit_mod = load_module("audit_graph")
        out_dir = self.root / "v5_exports"
        merged = merge_graphs.merge_graphs(self.primary, self.secondary, self.decisions)
        audit_doc = audit_mod.audit_graph(merged)
        self.assertIn("quality_metrics", audit_doc)
        self.assertIn("comparison_matrix", audit_doc)
        self.assertGreaterEqual(audit_doc["quality_metrics"]["entity_grounding_rate"], 0.8)
        html_str = export_graph.interactive_html(merged, audit=audit_doc)
        self.assertIn("<!DOCTYPE html>", html_str)
        self.assertIn("Provenance Inspector", html_str)
        csv_paths = export_graph.export_csv_tables(merged, out_dir, "kg")
        self.assertTrue(csv_paths["nodes_csv"].is_file() and csv_paths["edges_csv"].is_file())
        rep_md = export_graph.executive_report_markdown(merged, audit=audit_doc, answer_text="Detailed executive answer.")
        self.assertIn("Cross-Paper Comparison Matrix", rep_md)
        self.assertIn("Provenance Scorecard", rep_md)

    def test_v6_blocks_dsl_computed_strength_causal_guard_and_undetermined_queries(self):
        kg_mod = load_module("kg_engine")
        audit_mod = load_module("audit_graph")
        inp = self.root / "v6_in"
        wrk = self.root / "v6_wk"
        out = self.root / "v6_out"
        self.write_json(
            inp / "case.json",
            {
                "case_id": "V6-BLK-01",
                "title": "Catalyst Benchmark",
                "output_contract": {
                    "required_fields": ["case_id", "status", "answer", "custom_note"],
                    "properties": {
                        "case_id": {"type": "string"},
                        "status": {"type": "string"},
                        "answer": {"type": "string"},
                        "custom_note": {"type": "string"},
                    },
                },
            },
        )
        self.write_json(
            inp / "material.json",
            {
                "documents": [
                    {
                        "source_id": "S1",
                        "doi": "10.1000/v6-1",
                        "title": "Study One",
                        "authors": ["A. Lin"],
                        "paragraphs": [
                            {"paragraph_id": "P1", "text": "Catalyst A outperforms Catalyst B on OER with 240 mV overpotential."},
                            {"paragraph_id": "P2", "text": "Surface roughness is associated with higher activity in Catalyst A."},
                            {"paragraph_id": "P3", "text": "Prior work (Smith et al., 2021) previously reported Catalyst B stability."},
                        ],
                    },
                    {
                        "source_id": "S2",
                        "doi": "10.1000/v6-2",
                        "title": "Study Two",
                        "authors": ["A. Lin"],
                        "paragraphs": [
                            {"paragraph_id": "P1", "text": "Catalyst A may improve durability under acidic electrolyte."},
                        ],
                    },
                ]
            },
        )
        rc_i = kg_mod.main(["init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out)])
        self.assertEqual(0, rc_i)
        self.assertTrue((wrk / "kg-blocks.starter.txt").is_file())

        (wrk / "p1.txt").write_text(
            "=== entity s1-catA\nsource: S1\nname: Catalyst A\ntype: Material\nscope: concept\nev: P1\nquote: Catalyst A outperforms Catalyst B on OER with 240 mV overpotential.\n\n"
            "=== entity s1-catB\nsource: S1\nname: Catalyst B\ntype: Material\nscope: concept\nev: P1\nquote: Catalyst A outperforms Catalyst B on OER with 240 mV overpotential.\n\n"
            "=== entity s1-rough\nsource: S1\nname: Surface roughness\ntype: Concept\nscope: concept\nev: P2\nquote: Surface roughness is associated with higher activity in Catalyst A.\n\n"
            "=== entity s1-stab\nsource: S1\nname: Catalyst B stability\ntype: Metric\nscope: concept\nev: P3\nquote: Prior work (Smith et al., 2021) previously reported Catalyst B stability.\n\n"
            "=== edge s1-e1\nsource: S1\ns: s1-catA\np: outperforms\no: s1-catB\ncond: OER, 240 mV\nclaim: author_result\nev: P1\nquote: Catalyst A outperforms Catalyst B on OER with 240 mV overpotential.\n\n"
            "=== edge s1-e2\nsource: S1\ns: s1-rough\np: increases\no: s1-catA\ncond: OER\nclaim: author_result\nev: P2\nquote: Surface roughness is associated with higher activity in Catalyst A.\n\n"
            "=== edge s1-e3\nsource: S1\ns: s1-catB\np: has_metric\no: s1-stab\ncond: reported\nclaim: author_result\nev: P3\nquote: Prior work (Smith et al., 2021) previously reported Catalyst B stability.\n",
            encoding="utf-8",
        )
        (wrk / "p2.txt").write_text(
            "=== entity s2-catA\nsource: S2\nname: Catalyst A\ntype: Material\nscope: concept\nev: P1\nquote: Catalyst A may improve durability under acidic electrolyte.\n\n"
            "=== entity s2-dur\nsource: S2\nname: durability\ntype: Metric\nscope: concept\nev: P1\nquote: Catalyst A may improve durability under acidic electrolyte.\n\n"
            "=== edge s2-e1\nsource: S2\ns: s2-catA\np: improves\no: s2-dur\ncond: acidic electrolyte\nclaim: author_result\nmodality: hedged\nev: P1\nquote: Catalyst A may improve durability under acidic electrolyte.\n\n"
            "=== align a-catA\nprimary: s1-catA\nsecondary: s2-catA\ndecision: merged\nrationale: Identical catalyst concept across both papers.\n\n"
            "=== query q-cmp\ntype: compare\nquestion: Compare Catalyst A across S1 and S2.\nnode: s1-catA\n\n"
            "=== query q-unsup\ntype: unsupported\nquestion: Does Catalyst B improve durability?\nsubject: s1-catB\npredicate: improves\nobject: s2-dur\n\n"
            "=== query q-strict\ntype: relation\nquestion: Direct-only edges?\nmin_strength: direct\n",
            encoding="utf-8",
        )
        (wrk / "answers.txt").write_text("custom_note: Verified via --answers.\n", encoding="utf-8")
        (wrk / "ans.md").write_text("Catalyst A outperforms Catalyst B (S1/P1) and may improve durability (S2/P1).", encoding="utf-8")

        rc_b = kg_mod.main([
            "build",
            "--blocks", str(wrk / "kg-blocks.starter.txt"), str(wrk / "p1.txt"), str(wrk / "p2.txt"),
            "--answers", str(wrk / "answers.txt"),
            "--answer-file", str(wrk / "ans.md"),
            "--case", str(inp / "case.json"),
            "--index", str(wrk / "material-index.json"),
            "--work", str(wrk),
            "--output", str(out),
        ])
        self.assertEqual(0, rc_b)
        graph = json.loads((out / "knowledge-graph.json").read_text(encoding="utf-8"))
        edges_by_id = {e["edge_id"]: e for e in graph["edges"]}
        # Computed-never-declared strength checks:
        self.assertEqual("direct", edges_by_id["s1-e1"]["evidence_strength"])
        self.assertEqual("tentative", edges_by_id["s1-e2"]["evidence_strength"])  # causal from association downgraded!
        self.assertEqual("cited_report", edges_by_id["s1-e3"]["claim_type"])     # citation auto-downgraded!
        self.assertEqual("secondary", edges_by_id["s1-e3"]["evidence_strength"])
        self.assertEqual("tentative", edges_by_id["s2-e1"]["evidence_strength"]) # modality hedged!
        # Audit detects causal-from-association alert:
        aud = audit_mod.audit_graph(graph)
        self.assertEqual(1, aud["summary"]["causal_overclaim_alerts"])
        # Query undetermined & unsupported & min_strength:
        qres = json.loads((out / "query-results.json").read_text(encoding="utf-8"))
        q_by_id = {q["query_id"]: q for q in qres["queries"]}
        self.assertEqual("not_reported_in_supplied_corpus", q_by_id["q-unsup"]["status"])
        self.assertIn("not in this graph", q_by_id["q-unsup"]["answer_summary"].lower())
        self.assertTrue(any(u["kind"] == "non_direct_edge:tentative" for u in q_by_id["q-cmp"]["undetermined"]))
        for m in q_by_id["q-strict"]["matches"]:
            for e in m.get("edges", []):
                self.assertEqual("direct", e["evidence_strength"])
        res = json.loads((out / "result.json").read_text(encoding="utf-8"))
        self.assertEqual("Verified via --answers.", res["custom_note"])


if __name__ == "__main__":
    unittest.main()
