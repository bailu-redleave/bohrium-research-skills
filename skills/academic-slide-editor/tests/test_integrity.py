import sys, unittest, tempfile, sqlite3, math
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import ppt_engine as e

class Integrity(unittest.TestCase):
    def setup_doc(self):
        import contextlib
        try:
            with contextlib.redirect_stdout(sys.stderr):
                from pptx import Presentation
        except ImportError as exc:raise RuntimeError(str(exc)) from exc
        doc=Presentation()
        doc.slides.add_slide(doc.slide_layouts[6])
        return doc

    def test_unsafe_numbers(self):
        import native_deck as nd
        doc=self.setup_doc()
        box=doc.slides[0].shapes.add_textbox(0,0,2000000,600000)
        for s,old in [("15 mg","5 mg"),("−5 mg","5 mg"),("2.5 mg","5 mg"),("1e-5","5"),("5.2 kg","5")]:
            box.text=s
            with self.assertRaises(ValueError):nd.edit_runs(box,old,"7")
            self.assertEqual(box.text,s)

    def test_full_unit_required(self):
        import native_deck as nd
        box=self.setup_doc().slides[0].shapes.add_textbox(0,0,2000000,600000)
        box.text="Power 5 mW"
        with self.assertRaises(ValueError):nd.edit_runs(box,"W","V")
        nd.edit_runs(box,"5 mW","12 mW")
        self.assertEqual(box.text,"Power 12 mW")
