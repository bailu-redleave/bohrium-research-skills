"""Additional checks using small synthetic inputs."""
import sys, unittest, tempfile, json, csv, shutil, os, math
from pathlib import Path
sys.dont_write_bytecode = True
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))

from series_delivery import request_review
from core_guardrails import sha256_file, write_json_lf
from series_style_engine import bind, panel_check
class ArtworkReview(unittest.TestCase):
    def test_file_receipt_states(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/'a.png').write_bytes(b'raw bytes for hash comparison only')
            src=sha256_file(p/'a.png')
            task=dict(file='b.png',reference='a.png',brief='Two nodes. Preserve 2 mW.')
            def check(files,previews=()):
                return request_review([task],{},None,p,files,previews,write_json_lf,p,sha256_file)[0][0]['status']
            self.assertEqual(check({}),'awaiting_artwork')
            self.assertEqual(check({'b.png':src}),'reference_or_preview')
            self.assertEqual(check({'b.png':'different'},['b.png']),'reference_or_preview')
            self.assertEqual(check({'b.png':'different'}),'awaiting_visual_review')
            task['review']=dict(sha256='different',observations='Two nodes with the required label.')
            self.assertEqual(check({'b.png':'different'}),'review_recorded')
            self.assertEqual(check({'b.png':'changed'}),'awaiting_visual_review')
    def test_host_reserved_css_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/'m.svg').write_text('<svg viewBox="0 0 2 4"><style>.t{fill:blue}</style><rect class="t"/></svg>',encoding='utf8')
            _,facts=bind('<svg><style>.asset1_t {fill:red}</style><rect id="s" width="20" height="20"/></svg>',[dict(asset='m.svg',target_id='s')],p)
            self.assertNotEqual(facts[0]['prefix'],'asset1_')
    def test_change_marker_selector(self):
        raw='<svg><style>.a {marker-end:url(#m)}</style><marker id="m"/><path class="a" d="M1 1L3 1"/></svg>'
        with self.assertRaises(ValueError):panel_check(raw,raw.replace('.a {','.b {'),[])
    def test_no_duplicate_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            _,errors,_=request_review([dict(file='b.png',brief='Chart',assets=['missing.svg'])],{},None,p,{'b.png':'b'},[],write_json_lf,p,sha256_file)
            self.assertTrue(errors)

    def test_no_relabel_of_preview(self):
        try:
            from PIL import Image
        except ImportError as exc:
            raise RuntimeError("Install Pillow to run this component. Missing module: " + str(exc.name)) from exc
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            im=Image.new("RGB",(128,32),"#aabbcc")
            im.putpixel((12,14),(2,3,4))
            im.save(d/"view.png");im.save(d/"supplied.png",compress_level=0)
            hashes={k:sha256_file(d/k) for k in ("view.png","supplied.png")}
            job=dict(file="supplied.png",brief="Keep one dot",review=dict(sha256=hashes["supplied.png"],observations="One dot."))
            rec,err,_=request_review([job],{},None,d,hashes,["view.png"],write_json_lf,d,sha256_file,output=d)
            self.assertNotEqual(hashes["view.png"],hashes["supplied.png"])
            self.assertEqual(rec[0]["status"],"reference_or_preview")
            self.assertTrue(err)

    def test_font_sizes_and_radius_are_explicit(self):
        from series_style_engine import harmonize
        from series_delivery import align
        import xml.etree.ElementTree as ET
        raw='<svg><rect width="22" height="60"/><rect width="50" height="20" rx="2"/><text font-size="18px">2 mW</text><text style="font-size:18px!important">3 MW</text></svg>'
        style=dict(font_family='Arial',font_size_map={'18':'15px'},border_radius=40)
        xml,changed=align(raw,style,{})
        doc=ET.fromstring(harmonize(xml,style,{},{}))
        self.assertEqual([x["index"] for x in changed],[1])
        self.assertEqual(float(doc[1].get('rx')),10)
        self.assertIsNone(doc[0].get('rx'))
        self.assertEqual(doc[2].get('font-size'),'15px')
        self.assertIn('15px !important',doc[3].get('style'))

    def test_unconfirmed_pixels_require_review(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            job=dict(file="new.png",brief="Rebuild one panel")
            for review in ({},{"observations":[],"sha256":"x"},{"observations":"Observed","sha256":"y"}):
                job["review"]=review
                rec,err,_=request_review([job],{},None,d,{"new.png":"x"},[],write_json_lf,d,sha256_file)
                self.assertEqual(rec[0]["status"],"awaiting_visual_review")
                self.assertTrue(err)
