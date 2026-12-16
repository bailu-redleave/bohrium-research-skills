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

    def test_split_text_measurements(self):
        import xml.etree.ElementTree as ET
        from series_style_engine import harmonize, panel_check
        raw='<svg><text>J = <tspan>12 </tspan><tspan>J</tspan>. Resp<tspan>Rate</tspan> 68%</text></svg>'
        terms={"RespRate":"Response rate","J":"Current density"}
        xml=harmonize(raw,{"font_family":"Arial"},{},terms)
        check=panel_check(raw,xml,["12 J","68%"],terms)
        self.assertEqual(check["labels"],["Current density = 12 J. Response rate 68%"])
        self.assertEqual(len(ET.fromstring(xml)[0]),3)

    def test_independent_text_positions(self):
        import xml.etree.ElementTree as ET
        from series_style_engine import harmonize
        raw='<svg><text><tspan>Ab</tspan><tspan x="90">Cd</tspan></text></svg>'
        xml=harmonize(raw,{"font_family":"Arial"},{},{"AbCd":"Joined"})
        label=ET.fromstring(xml)[0]
        self.assertEqual((label[0].text,label[1].text,label[1].get("x")),("Ab","Cd","90"))

    def test_corner_scope(self):
        import xml.etree.ElementTree as ET
        from series_delivery import align
        s='<svg><rect width="20" height="6"/><rect width="5" height="4" transform="scale(2)"/><ellipse rx="10" ry="4"/></svg>'
        text,log=align(s,{"geometry":{"rect_border_radius_px":7}},{"apply_rect_radius":True})
        root=ET.fromstring(text)
        self.assertEqual(len(log),1)
        self.assertEqual(float(root[0].get("rx")),3)
        self.assertIsNone(root[1].get("rx"))
        self.assertEqual(root[2].get("rx"),"10")

    def test_symbol_and_measurement(self):
        import xml.etree.ElementTree as ET
        from series_style_engine import harmonize
        s='<svg><text>J = 50 mA. Work = 12 J. CO2RR</text></svg>'
        dest=harmonize(s,{"font_family":"Arial"},{},{"J":"Current density","CO2RR":"CO2 reduction"})
        self.assertEqual(ET.fromstring(dest)[0].text,"Current density = 50 mA. Work = 12 J. CO2 reduction")
