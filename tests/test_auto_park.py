import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from auto_park import AutoParkDelay
class AutoParkTests(unittest.TestCase):
    def setUp(self): self.clock=AutoParkDelay(5)
    def due(self,t,**options):
        state=dict(enabled=True,cropped=True,focused=False,parked=False,ready=True)
        state.update(options)
        return self.clock.due(t,**state)
    def test_wait_five_seconds(self):
        self.assertFalse(self.due(0)); self.assertFalse(self.due(4.99)); self.assertTrue(self.due(5))
    def test_original_remains_focused(self):
        self.assertFalse(self.due(0,focused=True)); self.assertFalse(self.due(20,focused=True))
        self.assertFalse(self.due(21)); self.assertFalse(self.due(25.99)); self.assertTrue(self.due(26))
    def test_return_before_five_seconds_resets(self):
        self.assertFalse(self.due(0)); self.assertFalse(self.due(4,focused=True)); self.assertFalse(self.due(5)); self.assertTrue(self.due(10))
    def test_no_cropped_preview_or_disabled(self):
        self.assertFalse(self.due(0)); self.assertFalse(self.due(6,cropped=False)); self.assertFalse(self.due(7)); self.assertFalse(self.due(20,enabled=False))
    def test_already_parked_no_second_move(self):
        self.assertFalse(self.due(0)); self.assertTrue(self.due(5)); self.assertFalse(self.due(6,parked=True)); self.assertFalse(self.due(20,parked=True))
    def test_no_virtual_display_no_move(self):
        self.assertFalse(self.due(0,ready=False)); self.assertFalse(self.due(10,ready=False)); self.assertTrue(self.due(11))
    def test_explicit_return_rearms(self):
        self.due(0); self.assertTrue(self.due(5)); self.clock.reset()
        self.assertFalse(self.due(6)); self.assertTrue(self.due(11))
if __name__=='__main__': unittest.main(verbosity=2)