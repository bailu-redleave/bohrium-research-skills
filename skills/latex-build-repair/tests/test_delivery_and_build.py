import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('build',ROOT/'scripts/latex_build.py');build=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(build)

class DeliveryTests(unittest.TestCase):
    def test_inspect_grouped_packages_and_avoid_early_success(self):
        project = self.base / "project"
        project.mkdir()
        (project / "paper.tex").write_text(
            "\\documentclass{article}\n\\usepackage{amsmath,fontspec}\n"
            "\\usepackage[backend=bibtex]{csquotes,biblatex}\n\\begin{document}Sample\\end{document}",
            encoding="utf-8")
        self.case["output_contract"]["properties"]["status"]["enum"] = ["completed"]
        case = self.base / "case.json"
        case.write_text(json.dumps(self.case), encoding="utf-8")
        result = subprocess.run([sys.executable, str(ROOT / "scripts/inspect_project.py"), "--case", str(case),
                                 "--input", str(project), "--output", str(self.out), "--work", str(self.base / "work")],
                                check=True, capture_output=True, text=True, encoding="utf-8")
        info = json.loads(result.stdout)["project"]
        self.assertEqual((info["recommended_engine"], info["bibliography_backend"]), ("xelatex", "bibtex"))
        self.assertIsNone(json.loads((self.out / "result.json").read_text(encoding="utf-8"))["status"])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.out=self.base/'output';self.out.mkdir()
        (self.out/'main.tex').write_text('synthetic source',encoding='utf-8')
        self.case={'case_id':'demo','output_contract':{'type':'object','properties':{'main_artifact':{'type':'string'},'status':{'type':'string'},'note':{'type':['string','null']}},'required':['main_artifact','status']}}
        self.result={'case_id':'demo','status':'completed','main_artifact':'main.tex'}
    def run_validator(self,expected=0,text=None,extra=(),rewrite=True):
        if rewrite:
            (self.base/'case.json').write_text(json.dumps(self.case),encoding='utf-8')
            (self.out/'result.json').write_text(json.dumps(self.result),encoding='utf-8')
        proc=subprocess.run([sys.executable,str(ROOT/'scripts/validate_delivery.py'),'--case',str(self.base/'case.json'),'--result',str(self.out/'result.json'),'--output',str(self.out),'--report',str(self.out/'validation.json')]+list(extra),capture_output=True,text=True,encoding='utf-8')
        self.assertEqual(proc.returncode,expected,proc.stdout+proc.stderr)
        report=json.loads((self.out/'validation.json').read_text(encoding='utf-8')) if (self.out/'validation.json').exists() else {}
        if text:self.assertIn(text,json.dumps(report)+proc.stderr)
        return report
    def test_valid_optional_absent(self):self.run_validator()
    def test_inspector_find_root_and_preserve_existing_delivery(self):
        project = self.base / "project"
        project.mkdir()
        (project / "paper.tex").write_text(
            "\\documentclass{article}\n\\usepackage{amsmath}\n\\begin{document}Sample\\end{document}\n",
            encoding="utf-8",
        )
        case = self.base / "case.json"
        case.write_text(json.dumps(self.case), encoding="utf-8")
        existing = self.out / "result.json"
        original = json.dumps(self.result).encode("utf-8")
        existing.write_bytes(original)
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts/inspect_project.py"), "--case", str(case), "--input",
             str(project), "--work", str(self.base / "work"), "--output", str(self.out)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(result["project"]["tex_root"], "paper.tex")
        self.assertEqual(result["project"]["packages"], ["amsmath"])
        self.assertEqual(result["result_checkpoint"], "preserved_existing")
        self.assertEqual(existing.read_bytes(), original)
    def test_harness_preserves_all_fields(self):
        self.run_validator(1,'required result fields',extra=['--harness-contract'])
        self.result['note']=None;self.run_validator(extra=['--harness-contract'])
    def test_required_nullable_scalar(self):
        self.case['output_contract']['required'].append('note');self.result['note']=None;self.run_validator()
    def test_wrong_field_type(self):
        self.result['main_artifact']=42;self.run_validator(1,'expected type')
    def test_nested_missing_field(self):
        self.case['output_contract']['properties']['details']={'type':'object','required':['id']};self.result['details']={};self.run_validator(1,'missing required')
    def test_enum(self):
        self.case['output_contract']['properties']['status']['enum']=['partial'];self.run_validator(1,'enum mismatch')
    def test_additional_field(self):
        self.case['output_contract']['additionalProperties']=False
        self.case['output_contract']['properties']['case_id']={'type':'string'}
        self.result['extra']=True;self.run_validator(1,'forbidden')
    def test_manual_constraint_not_passed(self):
        self.case['output_contract']['properties']['status']['pattern']='completed';self.run_validator(1,'manual_review_required')
    def test_artifact_escape(self):
        self.result['main_artifact']='../outside.tex';self.run_validator(1,'outside')
    def test_root_availability_keeps_artifact_checks(self):
        self.result.update(available=False, artifacts=["missing.pdf"])
        self.run_validator(1, "paths claimed as available artifacts do not exist")
    def test_report_insulates_source_and_unrelated_json(self):
        source = self.out / "source"
        source.mkdir()
        target = source / "new-validation.json"
        self.run_validator(2, "outside the delivered source tree", extra=["--report", str(target)])
        self.assertFalse(target.exists())
        recorded = self.out / "metadata.json"
        recorded.write_text('{"document":true}', encoding="utf-8")
        self.run_validator(2, "existing unrelated file", extra=["--report", str(recorded)])
        self.assertEqual(recorded.read_text(encoding="utf-8"), '{"document":true}')
    def test_empty_available_artifact(self):
        (self.out/'main.tex').write_text('');self.run_validator(1,'empty')
    def test_unavailable_partial(self):
        self.result.update(status='partial',compiled_pdf={'available':False,'reason':'engine absent','path':'main.pdf'});self.run_validator()
    def test_unavailable_completed(self):
        self.result['compiled_pdf']={'available':False,'reason':'engine absent','path':'main.pdf'};self.run_validator(1,'unavailable')
    def test_report_self_reference(self):
        self.result['validation_report']='validation.json';self.run_validator()
    def test_build_verification_detects_stale_pdf_and_source(self):
        project = self.out/'source'
        project.mkdir()
        source = project/'main.tex'
        source.write_text('synthetic source', encoding='utf-8')
        build_dir = self.out/'build'
        build_dir.mkdir()
        compiled = build_dir/'main.pdf'
        compiled.write_bytes(b'%PDF-1.4\nsynthetic provenance fixture')
        path = build_dir/'build-report.json'
        source_hash, count = build.tree_hash(project, build_dir)
        metadata = {
            'status': 'success', 'pdf_state': 'generated_by_successful_build',
            'clean_build_requested': True, 'auxiliary_state_reused': False,
            'project': str(project), 'build_dir': str(build_dir), 'pdf': str(compiled),
            'pdf_sha256': build.file_hash(compiled), 'source_tree_sha256': source_hash,
            'source_file_count': count,
            'main': 'main.tex',
        }
        path.write_text(json.dumps(metadata), encoding='utf-8')
        self.result.update(main_artifact='source/main.tex', compiled_pdf='build/main.pdf')
        options = ['--build-report', str(path)]
        self.assertEqual(self.run_validator(extra=options)['build_verification']['source_tree_sha256'], source_hash)
        self.result['main_artifact'] = 'main.tex'
        self.run_validator(1, 'different root .tex', extra=options)
        self.result['main_artifact'] = 'source/main.tex'
        source.write_text('changed source', encoding='utf-8')
        self.run_validator(1, 'source tree differs', extra=options)
        compiled.write_bytes(b'%PDF-1.4\nchanged fixture')
        self.run_validator(1, 'PDF hash differs', extra=options)
    def test_duplicate_json(self):
        self.run_validator();(self.out/'result.json').write_text('{"case_id":"demo","case_id":"other"}',encoding='utf-8');self.run_validator(2,'Duplicate JSON',rewrite=False)
    def test_report_cannot_overwrite_result(self):
        self.run_validator();before=(self.out/'result.json').read_bytes();self.run_validator(2,'must not overwrite',extra=['--report',str(self.out/'result.json')],rewrite=False);self.assertEqual(before,(self.out/'result.json').read_bytes())

class BuildTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.project=self.base/'project';self.project.mkdir()
        self.main=self.project/'main.tex';self.main.write_text('\\documentclass{article}\n\\begin{document}Synthetic.\\end{document}\n',encoding='utf-8')
        self.output=self.base/'build'
        self.args=argparse.Namespace(project=str(self.project),main='main.tex',build_dir=str(self.output),report=str(self.output/'build-report.json'),engine='pdflatex',max_passes=4,timeout=5,clean=True)
    def execute(self,mode='success',bib=False):
        if bib:self.main.write_text(self.main.read_text()+'\n\\bibliography{refs}\n');(self.project/'refs.bib').write_text('@misc{x,title={Synthetic}}')
        passes=[0]
        def fake(argv,cwd,out,timeout,environment,stage):
            if '-pass-' in stage:
                passes[0]+=1
                (out/'main.log').write_text('This is synthetic compiler fixture\n'+('! Undefined control sequence.\n' if mode=='failure' else ''),encoding='utf-8')
                (out/'main.pdf').write_bytes(b'placeholder instead of PDF' if mode == 'fake_pdf'
                                              else b'%PDF-1.4\nsynthetic fixture only\n%%EOF')
                (out/'main.aux').write_text(('\\bibdata{refs}\n' if bib else '')+(str(passes[0]) if mode=='nonconverge' else 'stable'))
                (out/'main.fls').write_text(f'PWD {cwd}\nOUTPUT main.aux\n')
            if stage.startswith('bibtex-'):
                (out/'main.bbl').write_text('synthetic bibliography')
                if mode == 'bib_error':
                    (out/'main.blg').write_text("Warning--I didn't find a database entry for \"x\"")
            return {'stage':stage,'argv':argv,'exit_code':1 if mode=='failure' else 0,'output_log':'synthetic-fixture.log'}
        with patch.object(build,'parse_args',return_value=self.args),patch.object(build.shutil,'which',return_value=sys.executable),patch.object(build,'run_command',side_effect=fake):
            code=build.main()
        return code,json.loads((self.output/'build-report.json').read_text(encoding='utf-8'))
    def test_synthetic_success(self):
        code,report=self.execute();self.assertEqual(code,0);self.assertEqual(report['status'],'success');self.assertEqual(report['engine_passes'],2)
    def test_synthetic_bibliography(self):
        code,report=self.execute(bib=True);self.assertEqual(code,0);self.assertEqual(report['bibliography_backend'],'bibtex');self.assertEqual(report['bibliography_jobs'],['main'])
        self.assertIn('bibtex-main', [command['stage'] for command in report['commands']])
    def test_missing_bibtex_key_blocks_zero_exit(self):
        code, report = self.execute("bib_error", bib=True)
        self.assertEqual((code, report["status"]), (1, "failed"))
        self.assertIn("undefined_citation", {d["category"] for d in report["outcome_diagnostics"]})
    def test_synthetic_failure(self):
        code,report=self.execute('failure');self.assertEqual(code,1);self.assertNotEqual(report['pdf_state'],'verified')
    def test_synthetic_nonconvergence(self):
        code,report=self.execute('nonconverge');self.assertEqual(code,1);self.assertIn('converge',report['failure'])
    def test_fake_pdf_is_not_success(self):
        code, report = self.execute('fake_pdf')
        self.assertEqual(code, 1)
        self.assertIn('output lacks a PDF header', report['failure'])
    def test_missing_engine(self):
        with patch.object(build,'parse_args',return_value=self.args),patch.object(build.shutil,'which',return_value=None),patch.object(build,'run_command',return_value={'exit_code':127,'argv':['pdflatex'],'stage':'unavailable'}):
            code=build.main()
        self.assertEqual(code,2);self.assertEqual(json.loads((self.output/'build-report.json').read_text())['status'],'blocked')
    def test_report_cannot_overwrite_source(self):
        self.args.report=str(self.main);before=self.main.read_bytes()
        with patch.object(build,'parse_args',return_value=self.args):code=build.main()
        self.assertEqual(code,2);self.assertEqual(before,self.main.read_bytes())
    def test_tectonic_preserves_required_biber_backend(self):
        self.args.engine = 'tectonic'
        source = self.main.read_text(encoding='utf-8')
        self.main.write_text(source.replace('\\begin{document}', '\\usepackage[backend=biber]{biblatex}\n\\begin{document}'), encoding='utf-8')
        with patch.object(build, 'parse_args', return_value=self.args), patch.object(build.shutil, 'which', return_value=sys.executable), patch.object(build, 'run_command') as invoke:
            code = build.main()
        self.assertEqual(code, 2)
        invoke.assert_not_called()
        report = json.loads((self.output/'build-report.json').read_text(encoding='utf-8'))
        self.assertIn('required biber backend', report['failure'])
    def test_analyze_log_captures_macro_context_and_blg(self):
        log_file = self.base / 'err.log'
        log_file.write_text('This is pdfTeX\n! Undefined control sequence.\nl.42 \\badmacro{x}\n', encoding='utf-8')
        info = build.analyze_log(log_file)
        self.assertEqual(info['error_count'], 1)
        self.assertEqual(info['diagnostics'][0]['line'], 42)
        self.assertIn('\\badmacro', info['diagnostics'][0].get('context', ''))
        blg_file = self.base / 'main.blg'
        blg_file.write_text("Warning--I didn't find a database entry for \"smith2024\"\nRepeated entry---line 10 of file refs.bib\n", encoding='utf-8')
        blg_items = build.analyze_blg(blg_file)
        cats = {item['category'] for item in blg_items}
        self.assertIn('undefined_citation', cats)
        self.assertIn('duplicate_bib_entry', cats)

if __name__=='__main__':unittest.main(verbosity=2)
