"""Additional checks using small synthetic inputs."""
import sys, unittest, tempfile, json, csv, shutil, os, math
from pathlib import Path
sys.dont_write_bytecode = True
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))

from label_fix_guard import inspect_png
from typeset import layout
try:
    from PIL import Image
except ImportError as exc:
    raise RuntimeError("Install Pillow to run this component. Missing module: " + str(exc.name)) from exc
class Readback(unittest.TestCase):
    def test_alpha(self):
        with tempfile.TemporaryDirectory() as td:
            a,b=Path(td)/'a.png',Path(td)/'b.png'
            im=Image.new('RGBA',(80,70),'white')
            im.putpixel((4,5),(200,3,10,0))
            im.putpixel((60,20),(0,0,0,255))
            im.save(a)
            im.putpixel((4,5),(2,3,10,0))
            im.putpixel((45,40),(0,0,0,255))
            im.save(b)
            x=inspect_png(a,b,[[1,2,10,9],[42,36,50,46]],protected_boxes=[[40,39,80,60]])
            self.assertEqual(x['per_box_visible_pixels'],[0,1])
            self.assertEqual(x['visible_change_boxes'],[None,[45,40,46,41]])
            self.assertEqual(x['protected_changed_pixels'],1)
            self.assertEqual(x['protected_pixels'],40*21)
    def test_keep_expression(self):
        class Measure:
            def textlength(self,text,font=None):return len(text)
        for value in ('18.3 ± 0.5 mW','7 +/- 2 mg','10 mA cm⁻²','35 °C'):
            self.assertIn(value,layout(Measure(),None,'Reading '+value,8))
