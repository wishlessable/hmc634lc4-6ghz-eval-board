import unittest
from thermal_model import network
from rf_model import covered_line
from study import thermal,rf

class Screening(unittest.TestCase):
 def test_reference(self):
  for mount,theta in [(False,52.983011),(True,19.348132)]:
   self.assertAlmostEqual(network(mount)['theta_ext'],theta,places=5)
 def test_direction(self):
  for mount in False,True:
   baseline=network(mount)['theta_ext']
   for delta in [{'nvia':16,'d':.25},{'kfill':8},{'outer_um':70}]:
    self.assertLess(network(mount,**delta)['theta_ext'],baseline)
 def test_coverage_and_nonapproval(self):
  self.assertEqual(len(thermal()),30)
  self.assertTrue(all(r[-1]>150 for r in thermal() if r[2]==70))
 def test_dielectric_effects(self):
  rows=rf()
  self.assertEqual(len(rows),6)
  self.assertGreater(rows[4][-2],rows[1][-2])
  self.assertLess(rows[4][-1],rows[1][-1])
  z1,il1=covered_line(4.4,.02);z2,il2=covered_line(4.4,.02,length=22.3376)
  self.assertAlmostEqual(il2,2*il1)
if __name__=='__main__':unittest.main()
