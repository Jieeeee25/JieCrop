import sys,time,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import JieMirror as m
from PySide6.QtCore import QRectF
from PySide6.QtTest import QTest
app=m.QApplication.instance() or m.QApplication([])
app.setQuitOnLastWindowClosed(False)
class FocusLiveTests(unittest.TestCase):
    def test_focus_return_on_real_test_window(self):
        work=m.virtual_work()
        if not work:self.skipTest('virtual screen unavailable')
        host=m.Host(); host.keep.setChecked(False)
        f=m.QWidget();f.setWindowTitle('JieCrop focus test');f.setGeometry(100,130,470,320);f.show();QTest.qWait(150)
        h=int(f.winId());s=m.Source(h);host.sources[h]=s;v=m.View(host,s)
        try:
            end=time.monotonic()+6
            while s.image is None:
                QTest.qWait(50);self.assertLess(time.monotonic(),end)
            original=m.bounds(h)
            v.apply_crop(QRectF(35,45,180,105));QTest.qWait(180)
            b=v.return_button; self.assertEqual(b.text(),'聚焦');self.assertEqual(b.accessibleName(),'聚焦')
            QTest.mouseClick(b,m.Qt.LeftButton);QTest.qWait(400)
            self.assertTrue(s.original); self.assertEqual(b.text(),'返回原窗口')
            parked=m.bounds(h);self.assertGreaterEqual(parked[0],work[0]);self.assertEqual(parked[2:],original[2:])
            QTest.mouseClick(b,m.Qt.LeftButton);QTest.qWait(400)
            self.assertFalse(s.original);self.assertEqual(b.text(),'聚焦');self.assertEqual(m.bounds(h),original)
        finally:
            v.close();f.close();host.shutdown();QTest.qWait(200)
if __name__=='__main__':unittest.main(verbosity=2)
