import os
from contextlib import ExitStack
import sys
import subprocess
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, os.environ.get('JIECROP_TEST_ROOT', str(Path(__file__).resolve().parents[1])))
import JieMirror as m
from PySide6.QtWidgets import QLineEdit
from PySide6.QtTest import QTest
from PySide6.QtGui import QWheelEvent
from PySide6.QtCore import QPoint, Qt, QRectF
from mirror_input import packed

app = m.QApplication.instance() or m.QApplication([])
app.setQuitOnLastWindowClosed(False)


class Fixture(m.QWidget):
    def __init__(self):
        super().__init__()
        self.events = []
        self.first = QLineEdit(self)
        self.second = QLineEdit(self)
        self.first.setGeometry(15,10,240,32)
        self.second.setGeometry(15,52,240,32)
        self.setMouseTracking(True)

    def mousePressEvent(self, e):
        self.events.append(('press', e.button()))

    def mouseDoubleClickEvent(self, e):
        self.events.append(('double', e.button()))

    def mouseMoveEvent(self, e):
        self.events.append(('move', e.position().toPoint()))

    def mouseReleaseEvent(self, e):
        self.events.append(('up', e.button()))

    def wheelEvent(self, e):
        self.events.append(('wheel', e.angleDelta()))


class InputTests(unittest.TestCase):
    def setUp(self):
        f = self.fixture = Fixture()
        f.setGeometry(100,100,400,260)
        f.show()
        self.addCleanup(f.close)
        QTest.qWait(100)
        h = int(f.winId())
        x,y,w,height = m.bounds(h)
        a,b = m.gui.ClientToScreen(h,(0,0))
        image = m.QImage(w,height,m.QImage.Format_RGB32)
        image.fill(0xff243349)
        s = self.source = Mock(h=h, image=image, views=set(), paused=False, arrived=0, trace=None)
        s.valid.return_value = True
        self.host = Mock(sources={h:s})
        v = self.view = m.View(self.host,s,QRectF(a-x,b-y,400,260))
        self.addCleanup(v.close)
        v.move(600,120)
        v.resize(600,390+v.HEADER)
        v.interactive = True
        v.activateWindow()
        QTest.qWait(150)

    def point(self,x,y):
        return QPoint(round(1.5*x),self.view.HEADER+round(1.5*y))

    def test_pointer(self):
        f,v = self.fixture,self.view
        a,b = self.point(70,120),self.point(180,175)
        for button in (Qt.RightButton,Qt.MiddleButton):
            QTest.mouseClick(v,button,pos=a)
            QTest.qWait(60)
            self.assertIn(('press',button),f.events)
            self.assertIn(('up',button),f.events)
        QTest.mouseClick(v,Qt.LeftButton,pos=a)
        QTest.qWait(50)
        QTest.mouseDClick(v,Qt.LeftButton,pos=a)
        QTest.mouseRelease(v,Qt.LeftButton,pos=a)
        QTest.qWait(80)
        self.assertIn(('double',Qt.LeftButton),f.events)
        QTest.mousePress(v,Qt.LeftButton,Qt.ControlModifier,pos=a)
        QTest.mouseMove(v,b)
        QTest.qWait(60)
        self.assertEqual(v.pointer.buttons,1)
        self.assertIn(('move',QPoint(180,175)),f.events)
        QTest.mouseRelease(v,Qt.LeftButton,pos=b)
        QTest.qWait(60)
        self.assertEqual(v.pointer.buttons,0)
        v.wheelEvent(QWheelEvent(a,v.mapToGlobal(a),QPoint(),QPoint(0,-120),
                                 Qt.NoButton,Qt.NoModifier,Qt.NoScrollPhase,False))
        QTest.qWait(80)
        self.assertIn(('wheel',QPoint(0,-120)),f.events)

    def test_focus_and_edit(self):
        f,v = self.fixture,self.view
        with ExitStack() as context:
            if m.gui.GetForegroundWindow() != int(v.winId()):
                # Background CI cannot claim the user's desktop. Keep this test
                # on our Qt test thread and report the narrower scope explicitly.
                print('Testing thread-local activation; OS foreground not granted')
                m.gui.SetActiveWindow(int(v.winId()))
                context.enter_context(patch.object(m.gui,'GetForegroundWindow',m.gui.GetActiveWindow))
                context.enter_context(patch.object(m.gui,'SetForegroundWindow',m.gui.SetActiveWindow))
            self.assertEqual(m.gui.GetForegroundWindow(),int(v.winId()))
            QTest.mouseClick(v,Qt.LeftButton,pos=self.point(60,65))
            QTest.qWait(160)
            self.assertEqual(m.gui.GetForegroundWindow(),int(f.winId()))
        self.assertIs(app.focusWidget(),f.second)
        # Send test keystrokes only to the fixture's verified focus widget.
        QTest.keyClicks(app.focusWidget(),'sample')
        QTest.keyClick(app.focusWidget(),Qt.Key_A,Qt.ControlModifier)
        self.assertEqual(f.second.selectedText(),'sample')
        QTest.keyClicks(app.focusWidget(),'ok')
        self.assertEqual(f.second.text(),'ok')
        self.assertEqual(f.first.text(),'')

    def test_guards(self):
        v = self.view
        with patch.object(m.gui,'PostMessage') as post, patch.object(m.gui,'SetForegroundWindow') as focus:
            self.source.paused=True
            QTest.mouseClick(v,Qt.LeftButton,pos=self.point(60,65))
            self.source.paused=False
            with patch.object(m.gui,'GetForegroundWindow',return_value=0):
                self.assertFalse(v.pointer.activate_keyboard(int(v.winId())))
            v.set_interactive(False)
            QTest.mouseClick(v,Qt.LeftButton,pos=self.point(60,65))
            post.assert_not_called()
            focus.assert_not_called()

    def test_native_child_other_process(self):
        # A standard Windows checkbox in a separate, disposable process.
        script = """
import win32gui as g, win32con as k, ctypes, os, time
ctypes.windll.user32.SetProcessDpiAwarenessContext(-4)
root = g.CreateWindowEx(0,'Static','JieCrop test',k.WS_OVERLAPPEDWINDOW,
                        120,120,400,240,0,0,0,None)
child = g.CreateWindowEx(0,'Button','Checkbox',
                         k.WS_VISIBLE | k.WS_CHILD | k.BS_AUTOCHECKBOX,
                         30,35,200,42,root,1,0,None)
g.ShowWindow(root,k.SW_SHOWNOACTIVATE)
print(os.getpid(),root,child,flush=True)
deadline = time.monotonic()+5
while g.IsWindow(root) and time.monotonic()<deadline:
    g.PumpWaitingMessages()
    time.sleep(.005)
"""
        with subprocess.Popen([sys.executable,'-c',script],stdout=subprocess.PIPE,
                              text=True,creationflags=subprocess.CREATE_NO_WINDOW) as proc:
            try:
                # On Windows the venv's python.exe may launch a separate interpreter.
                owner,root,child = map(int,proc.stdout.readline().split())
                self.assertEqual(m.pid(root),owner)
                self.assertEqual(m.pid(child),owner)
                self.assertNotEqual(owner,os.getpid())
                x,y,w,height = m.bounds(root)
                a,b = m.gui.ClientToScreen(root,(0,0))
                s,v = self.source,self.view
                s.h = root
                s.image = m.QImage(w,height,m.QImage.Format_RGB32)
                s.image.fill(0xff22364c)
                v.crop = QRectF(a-x,b-y,300,150)
                v.resize(450,225+v.HEADER)
                QTest.qWait(120)
                self.assertEqual(m.gui.SendMessage(child,0xf0,0,0),0)
                QTest.mouseClick(v,Qt.LeftButton,pos=self.point(42,55))
                QTest.qWait(200)
                self.assertEqual(m.gui.SendMessage(child,0xf0,0,0),1)
            finally:
                if 'root' in locals() and m.gui.IsWindow(root) and m.pid(root)==owner:
                    m.gui.PostMessage(root,0x10,0,0)

    def test_drag_cancel(self):
        v = self.view
        with patch.object(m.gui,'PostMessage') as post:
            QTest.mousePress(v,Qt.LeftButton,Qt.ShiftModifier,pos=self.point(60,140))
            self.assertEqual(post.call_args.args[2],5)
            v.set_interactive(False)
            self.assertEqual(v.pointer.buttons,0)
            post.assert_any_call(self.source.h,0x202,0,packed(-1,-1))


if __name__ == '__main__':
    unittest.main(verbosity=2)
