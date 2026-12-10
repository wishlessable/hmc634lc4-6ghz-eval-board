import subprocess,sys,csv,tempfile,unittest
from pathlib import Path
from independent_metrics import evaluate,clip

def ev(y,mode='open',dt=.0005):
    t=[i*dt for i in range(len(y))]
    return evaluate(t,y,mode,0,t[-1],dt)
class Tests(unittest.TestCase):
    def test_lerp(self): self.assertEqual(clip([0,1,2],[0,2,0],.5,1.5),([.5,1,1.5],[1.,2,1.]))
    def test_fast(self):
        r=ev([5,.51,.4,.1,0,0]); self.assertTrue(r["pass"]);self.assertAlmostEqual(r["first_falling_delay_s"],.000545454545)
    def test_equal(self): self.assertFalse(ev([5,1,.5,.1,0,0])["pass"])
    def test_rebound(self):
        r=ev([5,.4,.55,.4,.1,0]); self.assertFalse(r["pass"]);self.assertEqual(r["rebound_crossings"],1)
    def test_no_initial(self):
        with self.assertRaises(ValueError):ev([0]*8)
    def test_truncate(self):
        with self.assertRaises(ValueError):ev([5,.2,0,0])
    def test_residual(self): self.assertTrue(ev([4.8,3.2,2.4,1,.01],'brownout')["pass"])
    def test_transient_lost_by_using_final(self):
        r=ev([4.8,3.2,3.46,.01,0],'brownout')
        self.assertFalse(r['pass']); self.assertAlmostEqual(r['rebound_V'],.26)
    def test_exact50mV(self): self.assertFalse(ev([0,.05,0,0,0],'brownout')["pass"])
    def test_noncausal(self): self.assertEqual(ev([3.,2.,2.,1.,0.],'brownout')['rebound_V'],0)
    def test_startup(self): self.assertFalse(ev([0,0,.051,0,0],'startup')["pass"])
    def test_missing_or_gap(self):
        with self.assertRaises(ValueError):evaluate([0,1,2],[5,0,0],'open',0,2.1,2)
        with self.assertRaises(ValueError):evaluate([0,1,2],[5,0,0],'brownout',0,2,.5)
    def test_cli(self):
        with tempfile.TemporaryDirectory(prefix="无片_") as d:
            fp=Path(d,"有残压.csv")
            with fp.open("w",newline="") as f:
                csv.writer(f).writerows([["t","v"],[0,5],[.001,3],[.002,2]])
            cli=Path(__file__).with_name("independent_metrics.py")
            args=[sys.executable,str(cli),"brownout",str(fp),"--tcol","t","--ycol","v","--event-s","0","--end-s",".002","--max-gap-s",".001"]
            self.assertEqual(subprocess.run(args,capture_output=True).returncode,0)
            args[-1]=".0001"; self.assertEqual(subprocess.run(args,capture_output=True).returncode,2)
if __name__=="__main__":unittest.main()
