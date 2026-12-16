"""Focused regression checks, with temporary synthetic inputs only."""
import csv, json, sys, tempfile, unittest
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/"scripts"))

class DeliveryTests(unittest.TestCase):

    def test_explicit_delivery(self):
        import core_guardrails as g
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            case={"case_id":"k","output_contract":{"required_fields":["evidence"],"required_files":["ledger.csv"]}}
            obj=g.adapt_result_to_contract({"status":"partial"},case)
            self.assertNotIn("required_fields",obj)
            self.assertNotIn("required_files",obj)
            self.assertNotIn("evidence",obj)
            g.write_json_lf(d/"case.json",case)
            g.write_json_lf(d/"result.json",obj)
            def check():return g.validate_harness_contract(d/"result.json",d/"case.json")
            self.assertEqual(len(check()["errors"]),2)
            obj["evidence"]=[{"row":1}]
            g.write_json_lf(d/"result.json",obj)
            (d/"ledger.csv").write_bytes(b"")
            self.assertFalse(check()["valid"])
            (d/"ledger.csv").write_bytes(b"row\n1\n")
            self.assertTrue(check()["valid"])

    def test_closed_contract(self):
        import core_guardrails as g
        case={"output_contract":{"type":"object","properties":{"status":{"enum":["completed","partial"]}},
                                 "required":["status"],"additionalProperties":False}}
        self.assertEqual(g.adapt_result_to_contract(dict(status="partial",x=3),case),{"status":"partial"})

    def test_inner_edge_not_middle(self):
        from label_fix_guard import _edge_color_change
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow required for color readback")
        a=Image.new("RGBA",(10,10),"black")
        b=a.copy()
        b.putpixel((5,5),(255,255,255,255))
        box=[(1,1,9,9)]
        self.assertEqual(_edge_color_change(a,b,box)[0]["changed_pixels"],0)
        b.putpixel((1,5),(255,255,255,255))
        result=_edge_color_change(a,b,box)[0]
        self.assertEqual((result["samples"],result["changed_pixels"]),(48,1))
        self.assertAlmostEqual(result["max_delta_e76"],100,places=3)
