import csv, io, math, pathlib, subprocess, sys, unittest
import thermal as t
class TestThermal(unittest.TestCase):
    def test_scalar(self):
        self.assertAlmostEqual(.9*t.RCH,80.514)
        self.assertAlmostEqual((175-70)/.9-t.RCH,27.2066667,5)
        self.assertAlmostEqual(85+.1/.01117,93.95255,4)
        self.assertLess((150-70)/.9-t.RCH,0)
    def test_barrel(self):
        ac,af=t.via_areas(25,'ID')
        self.assertAlmostEqual(.0016/(390*ac),17.858280,5)
        self.assertLess(.35*af/(390*ac),.01)
        self.assertGreater(t.via_areas(25,'ID')[0],t.via_areas(25,'OD')[0])
    def test_limits(self):
        self.assertEqual(len(t.results()),54)
        for c in t.CASES:
            a=t.network(c,False); b=t.network(c,True)
            self.assertLess(b['theta_ext'],a['theta_ext'])
            self.assertTrue(0 < b['base_heat_fraction'] < 1)
            for m in (False,True):
                x,y=[t.network(c,m,n) for n in (12,24)]
                self.assertAlmostEqual(x['energy_balance'],1.,places=9)
                self.assertLess(abs(x['theta_ext']-y['theta_ext']),.02)
    def test_cli(self):
        csvbytes=subprocess.check_output([sys.executable,'-B',str(t.HERE/'thermal.py')])
        self.assertEqual(csvbytes.replace(b'\r\n',b'\n'),(t.HERE/'cases.csv').read_bytes().replace(b'\r\n',b'\n'))
    def test_gate(self):
        from gate import assess
        self.assertTrue(assess(65,.9,92)[0])
        self.assertFalse(assess(75,.9,95)[0])
        self.assertFalse(assess(86,.65,t.RCH)[0])
        self.assertFalse(assess(50,1.01,t.RCH)[0])
        with self.assertRaises(ValueError): assess(50,.9,float('nan'))
if __name__=='__main__':unittest.main()
