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

    def test_native_crop(self):
        import contextlib,io,native_deck as nd
        try:
            with contextlib.redirect_stdout(sys.stderr):
                from PIL import Image
                from pptx import Presentation
        except ImportError as exc:raise RuntimeError(str(exc)) from exc
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            doc=self.setup_doc()
            f=io.BytesIO()
            im=Image.new("RGB",(300,100),"blue")
            im.paste("yellow",(60,0,180,100))
            im.save(f,"PNG")
            pic=doc.slides[0].shapes.add_picture(io.BytesIO(f.getvalue()),0,0,1200000,1000000)
            pic.crop_left=.2
            pic.crop_right=.4
            doc.save(str(p/"src.pptx"))
            cfg=dict(slide=1,shape_id=pic.shape_id)
            dest=self.setup_doc()
            sl=dest.slides[0]
            spec=dict(starting_deck_rel="src.pptx")
            area=(100000,100000,3000000,1500000)
            with self.assertRaises(ValueError):nd.migrate(sl,area,p,spec,dict(transfer=cfg))
            cfg["preserve_crop"]=True
            nd.migrate(sl,area,p,spec,dict(transfer=cfg))
            dest.save(str(p/"out.pptx"))
            obj=Presentation(str(p/"out.pptx")).slides[0].shapes[0]
            self.assertEqual(obj.image.blob,f.getvalue())
            self.assertEqual([obj.crop_left,obj.crop_right],[.2,.4])
            self.assertEqual(obj.width/obj.height,1.2)
            self.assertEqual([obj.left,obj.top],[700000,100000])
