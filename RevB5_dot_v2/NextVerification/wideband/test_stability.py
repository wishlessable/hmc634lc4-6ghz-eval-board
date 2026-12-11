import csv,json,math,subprocess,sys,tempfile,unittest
from pathlib import Path
import stability as st

class Verify(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.base=Path(self.t.name);self.s=self.base/'test.s2p'
    def tearDown(self): self.t.cleanup()
    def test_analytic_matched(self):
        r=st.row(6,[0,2,.1,0],[0,0,0,0])
        for k,v in [('K',2.6),('mu',5),('mu_prime',5),('abs_delta',.2)]: self.assertAlmostEqual(r[k],v)
        self.assertTrue(r['bounded_sample']);self.assertAlmostEqual(r['S21_dB'],20*math.log10(2))
    def test_k_alone_false(self):
        r=st.row(6,[0,2,.6,0]);self.assertGreater(r['K'],1);self.assertFalse(r['nominal_sample'])
    def test_marginal(self): self.assertFalse(st.row(6,[0,2,.5,0])['nominal_sample'])
    def test_unilateral(self):
        r=st.row(6,[0,2,0,0],[.01,.01,.01,.01]);self.assertIsNone(r['K']);self.assertTrue(r['bounded_sample']);self.assertTrue(r['S12_magnitude_le_error'])
    def test_uncertainty(self):
        r=st.row(6,[0,2,.49,0],[0,.01,.02,0]);self.assertTrue(r['nominal_sample']);self.assertFalse(r['bounded_sample'])
    def test_db_ma_and_units(self):
        for opt,x in [('MHz S DB R 50','6000 -20 90 6.020599913 0 -20 0 -6.020599913 0'),('MHz S MA R 50','6000 .1 90 2 0\n .1 0 .5 0')]:
            self.s.write_text('! note\n# '+opt+'\n'+x+' ! footer\n'); (f,s),=st.read_s2p(self.s)
            self.assertEqual(f,6); self.assertAlmostEqual(abs(s[1]),2);self.assertAlmostEqual(s[0].imag,.1)
    def test_bad_grid_noise_reference(self):
        for txt in ['# GHz S RI R 75\n6 0 0 2 0 .1 0 0 0\n','# GHz S RI R 50\n6 0 0 2 0 .1 0 0 0\n6 0 0 2 0 .1 0 0 0\n','# GHz S RI R 50\n6 0 .2 2 .1\n5 0 .2 2 .1\n','[Version] 2.0\n','# GHz S RI R 50\n6 0 0 2 0 NaN 0 0 0\n']:
            self.s.write_text(txt)
            with self.assertRaises(ValueError):st.read_s2p(self.s)
    def cli(self,band,gap):
        self.s.write_text('# GHz S RI R 50\n5 0 0 2 0 .1 0 0 0\n6 0 0 2 0 .1 0 0 0\n7 0 0 2 0 .1 0 0 0\n')
        out=self.base/'out';subprocess.run([sys.executable,'-B',str(Path(st.__file__)),str(self.s),'--source','synthetic','--plane','matched synthetic','--bias','N/A','--band-ghz',*band,'--max-gap-ghz',gap,'--error','0','0','0','0','--out',str(out)],check=True,stdout=subprocess.DEVNULL)
        return json.loads((out/'summary.json').read_text())
    def test_cli_no_extrapolation(self):self.assertFalse(self.cli(['5','20'],'1')['span_covers_request'])
    def test_cli_gap(self):self.assertEqual(self.cli(['5','7'],'.5')['grid_and_bounds_screen'],'INCOMPLETE_OR_NOT_PROVEN')
    def test_cli_good(self):self.assertEqual(self.cli(['5','7'],'1')['grid_and_bounds_screen'],'BOUNDED_SAMPLES_ONLY')

if __name__=='__main__':unittest.main()
