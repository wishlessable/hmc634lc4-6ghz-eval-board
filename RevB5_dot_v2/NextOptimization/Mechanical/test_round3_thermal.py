"""热网络、薄层公差及四点支承模型的数值回归；不控制硬件。"""
import itertools
import unittest

from plate_model import deflection
from round3_thermal import candidate_stack, heat_rows


class ThermalNetworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = heat_rows()

    def test_complete_factorial_cases(self):
        expected = set()
        for corner, mount, ta, power in itertools.product(
            ('mid', 'adverse'), ('external_sink_assumed', 'free_plate'), (25, 70), (.65, .90)
        ):
            for k in (3.2, 6.):
                expected.add(('MC-01', corner, mount, ta, power, .78 if corner == 'mid' else .83, k))
            for depth, k in itertools.product((.15, .22, .30), (3., 6.)):
                expected.add(('MC-01b', corner, mount, ta, power, depth, k))
        ids = [tuple(row[key] for key in ('design', 'corner', 'mount', 'Ta_C', 'P_W', 'tim_mm', 'k_W_mK'))
               for row in self.rows]
        self.assertCountEqual(ids, expected)

    def test_tim_resistance_and_node_temperatures(self):
        for row in self.rows:
            with self.subTest(row=row):
                area_m2 = (4e-3)**2 * (1 if row['corner'] == 'mid' else .8)
                expected_tim = row['tim_mm'] * 1e-3 / (row['k_W_mK'] * area_m2)
                self.assertAlmostEqual(row['tim_K_W'], expected_tim)
                expected_pkg = row['Ta_C'] + row['P_W'] * row['theta_ext_K_W']
                self.assertAlmostEqual(row['Tpkg_model_C'], expected_pkg)
                self.assertAlmostEqual(row['Tch_model_C'], expected_pkg + 89.46 * row['P_W'])

    def test_baseline_and_thin_layer_reference_cases(self):
        # 固定既有输入下的代表工况，防止错误变更接触、底座散热或板体支路。
        for variant, mount, thickness, k, tj in (
            ('MC-01', 'external_sink_assumed', .78, 3.2, 128.53),
            ('MC-01', 'free_plate', .78, 3.2, 144.18),
            ('MC-01b', 'external_sink_assumed', .22, 6., 122.9),
        ):
            row, = (r for r in self.rows if
                    (r['design'], r['mount'], r['tim_mm'], r['k_W_mK'], r['corner'], r['Ta_C'], r['P_W']) ==
                    (variant, mount, thickness, k, 'mid', 25, .9))
            self.assertAlmostEqual(row['Tch_model_C'], tj, delta=.05)


class ToleranceTests(unittest.TestCase):
    def test_default_compression_extremes(self):
        expected = (.170, .295, .015, .170, 100*.015/.310, 100*.170/.340)
        for value, limit in zip(candidate_stack(), expected):
            self.assertAlmostEqual(value, limit)

    def test_excess_warp_and_boss_bottom_out(self):
        low, high, compression_min, *_ = candidate_stack(warp_mm=.040)
        self.assertAlmostEqual(low, .145)
        self.assertAlmostEqual(high, .320)
        self.assertAlmostEqual(compression_min, -.010)
        # 零间隙和负间隙均不能计算为正常受载接触。
        for boss in (2., 2.01):
            with self.assertRaises(ValueError):
                candidate_stack(spacer_mm=2.025, boss_mm=boss, warp_mm=0, measurement_mm=0)


class PlateDeflectionTests(unittest.TestCase):
    def test_force_symmetry_and_ritz_convergence(self):
        coarse, fine = (deflection(69, order=order) for order in (8, 12))
        self.assertAlmostEqual(fine['载荷_N'], 69e-3 * 16)
        self.assertLess(abs(fine['J1采样点高差_mm'] - fine['J2采样点高差_mm']), 1e-10)
        self.assertAlmostEqual(fine['U1垫区采样最大挠度_mm'], .00658, delta=.00010)
        self.assertAlmostEqual(fine['J1采样点高差_mm'], .00125, delta=.00010)
        for key in fine:
            if key.endswith('_mm'):
                self.assertLess(abs(coarse[key] - fine[key]), .00010, key)

    def test_linear_pressure_response(self):
        low, high = (deflection(pressure) for pressure in (34.5, 69.))
        for key in high:
            self.assertAlmostEqual(high[key], 2 * low[key], msg=key)


if __name__ == '__main__':
    unittest.main()
