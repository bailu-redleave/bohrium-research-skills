#!/usr/bin/env python3
"""Offline synthetic regression tests; optional real Poppler end-to-end checks."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/check_result.py'
INDEXER = ROOT / 'scripts/pdf_index.py'
TEXT = 'Under condition C, A increased X by 20 percent.'


def make_pdf(path):
    # Minimal real PDF fixture with one Helvetica text page, no dependencies.
    stream = ('BT /F1 12 Tf 50 700 Td (' + TEXT + ') Tj ET').encode('ascii')
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
               b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream']
    data = b'%PDF-1.4\n'; offsets = [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(data)); data += str(number).encode() + b' 0 obj\n' + obj + b'\nendobj\n'
    xref = len(data)
    data += b'xref\n0 6\n0000000000 65535 f \n'
    data += b''.join(('%010d 00000 n \n' % offset).encode() for offset in offsets[1:])
    data += b'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n' + str(xref).encode() + b'\n%%EOF\n'
    path.write_bytes(data)


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


class ValidatorTests(unittest.TestCase):
    def test_quoted_quantity_must_start_and_end_at_numeric_boundaries(self):
        path = self.base / "notes.txt"
        path.write_text("The retained mass was 15.5 mg.", encoding="utf-8")
        del self.evidence["pdf_page"]
        self.evidence.update(line_start=1, extraction="utf8-text", quote="5.5 mg")
        self.result["sources"][0].update(file_name=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        self.cli(4, "not found", extra=["--text", str(path)])
        self.evidence["quote"] = "The retained mass was 15"
        self.cli(4, "not found", extra=["--text", str(path)])
        self.evidence["quote"] = "15.5 mg"
        self.assertEqual(self.cli(extra=["--text", str(path)])["quote_matches"][0]["selected_start"], 22)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.pdf = self.base / 'demo.pdf'; make_pdf(self.pdf)
        self.digest = hashlib.sha256(self.pdf.read_bytes()).hexdigest()
        self.index = self.base / 'pages.jsonl'
        self.records = [{'record_type': 'source', 'source_id': 'src-1', 'file_name': 'demo.pdf',
                         'sha256': self.digest, 'extraction': 'pdftotext', 'page_count': 1,
                         'text_character_count': len(TEXT)},
                        {'record_type': 'page', 'page': 1, 'text': TEXT}]
        self.case = {'case_id': 'synthetic-test', 'output_contract': {'type': 'object',
            'properties': {'case_id': {'type': 'string'}, 'claims': {'type': 'array'},
                           'sources': {'type': 'array'}, 'optional_note': {'type': ['string', 'null']}},
            'required': ['case_id', 'claims', 'sources']}}
        self.evidence = {'evidence_id': 'evd-1', 'source_id': 'src-1', 'quote': TEXT,
                         'pdf_page': 1, 'extraction': 'pdftotext'}
        self.claim = {'claim_id': 'clm-1', 'statement': TEXT, 'evidence_status': 'direct_evidence',
                      'evidence': [self.evidence]}
        self.result = {'case_id': 'synthetic-test', 'claims': [self.claim],
                       'sources': [{'source_id': 'src-1', 'file_name': 'demo.pdf', 'sha256': self.digest}]}

    def write_inputs(self):
        save(self.base / 'case.json', self.case); save(self.base / 'result.json', self.result)
        self.index.write_text('\n'.join(json.dumps(r) for r in self.records)+'\n', encoding='utf-8')

    def cli(self, expected=0, text=None, extra=(), rewrite=True):
        if rewrite: self.write_inputs()
        args = [sys.executable, str(SCRIPT), '--case', str(self.base/'case.json'),
                '--result', str(self.base/'result.json'), '--index', str(self.index),
                '--report', str(self.base/'report.json')] + list(extra)
        proc = subprocess.run(args, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(proc.returncode, expected, proc.stdout+proc.stderr)
        if text: self.assertIn(text, proc.stdout+proc.stderr)
        return json.loads((self.base/'report.json').read_text(encoding='utf-8')) if (self.base/'report.json').exists() else None

    def test_optional_field_absent(self): self.cli()
    def test_nullable_optional(self):
        self.result['optional_note'] = None; self.cli()
    def test_harness_preserves_optional_contract_fields(self):
        self.cli(5, 'missing required', extra=['--harness-contract'])
        self.result['optional_note'] = None; self.cli(extra=['--harness-contract'])
    def test_wrapped_schema(self):
        self.case['output_contract'] = {'schema': self.case['output_contract']}; self.cli()
    def test_descriptor_optional(self):
        self.case['output_contract'] = {'fields': [{'name':'case_id','type':'string'}, {'name':'note','required':False,'type':'string'}]}; self.cli()
    def test_missing_required(self):
        del self.result['claims']; self.cli(5, 'missing required')
    def test_type(self):
        self.result['claims'] = 4; self.cli(5, 'expected type')
    def test_closed_extra(self):
        self.case['output_contract']['additionalProperties'] = False
        self.result['unexpected'] = True; self.cli(5, 'unexpected field')
    def test_wrong_page(self):
        self.evidence['pdf_page'] = 2; self.cli(4, 'absent')

    def test_quote_from_actual_text_requires_matching_lines_and_hash(self):
        path = self.base / 'notes.md'
        path.write_bytes(b"Other paper\nA measured value of\n15 units.\n")
        del self.evidence['pdf_page']
        self.evidence.update(line_start=2, line_end=3, quote="A measured value of 15 units.", extraction="utf8-text")
        self.result['sources'][0].update(file_name=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        options = ["--text", str(path)]
        report = self.cli(extra=options)
        self.assertEqual(report["quote_matches"][0]["line_start"], 2)
        self.evidence.update(line_start=1, line_end=2)
        self.cli(4, "not found on text lines", extra=options)
        self.evidence.update(line_start=2, line_end=3)
        path.write_bytes(b"Other paper\nA measured value of\n16 units.\n")
        self.cli(4, "source hash does not match", extra=options)
    def test_quote_paraphrase(self):
        self.evidence['quote'] = 'A boosted X.'; self.cli(4, 'quote not found')
    def test_missing_page_not_ignored(self):
        del self.evidence['pdf_page']; self.cli(4, 'both a quote and a PDF page')
    def test_unknown_evidence_mixed_with_valid(self):
        self.claim['evidence_ids'] = ['evd-1','evd-missing']; self.cli(4, 'unknown evidence ID')
    def test_bad_reference_type(self):
        self.claim['evidence_ids'] = [17]; self.cli(4, 'only strings')
    def test_missing_evidence(self):
        self.claim['evidence'] = []; self.cli(4, 'requires linked evidence')
    def test_missing_claim_id(self):
        del self.claim['claim_id']; self.cli(4, 'claim_id')
    def test_duplicate_claim(self):
        self.result['claims'].append(copy.deepcopy(self.claim)); self.cli(4, 'duplicate claim ID')
    def test_unknown_source(self):
        self.evidence['source_id'] = 'missing'; self.cli(4, 'resolves to 0 indexes')
    def test_extraction_mismatch(self):
        self.evidence['extraction'] = 'pdftotext-layout'; self.cli(4, 'resolves to 0 indexes')
    def test_inference_requires_derivation(self):
        self.claim['evidence_status'] = 'inference'; self.cli(4, 'requires a derivation')
    def test_not_reported_requires_search_scope(self):
        self.claim.update(evidence_status='not_reported',evidence=[]); self.cli(4, 'search_scope')
    def test_page_count_mismatch(self):
        self.records[0]['page_count'] = 2; self.cli(2, 'exactly cover')
    def test_character_count_mismatch(self):
        self.records[0]['text_character_count'] = 1; self.cli(2, 'text_character_count')
    def test_index_scalar(self):
        self.records.append([]); self.cli(2, 'must be an object')
    def test_duplicate_json_key(self):
        self.write_inputs(); (self.base/'result.json').write_text('{"a":1,"a":2}',encoding='utf-8')
        self.cli(2,'duplicate JSON',rewrite=False)
    def test_nan(self):
        self.write_inputs(); (self.base/'result.json').write_text('{"a":NaN}',encoding='utf-8')
        self.cli(2,'non-finite',rewrite=False)
    def test_source_hash(self):
        self.result['sources'][0]['sha256'] = '0'*64; self.cli(4, 'hash does not match')
    def test_report_cannot_overwrite_result(self):
        self.write_inputs(); before=(self.base/'result.json').read_bytes()
        self.cli(2,'must not overwrite',extra=['--report',str(self.base/'result.json')],rewrite=False)
        self.assertEqual(before,(self.base/'result.json').read_bytes())
    def test_sidecar(self):
        normalized = copy.deepcopy(self.result); save(self.base/'normalized.json',normalized)
        self.result = {'case_id':'synthetic-test','answer':'A increased X under condition C.'}
        self.case['output_contract'] = {'fields':['case_id','answer']}
        report = self.cli(extra=['--normalized',str(self.base/'normalized.json')])
        self.assertEqual(report['counts']['claims'],1)
    def test_index_only_warning(self):
        report=self.cli(); self.assertTrue(report['warnings'])

    def test_duplicate_quote_is_locatable(self):
        text = TEXT + " " + TEXT
        self.records[0]['text_character_count'] = len(text)
        self.records[1]['text'] = text
        report = self.cli()
        self.assertEqual(report['quote_matches'][0]['normalized_char_starts'], [0, len(TEXT) + 1])
        self.evidence['normalized_char_start'] = 1
        self.cli(4, 'offset does not identify')
        self.evidence['normalized_char_start'] = len(TEXT) + 1
        self.assertEqual(self.cli()['quote_matches'][0]['selected_start'], len(TEXT) + 1)

    def test_verification_requires_original_target_and_full_coverage(self):
        manifest = self.base / 'targets.json'
        self.claim['target_id'] = 'one'
        save(manifest, [{'target_id': 'one', 'statement': TEXT}])
        options = ['--verification-targets', str(manifest)]
        self.assertEqual(self.cli(extra=options)['counts']['verification_targets'], 1)
        self.claim['statement'] = 'A increased X.'
        self.cli(4, 'altered the original target', extra=options)
        save(manifest, [{'target_id': 'one', 'statement': TEXT}, {'target_id': 'two', 'statement': 'Other claim.'}])
        self.cli(4, 'missing primary verdict for target two', extra=options)

    @unittest.skipUnless(shutil.which('pdftotext'), 'real Poppler pdftotext is not on PATH')
    def test_real_pdf_end_to_end(self):
        self.write_inputs()
        proc=subprocess.run([sys.executable,str(INDEXER),'--pdf',str(self.pdf),'--source-id','src-1','--output',str(self.index)],capture_output=True,text=True)
        self.assertEqual(proc.returncode,0,proc.stderr)
        report=self.cli(extra=['--pdf',str(self.pdf)],rewrite=False)
        self.assertEqual(report['counts']['original_indexes_verified'],1)
        self.assertEqual(report['warnings'],[])

    @unittest.skipUnless(shutil.which('pdftotext'), 'real Poppler pdftotext is not on PATH')
    def test_forged_index_text(self):
        forged=TEXT+' Fabricated result.'
        self.records[1]['text']=forged; self.records[0]['text_character_count']=len(forged)
        self.cli(4,'differs from fresh',extra=['--pdf',str(self.pdf)])

    def test_real_pdf_end_to_end_pymupdf_and_bootstrap(self):
        try:
            import pymupdf  # noqa: F401
        except ImportError:
            self.skipTest('PyMuPDF not installed')
        self.evidence['extraction'] = 'pymupdf'
        self.write_inputs()
        proc = subprocess.run([sys.executable, '-B', str(INDEXER), '--pdf', str(self.pdf), '--source-id', 'src-1', '--backend', 'pymupdf', '--output', str(self.index)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        idx_out = json.loads(proc.stdout)
        self.assertEqual(idx_out['extraction'], 'pymupdf')
        report = self.cli(extra=['--pdf', str(self.pdf)], rewrite=False)
        self.assertEqual(report['counts']['original_indexes_verified'], 1)
        self.assertEqual(report['warnings'], [])
        # Test forged index detection with pymupdf backend
        lines = [json.loads(l) for l in self.index.read_text(encoding='utf-8').splitlines()]
        lines[1]['text'] = lines[1]['text'] + ' Forged.'
        lines[0]['text_character_count'] = len(lines[1]['text'])
        self.index.write_text('\n'.join(json.dumps(r) for r in lines) + '\n', encoding='utf-8')
        self.cli(4, 'differs from fresh', extra=['--pdf', str(self.pdf)], rewrite=False)
        # Test bootstrap_case.py
        work = self.base / 'bwork'
        out = self.base / 'bout'
        bproc = subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/bootstrap_case.py'), '--case', str(self.base / 'case.json'), '--input', str(self.base), '--work', str(work), '--output', str(out), '--backend', 'pymupdf'], capture_output=True, text=True)
        self.assertEqual(bproc.returncode, 0, bproc.stderr)
        bsum = json.loads(bproc.stdout)
        self.assertEqual(len(bsum['indexed_pdfs']), 1)
        self.assertEqual(bsum['result_checkpoint'], 'created_partial')
        self.assertTrue((out / 'result.json').is_file())
        second = self.base / 'supplement' / self.pdf.name
        second.parent.mkdir()
        shutil.copyfile(self.pdf, second)
        bproc = subprocess.run(bproc.args, capture_output=True, text=True)
        self.assertEqual(bproc.returncode, 0, bproc.stderr)
        bsum = json.loads(bproc.stdout)
        self.assertEqual(bsum['result_checkpoint'], 'preserved_existing')
        self.assertEqual(len({row['index'] for row in bsum['indexed_pdfs']}), 2)


if __name__ == '__main__': unittest.main(verbosity=2)
