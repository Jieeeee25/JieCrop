import sys,os,unittest
from pathlib import Path
from unittest.mock import Mock, patch
sys.path.insert(0,os.environ.get('JIECROP_TEST_ROOT',str(Path(__file__).resolve().parents[1])))
import JieMirror as m
from PySide6.QtTest import QTest
from PySide6.QtCore import QPoint, QPointF, QEvent
from PySide6.QtGui import QEnterEvent,QFontDatabase
app=m.QApplication.instance() or m.QApplication([])
app.setQuitOnLastWindowClosed(False)
if not QFontDatabase.families():
    for name in ('msyh.ttc','msyhbd.ttc','segoeui.ttf'):
        font=Path(os.environ['WINDIR'])/'Fonts'/name
        if font.exists():QFontDatabase.addApplicationFont(str(font))
def enter(b):app.sendEvent(b,QEnterEvent(QPointF(20,20),QPointF(20,20),QPointF(100,100)))
def leave(b):app.sendEvent(b,QEvent(QEvent.Leave))
class MorphTests(unittest.TestCase):
    def make_view(self,w=480,h=300):
        host=Mock();host.sources={}
        s=Mock();s.views=set();s.h=123;s.original=(1,);s.valid.return_value=True
        s.image=m.QImage(800,500,m.QImage.Format_RGB32);s.image.fill(0xff243349)
        v=m.View(host,s);v.resize(500,320);v.move(80,100);QTest.qWait(40)
        self.assertFalse(v.return_button.isVisible())
        a=v.target.topLeft().toPoint()+QPoint(20,20);b=a+QPoint(250,130)
        QTest.mousePress(v,m.Qt.LeftButton,pos=a);QTest.mouseMove(v,b);QTest.mouseRelease(v,m.Qt.LeftButton,pos=b);QTest.qWait(30)
        self.assertTrue(v.crop);v.resize(w,h);QTest.qWait(30)
        return v,host,s
    def test_real_three_second_cycle_and_click_during_morph(self):
        v,host,s=self.make_view()
        try:
            b=v.return_button
            self.assertEqual(b.DELAY_MS,3000);self.assertEqual(b.HOVER_DELAY_MS,500);self.assertEqual(b.ANIMATION_MS,380)
            self.assertTrue(b.isVisible());self.assertEqual(b.width(),156)
            right=b.geometry().right()
            self.assertEqual(b.height(),44)
            if os.getenv('JIECROP_PREVIEW_DIR'):b.grab().save(str(Path(os.environ['JIECROP_PREVIEW_DIR'])/'expanded.png'))
            leave(b);QTest.qWait(2800);self.assertEqual(b.width(),156)
            QTest.qWait(320);self.assertGreater(b.width(),44);self.assertLess(b.width(),156)
            self.assertEqual(b.geometry().right(),right)
            self.assertEqual(b.height(),44)
            with patch.object(v,'forward') as forward:
                QTest.mouseClick(b,m.Qt.LeftButton,pos=QPoint(b.width()-22,22))
                host.focus.assert_called_once_with(s);forward.assert_not_called()
            leave(b);QTest.qWait(450);self.assertEqual(b.width(),44)
            self.assertEqual(b.geometry().right(),right)
            if os.getenv('JIECROP_PREVIEW_DIR'):b.grab().save(str(Path(os.environ['JIECROP_PREVIEW_DIR'])/'collapsed.png'))
            enter(b);QTest.qWait(200);leave(b);self.assertFalse(b.expand_timer.isActive())
            QTest.qWait(100);self.assertEqual(b.width(),44)
            enter(b);QTest.qWait(390);self.assertEqual(b.width(),44)
            QTest.qWait(560);self.assertEqual(b.width(),156)
            self.assertEqual(b.geometry().right(),right)
            self.assertEqual(b.height(),44)
            leave(b);QTest.qWait(2800);self.assertEqual(b.width(),156)
            QTest.qWait(650);self.assertEqual(b.width(),44)
            self.assertEqual(b.geometry().right(),right)
            QTest.mouseClick(b,m.Qt.LeftButton)
            self.assertEqual(host.focus.call_count,2)
        finally:v.close();QTest.qWait(30)
    def test_normal_inside_small_outside_and_follow(self):
        v,host,s=self.make_view()
        try:
            b=v.return_button
            local=v.mapFromGlobal(b.geometry().topLeft())
            self.assertGreaterEqual(local.x(),0);self.assertGreaterEqual(local.y(),0)
            self.assertLessEqual(local.x()+b.width(),v.width());self.assertLessEqual(local.y()+b.height(),v.height())
            v.resize(180,100);QTest.qWait(50)
            self.assertGreater(b.geometry().top(),v.frameGeometry().bottom())
            initial=b.pos();v.move(v.x()+25,v.y()+20);QTest.qWait(30)
            self.assertEqual(b.pos()-initial,QPoint(25,20))
            v.hide();QTest.qWait(30);self.assertFalse(b.isVisible())
            v.show();QTest.qWait(30);self.assertTrue(b.isVisible())
            v.showMinimized();QTest.qWait(30);self.assertFalse(b.isVisible())
        finally:v.close();QTest.qWait(30)
    def test_corner_fallback_reserves_bottom_stripe(self):
        v,host,s=self.make_view(180,120)
        try:
            avail=v.screen().availableGeometry()
            v.move(avail.right()-v.width()-5,avail.bottom()-v.height()-5);QTest.qWait(50)
            b=v.return_button;self.assertTrue(v._toolbar_inset)
            self.assertTrue(avail.contains(b.geometry()))
            self.assertLessEqual(v.target.bottom(),v.height()-v.TOOLBAR_HEIGHT+1)
            self.assertGreaterEqual(v.mapFromGlobal(b.geometry().topLeft()).y(),v.height()-v.TOOLBAR_HEIGHT)
        finally:v.close();QTest.qWait(30)
    def test_bidirectional_button_uses_actual_parked_state(self):
        v,host,s=self.make_view()
        try:
            b=v.return_button
            self.assertEqual(b.text(),'返回原窗口')
            host.focus.side_effect=lambda source:setattr(source,'original',None)
            QTest.mouseClick(b,m.Qt.LeftButton);host.focus.assert_called_once_with(s)
            self.assertIsNone(s.original);self.assertEqual(b.text(),'移至虚拟屏')
            if os.getenv('JIECROP_PREVIEW_DIR'):b.grab().save(str(Path(os.environ['JIECROP_PREVIEW_DIR'])/'move-to-virtual.png'))
            s.park.side_effect=lambda:(setattr(s,'original',(1,)) or True)
            with patch.object(m,'virtual_work',return_value=(0,0,1000,1000)):
                QTest.mouseClick(b,m.Qt.LeftButton)
            s.park.assert_called_once_with()
            self.assertTrue(s.original);self.assertEqual(b.text(),'返回原窗口')
            # Timer-driven parking and return also update the visible state.
            s.original=None;v.sync_return_state();self.assertEqual(b.text(),'移至虚拟屏')
            s.original=(1,);v.sync_return_state();self.assertEqual(b.text(),'返回原窗口')
        finally:v.close();QTest.qWait(30)
    def test_focus_restores_and_activates(self):
        host=Mock();s=Mock();s.h=999;s.valid.return_value=True;calls=[]
        s.bring_back.side_effect=lambda:calls.append('restore')
        s.auto_park.reset.side_effect=lambda:calls.append('reset')
        with patch.object(m.gui,'IsIconic',return_value=True),patch.object(m.gui,'ShowWindow',side_effect=lambda *x:calls.append('unminimize')),patch.object(m.gui,'SetForegroundWindow',side_effect=lambda *x:calls.append('activate')):
            m.Host.focus(host,s)
        self.assertEqual(calls,['restore','reset','unminimize','activate']);host.notify.assert_not_called()
if __name__=='__main__':unittest.main(verbosity=2)