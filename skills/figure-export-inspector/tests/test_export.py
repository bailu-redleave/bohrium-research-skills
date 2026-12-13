import unittest, json, tempfile, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class Export(unittest.TestCase):
    def run_one(self,ext,src=None,**kw):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)
            c=dict(file_name="fig."+ext,width_mm=90,height_mm=68,**kw)
            (p/'r.json').write_text(json.dumps(c))
            script=ROOT/'examples/plot.py'
            if src:
                script=p/"plot.py"
                script.write_text(src,encoding="utf8")
            subprocess.run([sys.executable,'-B',str(ROOT/'export_artwork.py'),str(p/'r.json'),str(script),str(p)],check=True,capture_output=True)
            r=json.loads((p/'preflight.json').read_text())
            self.assertEqual(r["measurements"]["bytes"],(p/c['file_name']).stat().st_size)
            return r
    def test_tiff(self):
        r=self.run_one("tif",format="TIFF",color_mode="RGB",compression="LZW",dpi=300)
        self.assertTrue(r["all_pass"],r)
        self.assertEqual(r["measurements"]["width_px"],1063)
    def test_pdf(self):
        r=self.run_one("pdf",vector=True,embed_fonts=True,transparent=False,color_mode="RGB")
        self.assertTrue(r["all_pass"],r)
        self.assertIn("Time",r["measurements"]["text"])
    def test_eps(self):
        r=self.run_one("eps",format="EPS",vector=True,embed_fonts=True,min_font_pt=8)
        for k in ("width_mm","height_mm","format","vector"):self.assertTrue(r["checks"][k]["pass"],r)
        if r["measurements"]["readable"] is None:self.assertFalse(r["all_pass"])
        else:self.assertTrue(r["all_pass"],r)
        self.assertTrue(r["checks"]["embed_fonts"]["pass"])
    def test_fail_closed(self):
        r=self.run_one("tif",max_file_size_bytes=1,unknown_metric=7)
        self.assertFalse(r["all_pass"])
        self.assertFalse(r["checks"]["max_file_size_bytes"]["pass"])
        self.assertFalse(r["checks"]["unknown_metric"]["pass"])
    def test_embedded_low_resolution(self):
        r=self.run_one("tif",src="""def make_figure():
    from matplotlib import pyplot as plt
    fig,ax=plt.subplots()
    ax.imshow([[1,2],[2,3]])
    return fig
""",dpi=300)
        self.assertTrue(r["checks"]["dpi"]["pass"])
        self.assertFalse(r["checks"]["min_native_dpi"]["pass"])
        self.assertFalse(r["all_pass"])
    def test_config(self):
        sys.path.insert(0,str(ROOT))
        import export_artwork as mod
        self.assertEqual(mod.config(dict(size_mm=[90,68])),dict(width_mm=90,height_mm=68))
        with self.assertRaises(ValueError):mod.config(dict(dpi=300,export=dict(resolution=600)))
    def test_glyph(self):
        r=self.run_one("pdf",src="""def make_figure():
    from matplotlib import pyplot as plt
    fig,ax=plt.subplots()
    ax.set_title(chr(0x10FFFD),fontfamily='DejaVu Sans')
    return fig
""")
        self.assertFalse(r["checks"]["no_render_warning"]["pass"])
    def test_overflow(self):
        r=self.run_one("pdf",src="""def make_figure():
    from matplotlib import pyplot as plt
    fig,ax=plt.subplots()
    fig.text(1.08,0.4,'OUTSIDE')
    return fig
""")
        self.assertFalse(r["checks"]["layout_inside_canvas"]["pass"])
    def test_gray(self):
        r=self.run_one("tiff",dpi=600,color_mode="grayscale",compression="LZW",transparent=False)
        self.assertTrue(r["all_pass"],r)
    def test_alpha(self):
        r=self.run_one("pdf",src="""def make_figure():
    from matplotlib import pyplot as plt
    fig,ax=plt.subplots()
    ax.plot([1,2],[2,1],alpha=.45)
    return fig
""",allow_transparency=False)
        self.assertTrue(r["measurements"]["alpha_evidence"]["translucent_marks"])
        self.assertFalse(r["checks"]["allow_transparency"]["pass"])

    def test_print_limits(self):
        r=self.run_one("tif",color_mode="CMYK",compression="lzw",min_width_px=1000,max_height_px=810,bit_depth=8,channels=4,pages=1,dpi=300)
        self.assertTrue(r["all_pass"],r)

    def test_required_text(self):
        r=self.run_one("pdf",required_text=["Signal (a.u.)","Time (s)"],pages=1)
        self.assertTrue(r["all_pass"],r)
        r=self.run_one("pdf",required_text=["Signal","absent"])
        self.assertFalse(r["checks"]["required_text"]["pass"])

    def test_infer_dpi(self):
        r=self.run_one("tif",width_px=2126,height_px=1606)
        self.assertEqual(r["measurements"]["dpi"],600)
        self.assertTrue(r["all_pass"],r)

    def test_ranges(self):
        r=self.run_one("tif",min_height_mm=68,max_width_mm=89,min_width_px=1200)
        self.assertFalse(r["checks"]["max_width_mm"]["pass"])
        self.assertFalse(r["checks"]["min_width_px"]["pass"])

