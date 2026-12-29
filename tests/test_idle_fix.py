import sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import JieMirror as m
from PySide6.QtTest import QTest
from PySide6.QtCore import QRectF
app=m.QApplication([]);app.setQuitOnLastWindowClosed(False)
class Fixture(m.QWidget):
    color='red';clicks=0
    def paintEvent(self,e):
        p=m.QPainter(self);p.fillRect(self.rect(),m.QColor(self.color))
    def mousePressEvent(self,e):
        self.clicks+=1
def wait(cond,secs=6):
    deadline=time.monotonic()+secs
    while not cond():
        QTest.qWait(50)
        assert time.monotonic()<deadline,'timeout'
host=m.Host();f=Fixture();f.setGeometry(100,100,360,240);f.show();QTest.qWait(250)
h=int(f.winId());s=m.Source(h);host.sources[h]=s
v=m.View(host,s)
try:
    wait(lambda:s.image is not None)
    v.crop=QRectF(30,40,100,100);v.resize(200,150);v.interactive=True;v.update();QTest.qWait(200)
    # Reproduce the exact false-positive: last frame was received a long time ago.
    with s.lock:s.arrived=time.monotonic()-120
    s.last=time.monotonic()-120;s.next_retry=0
    s.tick(False)
    assert not s.paused and not s.reconnecting and s.generation==0
    assert '暂无变化' in v.windowTitle()
    QTest.mouseClick(v,m.Qt.LeftButton,pos=v.rect().center())
    wait(lambda:f.clicks==1)
    print('static/idle source remains clickable: PASS',flush=True)
    f.color='green';f.update()
    def colour():
        q=v.grab().toImage();return q.pixelColor(q.rect().center()).name()
    wait(lambda:colour()=='#008000')
    print('visual update after input: PASS',flush=True)
    # An actual capture session failure still blocks input until it recovers.
    s.control.stop()
    with s.lock:s.capture_broken=True
    s.next_retry=0
    s.tick(False)
    assert s.paused
    wait(lambda:s.generation==1 and not s.reconnecting and s.latest is not None and not s.paused)
    QTest.mouseClick(v,m.Qt.LeftButton,pos=v.rect().center())
    wait(lambda:f.clicks==2)
    print('confirmed failure reconnects and clicks recover: PASS',flush=True)
    with s.lock:s.latest=None;s.arrived=time.monotonic()-120
    s.next_retry=0;s.tick(False)
    wait(lambda:s.generation==2 and not s.reconnecting and s.latest is not None and not s.paused)
    print('no-first-frame timeout recovery: PASS',flush=True)
finally:
    v.close();f.close();host.shutdown();QTest.qWait(300)
