import unittest, sys, csv, tempfile, json
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import clean_engine as engine


class DictionaryRules(unittest.TestCase):
    def run_table(self,txt,**options):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            f=folder/"input.csv"
            f.write_bytes(txt.encode())
            self.log=[]
            self.summary=engine._execute_table_cleaning(folder,folder,dict(table_rel=f.name,**options),self.log)
            self.assertEqual(f.read_bytes(),txt.encode())
            with (folder/"input_cleaned.csv").open(encoding="utf8",newline="") as stream:
                return list(csv.DictReader(stream))

    def test_default_dates_and_schema_override(self):
        data="id,d\n1,2024/1/5\n2,05-Mar-2024\n3,2024年4月9日\n4,01/02/2024\n5,29-Feb-2023\n"
        rule=dict(column="d",role="date")
        rows=self.run_table(data,column_rules=[rule])
        self.assertEqual([r["d"] for r in rows],["2024-01-05","2024-03-05","2024-04-09","01/02/2024","29-Feb-2023"])
        self.assertEqual(engine._iso_day("05-Mar-2024",["%Y-%m-%d"]),None)

    def test_metric_prefix_pair(self):
        rule=dict(metric_column="m",metric_match="P",value_column="v",unit_column="u",
                  target_unit="W",unit_conversions={"mW":"0.001","MW":"1000000"},physical_max=50)
        r=self.run_table("m,v,u\nP,1,mW\nP,1,MW\np,3,MW\nP,ND,mW\nP,0,W\nP,7,J\n",per_metric_rules=[rule])
        self.assertEqual([x["v"] for x in r],["0.001","1000000","3","","0","7"])
        self.assertEqual([x["u"] for x in r],["W","W","MW","mW","W","J"])
        self.assertIn("OUT_OF_BOUNDS",r[1]["v_qc_flag"])
        self.assertIn("UNMAPPED_UNIT",r[5]["v_qc_flag"])
        self.assertEqual(r[3]["v_status"],"not_detected")
        self.assertEqual(sum(x["action"]=="converted_unit" for x in self.log),3)

    def test_affine_scale_and_unknown_unit(self):
        rules=[dict(column="v",target_unit="K",unit_conversions={"°C":{"factor":1,"offset":"273.15"}})]
        r=self.run_table("v\n-40 °C\n0 °C\n30 m\n",column_rules=rules)
        self.assertEqual([v["v"] for v in r],["233.15","273.15","30 m"])
        self.assertIn("UNMAPPED_UNIT",r[2]["v_qc_flag"])

    def test_decimal_reporting(self):
        r=self.run_table("x,d\nA,1.23456789012345 mg\nB,1e-350\nC,9999\nD,0\n",
            column_rules=[dict(column="d",target_unit="g",unit_conversions={"mg":".001"},use_default_sentinels=False)])
        self.assertEqual([x["d"] for x in r],["0.00123456789012345","1e-350","9999","0"])
        self.assertEqual(r[1]["d_qc_flag"],"OUTSIDE_FLOAT_RANGE")
        self.assertEqual(self.summary["post_clean_column_stats"][1]["true_zero_count"],1)

    def test_calendar_validation(self):
        data="x,d\nA,03/04/2024\nB,29/02/2024\nC,29/02/2023\nD,2024/03/04\n"
        formats=["%d/%m/%Y","%m/%d/%Y"]
        r=self.run_table(data,column_rules=[dict(column="d",role="date",date_formats=formats)])
        self.assertEqual([x["d"] for x in r],["03/04/2024","2024-02-29","29/02/2023","2024/03/04"])
        self.assertEqual([bool(x["d_qc_flag"]) for x in r],[True,False,True,True])
        r=self.run_table(data,column_rules=[dict(column="d",role="date",date_formats=["%d/%m/%Y"])])
        self.assertEqual(r[0]["d"],"2024-04-03")

    def test_delimiter_inside_quoted_notes(self):
        r=self.run_table('id,note\na,"b;c;d;e;f"\nb,"one\ntwo"\n')
        self.assertEqual(r,[dict(id="a",note="b;c;d;e;f"),dict(id="b",note="one\ntwo")])

    def test_conflicting_scales(self):
        for conv in ({"µW":1,"μW":2},{"W":0},{"mW":"NaN"},{"W":100}):
            with self.assertRaises(ValueError):
                self.run_table('x,v\na,1 µW\n',column_rules=[dict(column="v",target_unit="W",unit_conversions=conv)])

    def test_conflicting_long_rules(self):
        rule=dict(metric_column="m",metric_match="P",value_column="v",unit_column="u",target_unit="W")
        with self.assertRaises(ValueError):
            self.run_table('m,v,u\nP,2,W\n',per_metric_rules=[rule,rule])

