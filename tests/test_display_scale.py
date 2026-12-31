import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.getenv('JIECROP_TEST_ROOT', str(Path(__file__).resolve().parents[1])))
import display_profile as d


class DisplayScaleTests(unittest.TestCase):
    def read(self, lo, current, hi, error=0):
        def reply(ptr):
            p = ptr._obj
            p.minimum, p.current, p.maximum = lo, current, hi
            return error
        with patch.object(d, 'paths', return_value={'V': (d.Luid(), 1)}), \
             patch.object(d.U, 'DisplayConfigGetDeviceInfo', side_effect=reply), \
             patch.object(d, 'effective_scale', return_value=150):
            return d.read_scale('v')

    def test_invalid_preset_cannot_be_written(self):
        self.assertEqual(self.read(0, -10, 3), (150, None))
        self.assertEqual(self.read(0, 4, 3), (150, None))
        self.assertEqual(self.read(0, 0, 0, 87), (150, None))

    def test_normal_relative_preset(self):
        value, packet = self.read(-1, 0, 3)
        self.assertEqual(value, 125)
        self.assertEqual(packet.minimum, -1)
        self.assertEqual(self.read(-1,-1,3)[0], 100)

    def test_mismatch_is_read_only_when_preset_invalid(self):
        with patch.object(d, 'primary_device', return_value='p'), \
             patch.object(d, 'virt_name', return_value='v'), \
             patch.object(d.a, 'EnumDisplayMonitors', return_value=[(1,None,None)]), \
             patch.object(d.a, 'GetMonitorInfo', return_value={'Device':'v'}), \
             patch.object(d, 'get_mode', return_value=(2560,1440,60)), \
             patch.object(d.a, 'EnumDisplaySettings', side_effect=d.a.error('end')), \
             patch.object(d, 'read_scale', side_effect=[(100,None),(125,None)]), \
             patch.object(d.U, 'DisplayConfigSetDeviceInfo') as setter, \
             patch.object(d.a, 'ChangeDisplaySettingsEx') as change:
            with self.assertRaisesRegex(RuntimeError, '手动匹配'):
                d.match_virtual()
            setter.assert_not_called()
            change.assert_not_called()


if __name__ == '__main__':
    unittest.main()
