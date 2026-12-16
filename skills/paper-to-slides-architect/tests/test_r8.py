"""Additional checks using small synthetic inputs."""
import sys, unittest, tempfile, json, csv, shutil, os, math
from pathlib import Path
sys.dont_write_bytecode = True
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))

import evidence as ev
class DisplayColumns(unittest.TestCase):
    def test_no_prefix_swap(self):
        for src,dst in [("Power_mW","Power (MW)"),("Voltage_V","Voltage (mV)"),("Dose_mg","Dose (μg)"),("Rate_pct","Rate")]:
            self.assertTrue(ev._display_columns([src],[dst])[1])
    def test_no_added_units(self):
        self.assertTrue(ev._display_columns(["Signal"],["Reading (V)"])[1])
    def test_density(self):
        self.assertEqual(ev._display_columns(["CurrentDensity_mA_cm2"],["Current density (mA/cm²)"])[1],"")
        self.assertTrue(ev._display_columns(["CurrentDensity_mA_cm2"],["Current (mA)"])[1])
    def test_retain_headers_when_ambiguous(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);(p/'data.csv').write_text('Key,Amount_mg\nA,20\nB,5\n',encoding='utf8')
            tab=ev.table_data(p,dict(source_rel='data.csv',display_headers=['Name','Amount (g)']))
            self.assertTrue(tab['header_review'])
            self.assertEqual(tab['headers'],['Key','Amount_mg'])
            self.assertEqual(tab['rows'],[['A','20'],['B','5']])

    def test_micro_sign_and_greek_mu(self):
        for unit in ('W','A','V','L','g','M'):
            raw='Signal_µ'+unit
            self.assertEqual(ev._display_columns([raw],['Reading (μ'+unit+')'])[1],'')
            self.assertTrue(ev._display_columns([raw],['Reading (m'+unit+')'])[1])
