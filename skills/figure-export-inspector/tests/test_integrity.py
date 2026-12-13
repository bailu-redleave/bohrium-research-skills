import sys, unittest, tempfile, sqlite3, math
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import export_artwork as e

class Integrity(unittest.TestCase):
    def test_rotated_raster(self):
        import contextlib
        try:
            with contextlib.redirect_stdout(sys.stderr):
                import pymupdf as fitz
                from PIL import Image
        except ImportError as exc:raise RuntimeError(str(exc)) from exc
        import io
        stream=io.BytesIO()
        Image.new("RGB",(300,60),"navy").save(stream,"PNG")
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"chart.pdf"
            with fitz.open() as doc:
                page=doc.new_page(width=200,height=250)
                page.insert_image(fitz.Rect(20,20,34.4,92),stream=stream.getvalue(),rotate=90)
                doc.save(str(p))
            self.assertAlmostEqual(e.read_pdf(p)["dpi"],300,places=3)

    def test_real_tokens(self):
        for term,text in [("5 mg","15 mg"),("5 mg","−5 mg"),("5","5.2 mg"),("ATP","ATPase"),("Study A","Study\nA")]:
            self.assertFalse(e.check("required_text",term,text),text)
        self.assertTrue(e.check("required_text",["5 mg","ATP"],"Dose: 5 mg\nATP (mM)"))
