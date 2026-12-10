import unittest
import xml.etree.ElementTree as ET
from audit import population, loss_breakdown, topology

class AuditTests(unittest.TestCase):
    def test_duplicate_bom(self):
        with self.assertRaises(ValueError):
            population([dict(Designators="A1, A1",Qty="2",Assembly="")])
    def test_invalid_qty(self):
        with self.assertRaises(ValueError):
            population([dict(Designators="R1",Qty="2",Assembly="")])
    def test_ideal_lossless_fixture(self):
        result=loss_breakdown(-float("inf"),0)
        self.assertEqual(result["accepted_to_matched_output_loss_dB"],0)
        self.assertEqual(result["unreturned_untransmitted"],0)
    def test_active_data_is_not_a_passive_fixture(self):
        with self.assertRaises(ValueError):
            loss_breakdown(-10,1)
    def test_extra_input_device_demands_review(self):
        root=ET.fromstring('<export><nets><net name="/RF_IN"><node ref="J1" pin="1"/><node ref="U1" pin="3"/><node ref="D14" pin="1"/></net></nets></export>')
        with self.assertRaisesRegex(ValueError,"changed RF topology"):
            topology(root)
if __name__=="__main__":
    unittest.main()
