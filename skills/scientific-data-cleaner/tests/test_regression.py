import sys, json, unittest, tempfile
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import clean_engine as m

class Regression(unittest.TestCase):
    def test_keys(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/'x.csv').write_text("id,visit,val\nA,,2\nA,,3\nA,1,2\nA,1,2\n")
            a=[]
            r=m._execute_table_cleaning(p,p,dict(table_rel="x.csv",primary_key_columns=["id","visit"],dedup_policy={"enabled":True}),a)
            self.assertEqual(r["rows_cleaned"],3)
            self.assertEqual(sum(x["fault_type"]=="incomplete_key" for x in a),2)
    def test_date(self):
        self.assertEqual(m._classify_cell('2026/12/01')['kind'],'text')
        self.assertEqual(m._classify_cell('2 mg/L')['kind'],'numeric_with_unit')
