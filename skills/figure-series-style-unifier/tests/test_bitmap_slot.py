"""Exercise explicit icon bindings, including non-square raster originals."""
import base64,sys,tempfile,unittest
import xml.etree.ElementTree as ET
from pathlib import Path
try:
    from PIL import Image
except ImportError as exc:
    raise RuntimeError("Install Pillow to run this component") from exc
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import series_style_engine as se

HOST='<svg xmlns="http://www.w3.org/2000/svg" width="200" height="120" viewBox="0 0 200 120"><rect width="200" height="120" fill="white"/><rect x="10" y="10" width="80" height="80" id="sensor"/><text x="10" y="110">5 mW</text></svg>'
BIND=[dict(target_id='sensor',asset='detector.png')]

class OriginalBitmap(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.asset=self.root/'detector.png'
    def test_lossless_png_slot(self):
        im=Image.new("RGBA",(32,16),(19,98,172,255))
        im.putpixel((0,0),(0,0,0,0))
        im.save(self.asset)
        result,facts=se.bind(HOST,BIND,self.root)
        node=ET.fromstring(result).find('.//{*}image')
        uri=node.get('{http://www.w3.org/1999/xlink}href')
        self.assertEqual(base64.b64decode(uri.split(',')[1],validate=True),self.asset.read_bytes())
        self.assertEqual(facts[0]['placed_bounds'],[10,30,80,40])
        self.assertEqual(facts[0]['sha256'],se.sha256_file(self.asset))
        self.assertEqual(se.panel_check(result,result,['5 mW'])['labels'],['5 mW'])
    def test_jpeg_in_portrait_slot(self):
        self.asset=self.root/'tall.jpg'
        Image.new('RGB',(12,30),'#d55012').save(self.asset)
        result,facts=se.bind(HOST,[dict(target_id='sensor',asset=self.asset.name)],self.root)
        self.assertIn('data:image/jpeg;base64,',result)
        self.assertEqual(facts[0]['placed_bounds'],[34,10,32,80])
    def test_no_silent_filename_mismatch(self):
        Image.new('RGB',(8,6),'#1168a7').save(self.asset,format='JPEG')
        with self.assertRaises(se.ReviewNeeded):
            se.bind(HOST,BIND,self.root)
    def test_do_not_choose_first_frame(self):
        im=Image.new('RGB',(4,4),'aqua')
        im.save(self.asset,save_all=True,append_images=[Image.new('RGB',(4,4),'yellow')])
        with self.assertRaises(se.ReviewNeeded):
            se.bind(HOST,BIND,self.root)
    def test_empty_asset_does_not_count(self):
        Image.new('RGBA',(8,6),(12,12,12,0)).save(self.asset)
        with self.assertRaises(se.ReviewNeeded):
            se.bind(HOST,BIND,self.root)

