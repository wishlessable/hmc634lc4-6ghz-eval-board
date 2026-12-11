"""截面回归、归档几何和 S 矩阵包络的独立检查。"""
import cmath
import csv
import json
import math
import unittest

import mask_sensitivity as model


def stored_rows(name):
    with (model.HERE / name).open(encoding="utf-8") as src:
        return list(csv.DictReader(src))


class TestMask(unittest.TestCase):
    def test_archived_geometry(self):
        g = model.geometry()
        self.assertAlmostEqual(g["B_profile_W_mm"], .25406757, places=7)
        for width in g["B_copper_W_mm"]:
            self.assertLess(abs(width - g["B_profile_W_mm"]), .000001)
        self.assertAlmostEqual(g["RF_window_mm"], .025, places=8)
        self.assertAlmostEqual(g["long_inner_gap_mm"], 5., places=8)

    def test_nominal_fem_and_reviewer_examples(self):
        p = model.section(.306, 3.8, .01524)
        self.assertAlmostEqual(p["bare_eps_eff"], 2.887335, places=5)
        self.assertAlmostEqual(p["covered_eps_eff"], 3.181056, places=5)
        self.assertAlmostEqual(p["covered_Z_ohm"], 48.997094, places=4)
        for f, length, phase in ((6, .05, .03), (20, .05, .10), (6, .2, .12)):
            actual, reflection, _, _ = model.limits(p, (length,), (), f)
            self.assertAlmostEqual(actual, phase, delta=.002)
            self.assertLess(model.db(reflection), -50.)

    def test_phase_and_complex_reflection_bounds(self):
        # ABCD 直接级联含两窗的相消/相长；在频带内逐点检查模型的无相消包络。
        g = model.geometry()
        grid = [dict((k, float(v)) for k,v in row.items()) for row in stored_rows("sections.csv")]
        rows = stored_rows("cam_bounds.csv")
        self.assertEqual(len(grid), 30)
        for item, case, windows in model.scenarios(g):
            long_line = item == "长件"
            gap = g["long_inner_gap_mm"] if long_line else 0.
            win = g["RF_window_mm"]
            original = (win, win) if long_line else (2 * win,)
            for upper in (8, 20):
                row, = (r for r in rows if (r["coupon"],r["cam"],r["band_GHz"]) ==
                        (item,case,"5-" + str(upper)))
                samples = [model.limits(p, windows, original, upper, transverse_change="横向" in case)
                           for p in grid]
                fields = ("covered_phase_bound_deg", "covered_S11_bound", "CAD_phase_bound_deg",
                          "CAD_deltaS11_bound")
                for column, field in enumerate(fields):
                    self.assertAlmostEqual(float(row[field]), max(s[column] for s in samples),
                                           delta=1.0e-6, msg=(case,field))
                for p in grid:
                    for step in range(9):
                        f = 5. + (upper-5.)*step/8
                        trans, refl = model.exact_local(p, windows, gap, f)
                        ref_trans, ref_refl = model.exact_local(p, original, gap, f)
                        observed = (abs(math.degrees(cmath.phase(trans))), abs(refl),
                                    abs(math.degrees(cmath.phase(trans/ref_trans))), abs(refl-ref_refl))
                        self.assertTrue(all(value <= float(row[k]) + 1.e-6
                                            for k,value in zip(fields, observed)), (case,f,observed))

    def test_two_window_hold_witness(self):
        g = model.geometry()
        p = model.section(g["B_profile_W_mm"], 3.8, .01524)
        gap = g["long_inner_gap_mm"]
        original = model.exact_local(p, (.025, .025), gap, 8.)
        widened = model.exact_local(p, (.2, .2), gap, 8.)
        phase = abs(math.degrees(cmath.phase(widened[0] / original[0])))
        self.assertGreater(phase, .2)
        summary = json.loads((model.HERE/"summary.json").read_text(encoding="utf-8"))
        self.assertFalse(summary["全部通常处理满足门槛"])
        witness = summary["长件_WB_名义材料_8GHz_每窗0.2_相对原图"]
        self.assertAlmostEqual(phase, witness["phase_deg"], delta=1.e-6)
        self.assertAlmostEqual(abs(widened[1]-original[1]), witness["deltaS11_mag"], delta=1.e-9)


if __name__ == "__main__":
    unittest.main()
