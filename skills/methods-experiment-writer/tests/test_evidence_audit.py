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
                '--input-root', str(self.source), '--output-dir', str(self.out)]
        if command == 'audit':
            args += ['--chapter', str(self.out / 'chapter.md'), '--report', str(self.out / 'audit.json')]
        else:
            args += ['--work-dir', str(self.base / 'work')]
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


if __name__ == '__main__':
    unittest.main(verbosity=2)
