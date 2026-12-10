import cmath
import math
from pathlib import Path
import tempfile
import unittest
import fixture_check as f

def star(x,y):
    # Direct signal-flow cascade, independent of chain conversion/correction.
    r,t,u,q=x; p,v,w,s=y; den=1-q*p
    return r+u*p*t/den,v*t/den,u*w/den,s+v*q*w/den

HAVE_MODELS = (f.ROOT/f.FIX).is_file() and (f.ROOT/f.THRU).is_file()
NEED_MODELS = unittest.skipUnless(
    HAVE_MODELS, "missing passive model S2P files at repository root (see ../README.md)")

class Checks(unittest.TestCase):
    @NEED_MODELS
    def test_current_design(self):
        j=f.audit(f.ROOT)
        self.assertEqual(j["points"],301)
        self.assertEqual(j["geometric_delta_mm"],4.726)
        self.assertAlmostEqual(j["scalar_divide_residual_6GHz_deg"],60.94220,4)
        self.assertAlmostEqual(j["scalar_divide_residual_6GHz_dB"],0.058826,5)
        self.assertEqual(j["THRU_6GHz_S11_below_minus20_count"],70)
        self.assertAlmostEqual(float(j["THRU_6GHz_worst_case"]["S11_dB"]),-15.889481,5)

    def test_active_asymmetric_deembedding(self):
        # Different passive-like fixture S11/S22 and two *different* error boxes.
        l=(.08+.13j,.83+.22j,.83+.22j,.13-.1j)
        r=(-.12+.2j,.76-.17j,.76-.17j,.04+.02j)
        for u in (0j,.01+.012j):
            dut=(-.2+.15j,4.1-2.6j,u,.11+.14j)
            embedded=star(star(l,dut),(r[3],r[2],r[1],r[0]))
            recovered=f.correct(embedded,l,r)
            self.assertLess(max(abs(a-b) for a,b in zip(dut,recovered)),1e-12)
            self.assertGreater(max(abs(a-b) for a,b in zip(dut,f.correct(embedded,l,f.flip(r)))),.05)

    @NEED_MODELS
    def test_file_entrypoints_and_guards(self):
        ref=f.read_s2p(f.ROOT/f.FIX)
        with tempfile.TemporaryDirectory() as d:
            ip,op=Path(d)/"meas.s2p",Path(d)/"est.s2p"
            ident=(0j,1+0j,1+0j,0j)
            for form in ("RI","DB","MA"):
                z=ref[6000000000]
                s=star(z,f.flip(z))
                def pair(c):
                    if form=="RI": return (c.real,c.imag)
                    return (f.db(c) if form=="DB" else abs(c),math.degrees(cmath.phase(c)))
                ip.write_text(f"# MHz S {form} R 50\n6000 "+" ".join(str(n) for a in s for n in pair(a))+"\n")
                f.correct_file(f.ROOT,ip,op)
                self.assertLess(max(abs(a-b) for a,b in zip(ident,f.read_s2p(op)[6000000000])),1e-12)
                with self.assertRaises(FileExistsError): f.correct_file(f.ROOT,ip,op)
                op.unlink()
            for line in ("# GHz S RI R 75\n6 0 0 1 0 1 0 0 0",
                         "# GHz S RI R 50\n20 0 0 1 0 1 0 0 0",
                         "# GHz S RI R 50\n6.005 0 0 1 0 1 0 0 0",
                         "# GHz S RI R 50\n6 nan 0 1 0 1 0 0 0",
                         "# GHz S RI R 50\n6 0 0 0 0 1 0 0 0"):
                ip.write_text(line+"\n")
                with self.assertRaises(ValueError): f.correct_file(f.ROOT,ip,op)
                self.assertFalse(op.exists())

if __name__=="__main__": unittest.main()
