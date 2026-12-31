import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.getenv('JIECROP_TEST_ROOT', str(Path(__file__).resolve().parents[1])))
import JieMirror as m
from desktop_selection import local_crop
from PySide6.QtTest import QTest

app = m.QApplication.instance() or m.QApplication([])
app.setQuitOnLastWindowClosed(False)


class Fixture(m.QWidget):
    color = 'red'

    def paintEvent(self, event):
        p = m.QPainter(self)
        p.fillRect(self.rect(), m.QColor(self.color))
        p.fillRect(250,0,250,300,m.QColor('blue'))


class DesktopTests(unittest.TestCase):
    def test_dpi_and_clipping(self):
        result = local_crop(m.QRectF(0,100,400,200), (-1920,0), 1.25, (-1820,100,800,180))
        self.assertEqual(result, m.QRectF(0,25,400,155))

    def test_direct(self):
        host = m.Host()
        # Deliver the Windows hotkey message without reserving the user's keys.
        host.hotkeys = unittest.mock.Mock(current_id=1)
        host.keep.setChecked(False)
        self.addCleanup(host.shutdown)
        f = Fixture()
        self.addCleanup(f.close)
        f.setGeometry(160,180,500,300)
        f.show()
        QTest.qWait(200)
        h = int(f.winId())

        def begin():
            # Restrict capture to this test's own window.
            with patch.object(m.gui, 'GetForegroundWindow', return_value=h), patch.object(m,'os',wraps=os) as os_test:
                os_test.getpid.return_value = -1
                m.gui.SendMessage(int(host.winId()), 0x312, 1, 0x4a0003)
            QTest.qWait(80)
            self.assertIsNotNone(host.selection)
            return host.selection

        overlay = begin()
        QTest.keyClick(overlay,m.Qt.Key_Escape)
        self.assertIsNone(host.selection)
        self.assertFalse(host.sources)
        overlay = begin()
        QTest.mouseClick(overlay,m.Qt.RightButton,pos=m.QPoint(100,115))
        self.assertFalse(host.sources)
        overlay = begin()
        self.assertFalse(host.sources)
        a = overlay.mapFromGlobal(f.mapToGlobal(m.QPoint(40,55)))
        b = a + m.QPoint(160,100)
        QTest.mousePress(overlay,m.Qt.LeftButton,pos=b)
        QTest.mouseMove(overlay,a)
        self.assertFalse(host.sources)
        QTest.mouseRelease(overlay,m.Qt.LeftButton,pos=a)
        self.assertIsNone(host.selection)
        source = host.sources[h]
        v, = source.views
        self.assertIsNotNone(v.crop)
        self.assertEqual(v.crop.width(),round(160*overlay.devicePixelRatioF()))
        self.assertEqual(v.crop.height(),round(100*overlay.devicePixelRatioF()))

        def check_color(expected):
            for _ in range(40):
                QTest.qWait(80)
                shot = v.grab().toImage()
                if shot.pixelColor(shot.rect().center()).name() == expected:
                    return
            self.fail('mirror did not receive '+expected)

        check_color('#ff0000')
        f.color = 'green'
        f.update()
        check_color('#008000')
        overlay = begin()
        a = overlay.mapFromGlobal(f.mapToGlobal(m.QPoint(285,65)))
        b = a + m.QPoint(140,110)
        QTest.mousePress(overlay,m.Qt.LeftButton,pos=a)
        QTest.mouseRelease(overlay,m.Qt.LeftButton,pos=b)
        self.assertEqual(len(source.views), 2)
        other, = source.views-{v}
        QTest.qWait(160)
        image = other.grab().toImage()
        self.assertEqual(image.pixelColor(image.rect().center()).name(), '#0000ff')
        other.close()
        overlay = begin()
        QTest.mousePress(overlay,m.Qt.LeftButton,pos=a)
        f.move(f.x()+15,f.y())
        with patch.object(host,'notify') as notify:
            QTest.mouseRelease(overlay,m.Qt.LeftButton,pos=b)
            notify.assert_called_once()
        self.assertEqual(len(source.views),1)
        v.close()
        self.assertFalse(host.sources)


if __name__ == '__main__':
    unittest.main(verbosity=2)
