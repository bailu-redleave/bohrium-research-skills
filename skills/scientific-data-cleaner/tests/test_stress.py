import unittest, sys, csv, json, tempfile, math, subprocess
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import clean_engine as m

class Stress(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p=Path(tmp.name)

    def clean(self,content,**kwargs):
        (self.p/'in.csv').write_text(content,encoding='utf8')
        self.logs=[]
        m._execute_table_cleaning(self.p,self.p,dict(table_rel="in.csv",primary_key_columns=["id"],**kwargs),self.logs)
        return list(csv.DictReader((self.p/'in_cleaned.csv').read_text(encoding='utf8').splitlines()))

    def test_prefix_case(self):
        rows=self.clean("id,v\nx,1 mW\ny,1 MW\nz,2 µW\n",column_rules=[dict(column='v',target_unit='W',unit_conversions={'mW':.001,'MW':1e6,'μW':1e-6})])
        self.assertEqual([float(r['v']) for r in rows],[.001,1e6,.000002])

    def test_identifier(self):
        rows=self.clean("id,v\n000,0\n9999,3\nA-1,1\nA1,2\n",dedup_policy=dict(enabled=True))
        self.assertEqual([r['id'] for r in rows],['000','9999','A-1','A1'])

    def test_conflicting_rows(self):
        rows=self.clean("id,v\nQ,3\nQ,9\nB,1\nB,1\n",dedup_policy=dict(enabled=True))
        self.assertEqual([r['v'] for r in rows],['3','9','1'])
        self.assertTrue(any(e['fault_type']=='key_conflict' for e in self.logs))

    def test_no_lost_cells(self):
        with self.assertRaises(ValueError):self.clean("id,x\nQ,1,2\n")
        with self.assertRaises(ValueError):self.clean("id,x\nQ,1\n",column_rename_map={'x':'id'})

    def test_bound_zero(self):
        rows=self.clean("id,v\nQ,0\nB,2\n",column_rules=[dict(column='v',physical_min=1)])
        self.assertEqual(rows[0]['v'],'0')
        self.assertIn("OUT_OF_BOUNDS",rows[0].get('v_qc_flag',''))
