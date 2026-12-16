"""Only files created or explicitly supplied for this build may be certified."""
import argparse, contextlib, io, json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import series_style_engine as engine

def load(path):
    return json.loads(path.read_text(encoding="utf8"))

class CurrentOutputs(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        root = Path(td.name)
        self.src, self.out, self.work = (root/x for x in ("in","out","work"))
        for p in (self.src, self.out, self.work):
            p.mkdir()
        for name in ("a","b"):
            (self.src/(name+".svg")).write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 260 110">'
                '<rect width="250" height="100" fill="#dddddd"/>'
                '<text x="15" y="50">'+name+' 5 mW</text></svg>', encoding="utf8")
        self.cfg = dict(case_id="pair", style_tokens={"font_family":"DejaVu Sans"},
                        color_remapping={"#dddddd":"#aabbcc"}, png_previews=False)
        self.args = argparse.Namespace(case=self.src/"case.json", input=self.src,
            work=self.work, output=self.out, spec=self.work/"spec.json", strict=True)
    def build(self, required, targets=("a.svg",), extra=None):
        contract=dict(required_files=required)
        contract.update(extra or {})
        self.args.case.write_text(json.dumps(dict(case_id="pair",output_contract=contract)),encoding="utf8")
        self.args.spec.write_text(json.dumps(dict(self.cfg,target_svgs=list(targets))),encoding="utf8")
        with contextlib.redirect_stdout(io.StringIO()):
            rc=engine.cmd_build(self.args)
        return rc,load(self.out/"series-manifest.json")
    def test_stale_then_recovered(self):
        pair=["a.svg","b.svg"]
        self.assertEqual(self.build(pair,pair)[0],0)
        before=(self.out/"b.svg").read_bytes()
        self.cfg['color_remapping']['#dddddd']="#ddee99"
        rc,m=self.build(pair)
        self.assertEqual(rc,1)
        self.assertFalse(m["complete"])
        self.assertNotIn("b.svg",m["outputs"])
        self.assertEqual((self.out/"b.svg").read_bytes(),before)
        self.assertEqual(load(self.work/"delivery-gaps.json")["missing"],["b.svg"])
        self.assertNotIn("b.svg",load(self.out/"result.json")["required_files"])
        self.assertEqual(self.build(pair,pair)[0],0)
        self.assertIn("#ddee99",(self.out/"b.svg").read_text(encoding="utf8"))
    def test_equivalent_path_objects(self):
        paths=["a.svg","series-style-guide.md","series-prompt-pack.md","unified_panels/"]
        rc,m=self.build([{"path":s} for s in paths])
        self.assertEqual(rc,0)
        self.assertIn("unified_panels/a.svg",m["outputs"])
        self.assertIn("series-style-guide.md",m["outputs"])
        self.assertIn("series-prompt-pack.md",m["outputs"])
        self.assertIn("a.svg",load(self.out/"result.json")["required_files"])
    def test_optional_and_duplicate_entries(self):
        rc,m=self.build(["a.svg",{"path":"a.svg"},{"path":"excluded.md","required":False}])
        self.assertEqual(rc,0)
        self.assertEqual(load(self.out/"result.json")["required_files"],["a.svg"])
        self.assertNotIn("excluded.md",m["outputs"])
    def test_declared_external_figure_allowed(self):
        (self.out/"b.svg").write_bytes((self.src/"b.svg").read_bytes())
        self.cfg["delivered_figures"]=["b.svg"]
        rc,m=self.build(["a.svg","b.svg"])
        self.assertEqual(rc,0)
        self.assertIn("b.svg",m["outputs"])
        self.assertEqual(m["declared_figures"],["b.svg"])
    def test_directory_does_not_adopt_unlisted_old_members(self):
        folder=self.out/"unified_panels"
        folder.mkdir()
        (folder/"retired.svg").write_bytes((self.src/"b.svg").read_bytes())
        rc,m=self.build(["unified_panels/"])
        self.assertEqual(rc,1)
        self.assertEqual(load(self.work/"delivery-gaps.json")["unclaimed"],["unified_panels/retired.svg"])
        self.assertNotIn("unified_panels/retired.svg",m["outputs"])
        self.assertTrue((folder/"retired.svg").is_file())
        self.assertIn("unified_panels/a.svg",m["outputs"])
    def test_orphan_preview_and_stale_contact_sheet(self):
        for name in ("a.png","series_contact_sheet.png"):
            (self.out/name).write_bytes(b"old contents")
        rc,m=self.build(["a.png",{"path":"series_contact_sheet.png"}])
        self.assertEqual(rc,1)
        self.assertFalse(m["complete"])
        self.assertNotIn("a.png",m["outputs"])
        self.assertNotIn("series_contact_sheet.png",m["outputs"])
    def test_validation_and_result_are_built_in_this_run(self):
        rc,m=self.build(["a.svg","result.json","validation.json"])
        self.assertEqual(rc,0)
        self.assertIn("validation.json",m["outputs"])
    def test_missing_or_invalid_path_requires_review(self):
        for entry in ({}, {"path":""}, "../outside.svg", {"path":None}):
            with self.subTest(entry=entry):
                rc,m=self.build([entry])
                self.assertEqual(rc,1)
                self.assertFalse(m["complete"])
    def test_path_alias_follows_new_style(self):
        contract=dict(style_file=dict(type="path",value="copy-style.json"))
        self.assertEqual(self.build(["copy-style.json"],extra=contract)[0],0)
        self.cfg["style_tokens"]["font_family"]="Arial"
        rc,m=self.build(["copy-style.json"],extra=contract)
        self.assertEqual(rc,0)
        self.assertEqual(load(self.out/"copy-style.json"),load(self.out/"unified-style-config.json"))
        self.assertIn("copy-style.json",m["outputs"])
    def test_unrelated_json_cannot_fill_a_contract_path(self):
        (self.out/"old.json").write_text('{"stale":true}',encoding="utf8")
        rc,m=self.build([],extra=dict(summary_file=dict(type="path",value="old.json")))
        self.assertEqual(rc,1)
        self.assertNotIn("old.json",m["outputs"])
    def test_wrapped_contract_also_checks_current_outputs(self):
        self.assertEqual(self.build(["a.svg","b.svg"],("a.svg","b.svg"))[0],0)
        rc,m = self.build([],extra={"schema":{"required_files":[{"path":"b.svg"}]}})
        self.assertEqual(rc,1)
        self.assertNotIn("b.svg",m["outputs"])
    def test_outputs_including_manifest_and_normalized_paths(self):
        rc,m = self.build(["./validation.json","series-manifest.json",{"path":"./a.svg"}])
        self.assertEqual(rc,0)
        self.assertNotIn("series-manifest.json",m["outputs"])
        self.assertEqual(m["generated_figures"],["a.svg"])
        self.assertEqual(m["declared_figures"],[])
    def test_invalid_list_or_path_remains_partial(self):
        for files in ("a.svg",["bad\x00.svg"],["/app/output/a.svg"],[{"path":"."}]):
            with self.subTest(files=files):
                rc,m=self.build(files)
                self.assertEqual(rc,1)
                self.assertFalse(m["complete"])
    def test_unlisted_file_after_build_fails_separate_check(self):
        import subprocess
        rc,m=self.build(["unified_panels/"])
        self.assertEqual(rc,0)
        def verify():
            return subprocess.run([sys.executable,"-B",str(self.out/"verify_series_style.py"),
                                   str(self.out)],capture_output=True,timeout=15).returncode
        self.assertEqual(verify(),0)
        (self.out/"unified_panels"/"retired.svg").write_bytes((self.src/"b.svg").read_bytes())
        self.assertEqual(verify(),1)
    def verify(self, compare_source=False):
        import subprocess
        cmd=[sys.executable,"-B",str(self.out/"verify_series_style.py"),str(self.out)]
        if compare_source:
            cmd+=["--input-dir",str(self.src)]
        return subprocess.run(cmd,capture_output=True,timeout=15).returncode
    def test_reinit_requires_rebuild_without_deleting_figures(self):
        self.assertEqual(self.build(["a.svg"])[0],0)
        old=(self.out/"a.svg").read_bytes()
        self.assertEqual(self.verify(),0)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(engine.cmd_init(self.args),0)
        self.assertEqual(self.verify(),1)
        self.assertFalse(load(self.out/"series-manifest.json")["complete"])
        self.assertEqual((self.out/"a.svg").read_bytes(),old)
        self.assertEqual(self.build(["a.svg"])[0],0)
        self.assertEqual(self.verify(),0)
    def test_source_check_compares_the_actual_target(self):
        self.assertEqual(self.build(["a.svg"])[0],0)
        self.assertEqual(self.verify(True),0)
        (self.src/"b.svg").write_text("unused",encoding="utf8")
        self.assertEqual(self.verify(True),0)
        (self.src/"a.svg").write_bytes((self.src/"a.svg").read_bytes().replace(b"5 mW",b"12 mW"))
        self.assertEqual(self.verify(),0)
        self.assertEqual(self.verify(True),1)
    def test_source_check_includes_case_and_bound_icon(self):
        design=(self.src/"a.svg")
        design.write_bytes(design.read_bytes().replace(b"<rect ",b'<rect id="slot" '))
        self.cfg["asset_bindings"]={"a.svg":[{"target_id":"slot","asset":"b.svg"}]}
        self.assertEqual(self.build(["a.svg"])[0],0)
        self.assertEqual(self.verify(True),0)
        self.assertIn("b.svg",load(self.out/"series-manifest.json")["inputs"])
        original=(self.src/"b.svg").read_bytes()
        (self.src/"b.svg").write_bytes(original+b" ")
        self.assertEqual(self.verify(True),1)
        (self.src/"b.svg").write_bytes(original)
        self.args.case.write_bytes(self.args.case.read_bytes()+b" ")
        self.assertEqual(self.verify(True),1)
