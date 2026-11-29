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
merge_graphs = load_module("merge_graphs")
query_graph = load_module("query_graph")
suggest_alignments = load_module("suggest_alignments")
validate_graph = load_module("validate_graph")
validate_result = load_module("validate_result")
export_graph = load_module("export_graph")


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
    def test_path_predicate_filters_before_selecting_shortest_evidence(self):
        graph = self.merged()
        record = graph["edges"][0]
        same = self.run_graph_query(graph, type="path", **{"from": record["subject"], "to": record["object"]},
                                    predicate=record["predicate"], directed=True)
        self.assertEqual(same["status"], "answered")
        other = self.run_graph_query(graph, type="path", **{"from": record["subject"], "to": record["object"]},
                                     predicate="absent_relation", directed=True)
        self.assertEqual(other["status"], "not_reported_in_supplied_corpus")
        self.assertEqual(other["evidence"], [])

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
        self.assertTrue((out_dir / "result.json").is_file())


if __name__ == "__main__":
    unittest.main()
