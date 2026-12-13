import sys, unittest, tempfile, sqlite3, math
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import clean_engine as e

class Integrity(unittest.TestCase):
    def clean(self,data,**opts):
        import csv
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/"x.csv").write_bytes(data.encode())
            e._execute_table_cleaning(p,p,dict(table_rel="x.csv",primary_key_columns=["id"],
                dedup_policy=dict(enabled=True,keep="first",normalize_key=True),**opts),[])
            with (p/"x_cleaned.csv").open(encoding="utf8",newline="") as f:return list(csv.DictReader(f))

    def test_scientific_keys(self):
        rows=self.clean("id,v\nX-α1,1\nX-β1,2\nX-é1,3\nX-é1,3\n")
        self.assertEqual([x["v"] for x in rows],["1","2","3"])

    def test_declared_key_sentinel(self):
        data="id,v\n9999,3\n9999,3\n"
        self.assertEqual(len(self.clean(data)),2)
        self.assertEqual(len(self.clean(data,column_rules=[dict(column="id",role="identifier",use_default_sentinels=False)])),1)

    def test_keep_spacing_policy(self):
        self.assertEqual(e._norm_key_token("A - 001"),e._norm_key_token("a001"))
        self.assertNotEqual(e._norm_key_token("A+1"),e._norm_key_token("A1"))
