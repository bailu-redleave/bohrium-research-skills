#!/usr/bin/env python3
"""Offline synthetic CLI regressions. Python 3.8+ standard library only."""
import ast
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'evidence_audit.py'


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


class AuditTests(unittest.TestCase):
    def test_number_with_wrong_unit_is_reported_at_the_linked_line(self):
        self.entry.update(unit="ms", draft_locator="line 1")
        self.row.update(unit="ms", draft_locator="line 1")
        (self.out / "chapter.md").write_text("The configured delay was 16 h.\n", encoding="utf-8")
        report = self.audit()
        row = next(w for w in report["warnings"] if w["code"] == "quantity_unit_mismatch")
        detail, = json.loads(row["message"])
        self.assertEqual((detail["line"], detail["value"], detail["unit"], detail["recorded_units"]),
                         (1, "16", "h", ["ms"]))

    def test_equivalent_micro_unit_spellings_pass(self):
        self.entry.update(unit="μs", draft_locator="line 1")
        self.row.update(unit="μs", draft_locator="line 1")
        (self.out / "chapter.md").write_text("The configured delay was 16 µs.\n", encoding="utf-8")
        self.assertNotIn("quantity_unit_mismatch", {w["code"] for w in self.audit()["warnings"]})

    def test_compact_units_and_unicode_minus_are_audited_in_chapter(self):
        (self.out / "chapter.md").write_text(
            "At −16 °C, latency was 8ms for model16 and trial08.\n", encoding="utf-8")
        report = self.audit()
        warning = next(item for item in report["warnings"] if item["code"] == "unmatched_numbers")
        self.assertEqual([row["value"] for row in json.loads(warning["message"])], ["−16", "8"])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = self.base / 'input'
        self.out = self.base / 'output'
        self.source.mkdir()
        self.out.mkdir()
        self.case = {'case_id': 'synthetic-regression', 'output_contract': {'type': 'object',
            'required': ['manuscript'], 'properties': {'manuscript': {'type': 'string'},
            'optional_note': {'type': ['string', 'null']}}}}
        self.result = {'case_id': self.case['case_id'], 'manuscript': 'chapter.md',
            'status': 'complete', 'sources': ['evidence_ledger.json'],
            'uncertainty': [], 'change_records': [{'type': 'generated'}]}
        self.entry = {'id': 'E001', 'kind': 'parameter', 'claim': 'Configured training batch size',
            'name': 'batch_size', 'value': 16, 'unit': 'samples',
            'scope': {'object': 'model', 'stage': 'configuration', 'context': 'run-A'},
            'status': 'supported', 'sources': [{'path': 'config.txt', 'locator': 'line 2',
            'quote': 'batch_size=16'}], 'draft_locator': 'Settings paragraph'}
        self.ledger = {'schema_version': '1.0', 'case_id': self.case['case_id'], 'entries': [self.entry]}
        self.row = {'name': 'batch_size', 'value': '16', 'unit': 'samples', 'object': 'model',
            'stage': 'configuration', 'scope': 'run-A', 'evidence_id': 'E001',
            'status': 'supported', 'draft_locator': 'Settings paragraph',
            'source_path': 'config.txt', 'source_locator': 'line 2', 'notes': ''}
        (self.source / 'config.txt').write_text('run=A\nbatch_size=16\n', encoding='utf-8')
        (self.out / 'chapter.md').write_text('The configuration specifies a batch size of 16 samples.\n', encoding='utf-8')
        elements = ['Method steps', 'Experimental settings', 'Parameters', 'Data and splits',
                    'Controls and comparisons', 'Reproducibility and limitations']
        lines = ['| Element | Status | Evidence IDs | Draft locator | Rationale or author query |',
                 '|---|---|---|---|---|']
        for element in elements:
            if element == 'Parameters':
                lines.append('| Parameters | covered | E001 | Settings paragraph | |')
            else:
                lines.append('| %s | not_applicable | | | Outside the requested configuration sentence. |' % element)
        (self.out / 'coverage_matrix.md').write_text('\n'.join(lines), encoding='utf-8')
        (self.out / 'evidence_map.md').write_text('| Settings paragraph | E001 |\n', encoding='utf-8')
        (self.out / 'author_queries.md').write_text('No unresolved queries for this configuration-only task.\n', encoding='utf-8')

    def run_cli(self, command, *extra):
        args = [sys.executable, str(SCRIPT), command, '--case', str(self.source / 'case.json'),
                '--input-root', str(self.source)]
        if command == 'audit':
            args += ['--output-dir', str(self.out), '--chapter', str(self.out / 'chapter.md'), '--report', str(self.out / 'audit.json')]
        elif command == 'extract':
            args += ['--work-dir', str(self.base / 'work')]
        else:
            args += ['--output-dir', str(self.out), '--work-dir', str(self.base / 'work')]
        return subprocess.run(args + list(extra), capture_output=True, text=True)

    def audit(self, expected=None, extra=()):
        save(self.source / 'case.json', self.case)
        save(self.out / 'result.json', self.result)
        save(self.out / 'evidence_ledger.json', self.ledger)
        with (self.out / 'parameter_table.csv').open('w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=list(self.row))
            writer.writeheader()
            writer.writerow(self.row)
        proc = self.run_cli('audit', *extra)
        self.assertIn(proc.returncode, (0, 1), proc.stderr)
        report = json.loads((self.out / 'audit.json').read_text(encoding='utf-8'))
        if expected:
            self.assertIn(expected, [v['code'] for v in report['errors']], report)
            self.assertEqual(proc.returncode, 1)
        else:
            self.assertEqual(report['errors'], [], report)
            self.assertEqual(proc.returncode, 0)
        return report

    def test_positive_optional_absent(self):
        self.assertEqual(self.audit()['status'], 'passed')

    def test_nullable(self):
        self.result['optional_note'] = None
        self.audit()

    def test_values_linked_to_different_lines_are_flagged(self):
        self.entry.update(value=16, draft_locator='line 1')
        self.ledger['entries'].append(dict(self.entry, id='E002', value=64, draft_locator='line 2', kind='setting'))
        (self.out / 'evidence_map.md').write_text('line 1: E001\nline 2: E002\n', encoding='utf-8')
        (self.out / 'chapter.md').write_text('The first count was 64.\nThe second count was 16.', encoding='utf-8')
        report = self.audit()
        self.assertEqual(report['checks']['numbers_found_only_outside_linked_lines'], 2)
        self.assertIn('number_scope_mismatch', [warning['code'] for warning in report['warnings']])

    def test_docx_table_and_runs_participate_in_numeric_audit(self):
        draft = self.out / 'chapter.docx'
        with zipfile.ZipFile(draft, 'w') as archive:
            archive.writestr('word/document.xml', """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:body><w:p><w:r><w:t>Configured batch size is </w:t></w:r><w:r><w:t>1</w:t></w:r><w:r><w:t>6.</w:t></w:r></w:p>
<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Unexpected quantity 99.</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
</w:body></w:document>""")
        self.result['manuscript'] = draft.name
        self.entry['draft_locator'] = 'paragraph 1'
        report = self.audit(extra=('--chapter', str(draft)))
        self.assertTrue(report['checks']['chapter_text_checked'])
        self.assertEqual(report['checks']['chapter_locator_unit'], 'paragraph')
        self.assertEqual(report['checks']['unmatched_numbers'], 1)
        self.assertIn('99', json.dumps(report['warnings']))

    def test_harness_retains_all_declared_fields(self):
        self.audit('contract_field_missing', extra=['--harness-contract'])
        self.result['optional_note'] = None
        self.audit(extra=['--harness-contract'])

    def test_wrong_contract_type(self):
        self.result['manuscript'] = 42
        self.audit('schema_type_mismatch')

    def test_missing_required(self):
        del self.result['manuscript']
        self.audit('schema_required_missing')

    def test_wrapped_contract(self):
        self.case['output_contract'] = {'schema': self.case['output_contract']}
        self.audit()

    def test_closed_contract(self):
        self.case['output_contract']['additionalProperties'] = False
        save(self.out / 'run_metadata.json', self.result)
        self.result = {'manuscript': 'chapter.md'}
        self.audit()

    def test_closed_forbidden_extra(self):
        self.case['output_contract']['additionalProperties'] = False
        self.audit('schema_forbidden')

    def test_bad_quote(self):
        self.entry['sources'][0]['quote'] = 'batch_size=32'
        self.audit('quote_not_found')

    def test_wrong_line(self):
        self.entry['sources'][0]['locator'] = 'line 1'
        self.audit('quote_locator_mismatch')

    def test_out_of_range(self):
        self.entry['sources'][0]['locator'] = 'line 99'
        self.audit('source_line_range_invalid')

    def test_value(self):
        self.row['value'] = '32'
        self.audit('parameter_value_mismatch')

    def test_unit(self):
        self.row['unit'] = 'batches'
        self.audit('parameter_unit_mismatch')

    def test_stage(self):
        self.row['stage'] = 'test'
        self.audit('parameter_stage_mismatch')

    def test_arm(self):
        self.row['scope'] = 'baseline'
        self.audit('parameter_scope_mismatch')

    def test_source_mismatch(self):
        self.row['source_locator'] = 'line 1'
        self.audit('parameter_source_mismatch')

    def test_invalid_kind(self):
        self.entry['kind'] = 'imagined'
        self.audit('schema_enum_mismatch')

    def test_empty_inference_rationale(self):
        self.entry.update(status='inferred', rationale='')
        self.row['status'] = 'inferred'
        self.audit('rationale_missing')

    def test_malformed_entry(self):
        self.entry['status'] = {}
        self.audit('invalid_status')

    def test_ledger_case(self):
        self.ledger['case_id'] = 'other'
        self.audit('ledger_case_id_mismatch')

    def test_traceability(self):
        (self.out / 'evidence_map.md').write_text('No mappings.', encoding='utf-8')
        self.audit('map_evidence_missing')

    def test_missing_artifact(self):
        self.result['manuscript'] = 'absent.md'
        self.audit('artifact_not_found')

    def test_number_not_in_values(self):
        self.entry['claim'] += ' includes 99'
        (self.out / 'chapter.md').write_text('The configured value is 99.', encoding='utf-8')
        report = self.audit()
        self.assertIn('unmatched_numbers', [v['code'] for v in report['warnings']])

    def test_unknown_schema_constraint(self):
        self.case['output_contract']['properties']['manuscript']['maxLength'] = 100
        report = self.audit()
        self.assertIn('schema_constraint_not_checked', [v['code'] for v in report['warnings']])

    def test_chinese_adjacent_number(self):
        (self.out / 'chapter.md').write_text('\u8bad\u7ec332\u8f6e\u3002', encoding='utf-8')
        report = self.audit()
        self.assertIn('unmatched_numbers', [v['code'] for v in report['warnings']])

    def test_init_preserves_files(self):
        self.audit()
        names = ['result.json', 'evidence_ledger.json', 'author_queries.md', 'coverage_matrix.md', 'parameter_table.csv']
        before = {n: (self.out / n).read_bytes() for n in names}
        proc = self.run_cli('init')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(before, {n: (self.out / n).read_bytes() for n in names})

    def test_parameter_scope_required(self):
        del self.entry['scope']['stage']
        self.audit('schema_required_missing')

    def test_status_not_placeholder(self):
        self.result['status'] = None
        self.audit('status_empty')

    def test_unresolved_requires_disclosure(self):
        self.entry.update(status='missing', author_query='What batch size was configured?', value=None)
        self.row.update(status='missing', value='', notes='What batch size was configured?')
        self.audit('uncertainty_empty')

    def test_nullable_required_is_allowed(self):
        self.case['output_contract']['required'].append('optional_note')
        self.result['optional_note'] = None
        self.audit()

    def test_init_closed_contract_metadata(self):
        self.case['output_contract']['additionalProperties'] = False
        save(self.source / 'case.json', self.case)
        proc = self.run_cli('init')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads((self.out / 'result.json').read_text(encoding='utf-8'))
        metadata = json.loads((self.out / 'run_metadata.json').read_text(encoding='utf-8'))
        self.assertEqual(set(result), {'manuscript', 'optional_note'})
        self.assertEqual(metadata['case_id'], self.case['case_id'])

    def test_init_generates_source_digest_with_parameters(self):
        (self.source / 'config.yaml').write_text('learning_rate: 3e-4\nbatch_size: 64\nseed: 42\n', encoding='utf-8')
        save(self.source / 'case.json', self.case)
        proc = self.run_cli('init')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        digest = json.loads((self.base / 'work' / 'source_digest.json').read_text(encoding='utf-8'))
        self.assertGreaterEqual(len(digest['text_parameter_candidates']), 1)
        cfg = [c for c in digest['text_parameter_candidates'] if c['relative_path'].endswith('config.yaml')]
        self.assertTrue(cfg)
        self.assertEqual(cfg[0]['candidate_lines'][0]['line'], 1)
        self.assertIn('learning_rate', cfg[0]['candidate_lines'][0]['text'])

    def test_python38_syntax(self):
        ast.parse(SCRIPT.read_text(encoding='utf-8'), feature_version=(3, 8))
        ast.parse(Path(__file__).read_text(encoding='utf-8'), feature_version=(3, 8))

    def test_json_pointer_verification_and_extraction(self):
        cfg = self.source / 'model_cfg.json'
        cfg.write_text(json.dumps({'optimizer': {'learning_rate': 0.0003}, 'epochs': 10}, indent=2), encoding='utf-8')
        save(self.source / 'case.json', self.case)
        proc = self.run_cli('extract')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        digest = json.loads((self.base / 'work' / 'source_digest.json').read_text(encoding='utf-8'))
        names = {p['name']: p for p in digest['structured_parameters']}
        self.assertIn('optimizer.learning_rate', names)
        self.assertIn('#/optimizer/learning_rate', names['optimizer.learning_rate']['locator'])
        self.assertTrue((self.base / 'work' / 'extraction_brief.md').is_file())

        self.entry['sources'][0] = {
            'path': 'model_cfg.json',
            'locator': '#/optimizer/learning_rate',
            'quote': '"learning_rate": 0.0003',
        }
        self.entry['value'] = 0.0003
        self.row.update(value='0.0003', source_path='model_cfg.json', source_locator='#/optimizer/learning_rate')
        (self.out / 'chapter.md').write_text('The learning rate was 0.0003 samples.\n', encoding='utf-8')
        self.audit()

        self.entry['sources'][0]['locator'] = '#/optimizer/nonexistent_key'
        self.audit('source_pointer_not_found')

    def test_multi_source_override_chain_yaml_python_shell(self):
        (self.source / 'train.yaml').write_text('optimizer:\n  learning_rate: 0.001\ntraining:\n  epochs: 20\n', encoding='utf-8')
        (self.source / 'train.py').write_text(
            'import argparse\n'
            'def main():\n'
            '    p = argparse.ArgumentParser()\n'
            '    p.add_argument("--learning_rate", type=float, default=1e-4)\n'
            '    return p.parse_args()\n',
            encoding='utf-8',
        )
        (self.source / 'run.sh').write_text('python3 train.py --learning_rate 3e-4\n', encoding='utf-8')
        save(self.source / 'case.json', self.case)
        proc = self.run_cli('init')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        digest = json.loads((self.base / 'work' / 'source_digest.json').read_text(encoding='utf-8'))
        conflicts = {c['canonical_key']: c for c in digest['conflict_candidates']}
        self.assertIn('learning_rate', conflicts)
        self.assertEqual(conflicts['learning_rate']['kind'], 'override_chain')
        self.assertEqual(conflicts['learning_rate']['highest_precedence_candidate']['source_role'], 'cli_override')
        self.assertAlmostEqual(float(conflicts['learning_rate']['highest_precedence_candidate']['value']), 0.0003)

    def test_dataset_split_counts_and_arithmetic_check(self):
        ds_dir = self.source / 'data'
        ds_dir.mkdir()
        (ds_dir / 'train.csv').write_text('id,label\n1,a\n2,b\n3,a\n', encoding='utf-8')
        (ds_dir / 'val.csv').write_text('id,label\n4,b\n', encoding='utf-8')
        (ds_dir / 'test.csv').write_text('id,label\n5,a\n', encoding='utf-8')
        (ds_dir / 'all.jsonl').write_text('{"id":1}\n{"id":2}\n{"id":3}\n{"id":4}\n{"id":5}\n', encoding='utf-8')
        save(self.source / 'case.json', self.case)
        proc = self.run_cli('extract')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        digest = json.loads((self.base / 'work' / 'source_digest.json').read_text(encoding='utf-8'))
        self.assertEqual(len(digest['dataset_checks']), 1)
        chk = digest['dataset_checks'][0]
        self.assertEqual(chk['split_sum'], 5)
        self.assertEqual(chk['declared_total'], 5)
        self.assertTrue(chk['arithmetic_consistent'])

    def test_docx_input_prescan_in_source_digest(self):
        doc_in = self.source / 'draft.docx'
        with zipfile.ZipFile(doc_in, 'w') as archive:
            archive.writestr('word/document.xml', """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:body><w:p><w:r><w:t>The learning rate was 0.0003.</w:t></w:r></w:p></w:body></w:document>""")
        save(self.source / 'case.json', self.case)
        proc = self.run_cli('extract')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        digest = json.loads((self.base / 'work' / 'source_digest.json').read_text(encoding='utf-8'))
        self.assertEqual(len(digest['docx_summaries']), 1)
        self.assertEqual(digest['docx_summaries'][0]['non_empty_paragraphs'], 1)
        self.assertIn('0.0003', digest['docx_summaries'][0]['candidate_paragraphs'][0]['text'])

    def test_smart_encoding_utf16_and_gb18030(self):
        (self.source / 'win_run.log').write_bytes('batch_size=32\nval_acc=0.91\n'.encode('utf-16-le'))
        (self.source / 'notes_zh.txt').write_bytes('实验说明：learning_rate=0.001，共训练20轮。\n'.encode('gb18030'))
        save(self.source / 'case.json', self.case)
        proc = self.run_cli('extract')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        digest = json.loads((self.base / 'work' / 'source_digest.json').read_text(encoding='utf-8'))
        by_path = {c['relative_path']: c for c in digest['text_parameter_candidates']}
        self.assertIn('win_run.log', by_path)
        self.assertIn('notes_zh.txt', by_path)
        self.assertIn('实验说明', by_path['notes_zh.txt']['candidate_lines'][0]['text'])

    def test_oversized_log_head_and_tail_extraction(self):
        big_log = self.source / 'huge_train.log'
        filler = ('info: heartbeat ok\n' * 120000)
        big_log.write_text('cmd: python3 train.py --lr 0.0005\n' + filler + 'final_test_acc=0.945\n', encoding='utf-8')
        save(self.source / 'case.json', self.case)
        proc = self.run_cli('extract')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        digest = json.loads((self.base / 'work' / 'source_digest.json').read_text(encoding='utf-8'))
        log_cand = next(c for c in digest['text_parameter_candidates'] if c['relative_path'] == 'huge_train.log')
        texts = [item['text'] for item in log_cand['candidate_lines']]
        self.assertTrue(any('0.0005' in t for t in texts))
        self.assertTrue(any('0.945' in t for t in texts))
        self.assertTrue(any(exc['issue'] == 'truncated_head_tail_scan' for exc in digest['file_exceptions']))

    def test_init_without_case_file_falls_back_gracefully(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), 'init', '--input-root', str(self.source),
             '--work-dir', str(self.base / 'work'), '--output-dir', str(self.out)],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads((self.out / 'result.json').read_text(encoding='utf-8'))
        self.assertEqual(res['case_id'], 'local-case')
        self.assertTrue((self.base / 'work' / 'extraction_brief.md').is_file())

    def test_sync_and_audit_sync_closed_contract(self):
        self.case['output_contract']['additionalProperties'] = False
        save(self.source / 'case.json', self.case)
        save(self.out / 'result.json', {'manuscript': 'chapter.md', 'optional_note': None})
        save(self.out / 'run_metadata.json', {
            'case_id': self.case['case_id'],
            'status': 'partial',
            'sources': [],
            'uncertainty': [],
            'change_records': [{'type': 'generated'}],
        })
        self.ledger['entries'].append({
            'id': 'E002', 'kind': 'parameter', 'claim': 'Random seed',
            'name': 'seed', 'value': None, 'unit': '',
            'scope': {'object': 'training', 'stage': 'configuration', 'context': 'run-A'},
            'status': 'missing', 'sources': [], 'draft_locator': None,
            'author_query': 'Please confirm the random seed.',
        })
        save(self.out / 'evidence_ledger.json', self.ledger)
        (self.out / 'parameter_table.csv').unlink(missing_ok=True)
        (self.out / 'evidence_map.md').unlink(missing_ok=True)

        sync_proc = subprocess.run(
            [sys.executable, str(SCRIPT), 'sync', '--output-dir', str(self.out),
             '--case', str(self.source / 'case.json'), '--sync-result-provenance'],
            capture_output=True, text=True,
        )
        self.assertEqual(sync_proc.returncode, 0, sync_proc.stderr)
        meta = json.loads((self.out / 'run_metadata.json').read_text(encoding='utf-8'))
        self.assertEqual(meta['sources'], ['evidence_ledger.json'])
        self.assertTrue(meta['uncertainty'])
        res_disk = json.loads((self.out / 'result.json').read_text(encoding='utf-8'))
        self.assertEqual(set(res_disk), {'manuscript', 'optional_note'})

        proc = self.run_cli('audit', '--sync', '--harness-contract')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads((self.out / 'audit.json').read_text(encoding='utf-8'))
        self.assertEqual(report['errors'], [], report)

    def test_thousand_separators_and_scientific_notation_matching(self):
        self.ledger['entries'] = [
            dict(self.entry, id='E001', name='samples', value=10000, unit='samples', draft_locator='line 1'),
            dict(self.entry, id='E002', name='score', value=1200.75, unit='', draft_locator='line 1'),
            dict(self.entry, id='E003', name='lr', value=0.0003, unit='', draft_locator='line 2'),
            dict(self.entry, id='E004', name='eps', value=1e-5, unit='', draft_locator='line 2'),
        ]
        (self.out / 'evidence_map.md').write_text('E001 E002 E003 E004\n', encoding='utf-8')
        (self.out / 'parameter_table.csv').write_text('name,value,unit,object,stage,scope,evidence_id,status,draft_locator,source_path,source_locator,notes\n', encoding='utf-8')
        (self.out / 'chapter.md').write_text(
            'We evaluated 10,000 samples achieving 1,200.75.\n'
            'The learning rate was $3 \\times 10^{-4}$ with epsilon 10⁻⁵.\n',
            encoding='utf-8',
        )
        report = self.audit(extra=['--sync'])
        codes = {w['code'] for w in report['warnings']}
        self.assertNotIn('unmatched_numbers', codes, report['warnings'])
        self.assertNotIn('number_scope_mismatch', codes, report['warnings'])

        (self.out / 'chapter.md').write_text(
            'We evaluated 10,500 samples achieving 1,200.75.\n'
            'The learning rate was $5 \\times 10^{-4}$ with epsilon 10⁻⁵.\n',
            encoding='utf-8',
        )
        report2 = self.audit(extra=['--sync'])
        warn = next(w for w in report2['warnings'] if w['code'] == 'unmatched_numbers')
        vals = [d['value'] for d in json.loads(warn['message'])]
        self.assertIn('10,500', vals)
        self.assertIn('5 \\times 10^{-4}', vals)

    def test_compound_and_computing_units_checking(self):
        self.entry.update(value=5, unit='μg/mL', draft_locator='line 1')
        self.ledger['entries'].append(dict(self.entry, id='E002', name='vram', value=24, unit='GB', draft_locator='line 2'))
        (self.out / 'chapter.md').write_text(
            'Reagent concentration was 5 mg/mL.\n'
            'GPU memory was 24 MB.\n',
            encoding='utf-8',
        )
        report = self.audit(extra=['--sync'])
        warn = next(w for w in report['warnings'] if w['code'] == 'quantity_unit_mismatch')
        items = json.loads(warn['message'])
        self.assertEqual(len(items), 2)
        self.assertEqual((items[0]['unit'], items[0]['recorded_units']), ('mg/mL', ['μg/mL']))
        self.assertEqual((items[1]['unit'], items[1]['recorded_units']), ('MB', ['GB']))

        (self.out / 'chapter.md').write_text(
            'Reagent concentration was 5 µg/mL.\n'
            'GPU memory was 24GB.\n',
            encoding='utf-8',
        )
        report2 = self.audit(extra=['--sync'])
        self.assertNotIn('quantity_unit_mismatch', {w['code'] for w in report2['warnings']})

    def test_structural_references_do_not_trigger_unmatched_numbers(self):
        self.entry.update(value=16, unit='samples', draft_locator='line 3')
        (self.out / 'chapter.md').write_text(
            '## 3.1 Experimental Setup\n'
            '1. Follow Table 1, Figure 2, Eq. (3), 表 4, and §2.1 as cited in [1, 3–5].\n'
            'Batch size was 16 samples.\n',
            encoding='utf-8',
        )
        report = self.audit(extra=['--sync'])
        self.assertNotIn('unmatched_numbers', {w['code'] for w in report['warnings']}, report['warnings'])

    def test_comparator_bound_flip_and_undisclosed_conflict(self):
        self.entry.update(value='<= 8', unit='ms', draft_locator='line 1')
        (self.out / 'chapter.md').write_text('Accept when latency > 8 ms.\n', encoding='utf-8')
        report = self.audit(extra=['--sync'])
        warn = next(w for w in report['warnings'] if w['code'] == 'quantity_bound_mismatch')
        detail, = json.loads(warn['message'])
        self.assertEqual((detail['bound'], detail['recorded_bounds']), ('>', ['<=']))

        (self.source / 'cfg2.txt').write_text('batch_size=32\n', encoding='utf-8')
        self.ledger['entries'] = [{
            'id': 'E001', 'kind': 'parameter', 'claim': 'Conflicting batch size',
            'name': 'batch_size', 'value': '16 vs 32', 'unit': 'samples',
            'scope': {'object': 'model', 'stage': 'configuration', 'context': 'run-A'},
            'status': 'conflict',
            'sources': [
                {'path': 'config.txt', 'locator': 'line 2', 'quote': 'batch_size=16'},
                {'path': 'cfg2.txt', 'locator': 'line 1', 'quote': 'batch_size=32'},
            ],
            'author_query': 'Confirm whether 16 or 32 was used.',
            'draft_locator': 'line 1',
        }]
        self.result['uncertainty'] = ['batch_size conflict']
        (self.out / 'chapter.md').write_text('The batch size was fixed.\n', encoding='utf-8')
        report2 = self.audit(extra=['--sync'])
        self.assertIn('conflict_undisclosed_in_prose', {w['code'] for w in report2['warnings']})

        (self.out / 'chapter.md').write_text('Batch size values conflict across configs [Author confirmation: confirm 16 vs 32].\n', encoding='utf-8')
        report3 = self.audit(extra=['--sync'])
        self.assertNotIn('conflict_undisclosed_in_prose', {w['code'] for w in report3['warnings']})


if __name__ == '__main__':
    unittest.main(verbosity=2)
