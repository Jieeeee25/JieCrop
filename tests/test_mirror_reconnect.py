import sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import JieMirror as m
from PySide6.QtTest import QTest
from PySide6.QtCore import QRectF
app=m.QApplication([]); app.setQuitOnLastWindowClosed(False)
class Fixture(m.QWidget):
    color='red'
    def paintEvent(self,e):
        p=m.QPainter(self);p.fillRect(self.rect(),m.QColor(self.color))
def wait(check,secs=6):
    end=time.monotonic()+secs
    while not check():
        QTest.qWait(50)
        assert time.monotonic()<end,'timeout'
host=m.Host(); f=Fixture(); f.setGeometry(100,100,360,240);f.show();QTest.qWait(250)
h=int(f.winId());s=m.Source(h);host.sources[h]=s
a=m.View(host,s);b=m.View(host,s)
try:
    wait(lambda: s.image is not None)
    a.crop=QRectF(30,40,100,100);b.crop=QRectF(150,40,100,100)
    a.resize(200,150);b.resize(200,150);a.update();b.update()
    def color(v):
        q=v.grab().toImage();return q.pixelColor(q.rect().center()).name()
    wait(lambda:color(a)=='#ff0000' and color(b)=='#ff0000')
    placement=m.gui.GetWindowPlacement(h)
    crops=[QRectF(v.crop) for v in (a,b)]
    assert s.reconnect()
    wait(lambda:not s.reconnecting and s.control is not None and s.generation==1)
    f.color='green';f.update()
    wait(lambda:color(a)=='#008000' and color(b)=='#008000')
    assert [v.crop for v in (a,b)]==crops and m.gui.GetWindowPlacement(h)==placement
    print('manual reconnect, shared views and geometry: PASS',flush=True)
    # Force an observed session loss, with no change to window/desktop.
    old=s.control
    old.stop()
    s.next_retry=0
    with s.lock:s.capture_broken=True
    wait(lambda:s.generation==2 and not s.reconnecting and s.control is not None)
    f.color='blue';f.update()
    wait(lambda:color(a)=='#0000ff' and color(b)=='#0000ff')
    assert [v.crop for v in (a,b)]==crops and m.gui.GetWindowPlacement(h)==placement
    print('automatic capture recovery: PASS',flush=True)
    # Test idle timeout branch (same window, no new frame assumed).
    with s.lock:s.latest=None;s.arrived=time.monotonic()-16
    s.next_retry=0
    s.tick(False)
    wait(lambda:s.generation==3 and not s.reconnecting and s.control is not None)
    f.color='yellow';f.update()
    wait(lambda:color(a)=='#ffff00' and color(b)=='#ffff00')
    print('stale-frame recovery: PASS',flush=True)
finally:
    a.close();b.close();f.close();host.shutdown();QTest.qWait(300)
