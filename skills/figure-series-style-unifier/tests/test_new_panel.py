"""Synthetic direction and fail-closed review cases, independent of any platform inputs."""
import sys, tempfile, unittest
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from new_panel import plan_issues,compose
import series_style_engine as eng
class PanelTests(unittest.TestCase):
    def plan(self):
        return dict(file="new.svg",axis="horizontal",
            nodes=[dict(id=key,label=key+" info",asset="icon.svg") for key in "ABC"],
            edges=[["B","A"],["B","C"]])

    def test_edges_are_explicit(self):
        p=self.plan()
        self.assertFalse(plan_issues(p))
        self.assertFalse(plan_issues(dict(p,edges=[])))
        del p["edges"]
        self.assertTrue(plan_issues(p))

    def test_invalid_edges(self):
        for pairs in [[["B","D"]],[["A","C"]],[["A","B"],["B","A"]],[["A","A"]]]:
            self.assertTrue(plan_issues(dict(self.plan(),edges=pairs)))

    def test_label_identity(self):
        p=self.plan()
        p["nodes"][1]["id"]="A"
        self.assertTrue(plan_issues(p))
        p=self.plan()
        p["nodes"][1]["label"]=""
        self.assertTrue(plan_issues(p))

    def test_skip_unrequested_replacement(self):
        p=self.plan()
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            got,problems=compose(p,{},folder,folder,["panels/NEW.svg"],eng)
            self.assertIsNone(got)
            self.assertTrue(problems)
            self.assertFalse(list(folder.iterdir()))
