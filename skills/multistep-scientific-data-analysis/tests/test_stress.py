import unittest, sys, csv, json, tempfile, math, subprocess
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import pipeline_engine as m

class Stress(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p=Path(tmp.name)

    def execute(self,data,steps,analyses=None):
        (self.p/'x.csv').write_text(data,encoding='utf8')
        spec=dict(case_id='qa',primary_source=dict(file='x.csv'),cleaning_steps=steps,analyses=analyses or [dict(id='a',type='describe',columns=['y'])])
        q=self.p/'spec.json'
        q.write_text(json.dumps(spec))
        r=subprocess.run([sys.executable,'-B',m.__file__,'run','--input',str(self.p),'--work',str(self.p/'work'),'--output',str(self.p/'out'),'--spec',str(q)],capture_output=True)
        return r.returncode

    def test_partial_keys(self):
        self.assertEqual(self.execute("id,d,y\nA,,3\nA,,5\nB,d,1\nB,d,1\n",[dict(op='drop_key_duplicates',columns=['id','d'])]),0)
        self.assertEqual(len((self.p/'out/cleaned_data.csv').read_text().splitlines()),4)

    def test_typo(self):
        self.assertNotEqual(self.execute("id,y\na,3\nb,2\n",[dict(op='drop_key_duplicates',columns=['wrong'])]),0)

    def test_constant(self):
        r,p=m._pearson([4,4,4],[1,2,3])
        self.assertIsNone(r)
        self.assertIsNone(p)

    def test_join(self):
        (self.p/'labs.csv').write_text("id,age\na,18\nb,22\n")
        st=dict(op='left_join',file='labs.csv',on=['id'],columns=['age'],validate='many_to_one',allow_unmatched=True)
        self.assertEqual(self.execute("id,y\na,3\na,5\nb,1\n,7\n",[st]),0)
        data=list(csv.DictReader((self.p/'out/cleaned_data.csv').read_text().splitlines()))
        self.assertEqual([r['age'] for r in data],['18','18','22',''])
        (self.p/'labs.csv').write_text("id,age\na,18\na,22\n")
        self.assertNotEqual(self.execute("id,y\na,3\nb,2\n",[st]),0)

    def test_low_signal(self):
        r,p=m._pearson([1e-13,2e-13,3e-13],[2,4,6])
        self.assertAlmostEqual(r,1)
