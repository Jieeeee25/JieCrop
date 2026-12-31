import ctypes as c
from ctypes import wintypes as wt
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.getenv('JIECROP_TEST_ROOT', str(Path(__file__).resolve().parents[1])))
import JieMirror as m
from window_edges import snap_offset
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QToolButton

app = m.QApplication.instance() or m.QApplication([])
app.setQuitOnLastWindowClosed(False)


class WindowTests(unittest.TestCase):
    def test_rounded_selection(self):
        host = Mock(sources={})
        source = Mock(h=1, views=set(), original=None)
        source.image = m.QImage(880, 500, m.QImage.Format_RGB32)
        source.image.fill(0xff22364c)
        view = m.View(host, source)
        self.addCleanup(view.close)
        view.resize(440, 250+view.HEADER)
        view.setWindowTitle('拖选区域 · Esc 取消')
        QTest.qWait(100)
        a, b = m.QPoint(60,80), m.QPoint(380,230)
        QTest.mousePress(view, m.Qt.LeftButton, pos=b)
        QTest.mouseMove(view, a)
        shot = view.grab().toImage()
        ratio = view.devicePixelRatioF()
        self.assertEqual(shot.pixelColor(a*ratio).name(), '#22364c')
        self.assertNotEqual(shot.pixelColor(m.QPoint(220,80)*ratio).name(), '#22364c')
        if os.getenv('JIECROP_PREVIEW_DIR'):
            shot.save(str(Path(os.environ['JIECROP_PREVIEW_DIR'])/'rounded-selection.png'))
        QTest.mouseRelease(view, m.Qt.LeftButton, pos=a)
        self.assertEqual(view.crop, m.QRectF(120,96,640,300))

    def test_same_corner_at_all_sizes(self):
        host = Mock(sources={})
        source = Mock(h=1, views=set(), original=None, image=None)
        view = m.View(host, source)
        self.addCleanup(view.close)
        reference = None
        for width, height in [(800,500), (400,300), (200,100), (120,80)]:
            view.resize(width, height)
            QTest.qWait(50)
            image = view.grab().toImage()
            corner = image.copy(0, 0, 24, 24)
            if reference is None:
                reference = corner
            self.assertEqual(corner, reference, (width, height))

    def test_alignment(self):
        peer = [(0, 0, 300, 200)]
        self.assertEqual(snap_offset((311, 3, 500, 90), peer), (-5, -3))
        self.assertEqual(snap_offset((-200, 0, -9, 90), peer), (3, 0))
        self.assertEqual(snap_offset((0, 201, 200, 250), peer), (0, 5))
        self.assertEqual(snap_offset((0, -100, 200, -11), peer), (0, 5))
        self.assertEqual(snap_offset((340, 0, 500, 90), peer), (0, 0))
        self.assertEqual(snap_offset((307, 450, 500, 510), peer), (0, 0))
        self.assertEqual(snap_offset((324, 5, 500, 90), peer, 1.5), (-15, -5))

    def test_two_views(self):
        host = Mock()
        host.sources = {}
        for i in range(2):
            source = Mock(h=i, views=set(), original=None)
            host.sources[i] = source
            source.image = m.QImage(440, 250, m.QImage.Format_RGB32)
            source.image.fill(0xff22364c)
            v = m.View(host, source)
            self.addCleanup(v.close)
            v.setWindowTitle('镜像 · 右键菜单')
            v.crop = m.QRectF(0,0,440,250)
            v.setGeometry(100+i*446, 120, 440, 282)
            v.sync_toolbar()
            QTest.qWait(120)
        first = next(iter(host.sources[0].views))
        shot = v.grab().toImage()
        for x in (0,shot.width()-1):
            for y in (0,shot.height()-1):
                self.assertEqual(shot.pixelColor(x,y).alpha(),0)
        self.assertEqual(shot.pixelColor(shot.width()//2,1).alpha(),255)
        self.assertEqual(v.map_point(v.target.center()),m.QPointF(220,125))
        self.assertEqual(v.target.top(), v.HEADER)
        if os.getenv('JIECROP_PREVIEW_DIR'):
            shot.save(str(Path(os.environ['JIECROP_PREVIEW_DIR'])/'windows-title.png'))
        left, top, right, bottom = m.gui.GetWindowRect(int(first.winId()))
        gap = round(6*v.devicePixelRatioF())
        def propose():
            rect = wt.RECT(right+gap+4, top+5, right+gap+444, top+287)
            m.user.SendMessageW(wt.HWND(int(v.winId())), 0x216, 0, c.byref(rect))
            return rect.left, rect.top, rect.right-rect.left
        self.assertEqual(propose(), (right+gap, top, 440))
        with patch.object(m.user, 'GetAsyncKeyState', return_value=0x8000):
            self.assertEqual(propose(), (right+gap+4, top+5, 440))
        first.hide()
        self.assertEqual(propose(), (right+gap+4, top+5, 440))
        first.show()
        first.setGeometry(100,100,200,115)
        v.setGeometry(100,221,200,115)
        QTest.qWait(140)
        self.assertFalse(first.return_button.geometry().intersects(v.frameGeometry()))
        buttons = v.findChildren(QToolButton)
        self.assertEqual(len(buttons), 3)
        minimize, maximize, close = v.caption_buttons
        self.assertLess(minimize.x(), maximize.x())
        self.assertLess(maximize.x(), close.x())
        self.assertEqual(close.geometry().right(), v.width()-8)
        maximize.click()
        QTest.qWait(80)
        self.assertTrue(v.isMaximized())
        maximize.click()
        QTest.qWait(80)
        self.assertFalse(v.isMaximized())
        v.resize(120,100)
        QTest.qWait(60)
        self.assertGreaterEqual(minimize.x(), 35)
        self.assertLess(close.geometry().right(), v.width())
        minimize.click()
        QTest.qWait(80)
        self.assertTrue(v.isMinimized())
        close.click()
        self.assertFalse(v.isVisible())


if __name__ == '__main__':
    unittest.main(verbosity=2)
