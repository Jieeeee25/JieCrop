import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from JieMirror import QApplication, QWidget, Host, Source, View, QPainter, QColor, Qt, gui, user, wt, time, bounds
import sys
from PySide6.QtTest import QTest
from PySide6.QtCore import QPoint


class Fixture(QWidget):
    color = 'red'
    click = None
    wheel = None

    def wheelEvent(self, event):
        self.wheel = event.angleDelta().y()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self.color))
        p.fillRect(200, 0, 200, 240, QColor('blue'))
        if self.width() > 1000:
            p.fillRect(self.width()-520, self.height()-270, 40, 40, QColor('cyan'))

    def mousePressEvent(self, event):
        self.click = event.position()


def wait(condition):
    end = time.monotonic()+4
    while not condition():
        QTest.qWait(50)
        assert time.monotonic() < end, 'timeout'


def crop(view, x):
    wait(lambda: view.target.width() > 0)
    center = view.target.center().toPoint()+QPoint(round(x*view.target.width()), 0)
    QTest.mousePress(view, Qt.LeftButton, pos=center-QPoint(55, 35))
    QTest.mouseRelease(view, Qt.LeftButton, pos=center+QPoint(55, 35))
    assert view.crop


def color(v):
    return v.grab().toImage().pixelColor(v.grab().toImage().rect().center()).name()


def multiple_windows(host, work):
    fixtures = []
    try:
        for i in range(2):
            window = Fixture()
            window.resize(400, 240)
            window.move(80 + i*460, 100)
            window.show()
            QTest.qWait(180)
            handle = int(window.winId())
            host.sources[handle] = source = Source(handle)
            view = View(host, source)
            fixtures.append((window, source, view))
            crop(view, -.24)
        (first, one, a), (second, two, b) = fixtures
        first.activateWindow()
        QTest.qWait(200)
        first.showMinimized()
        wait(lambda: one.original and not gui.IsIconic(one.h))
        second.activateWindow()
        QTest.qWait(300)
        second.showMinimized()
        QTest.qWait(500)
        print('after second minimize', bounds(one.h), bounds(two.h))
        # Exercise the focus handoff even if Windows picked a different window.
        first.activateWindow()
        wait(lambda: gui.GetForegroundWindow() == one.h)
        QTest.qWait(350)
        print('after focus handoff', bounds(one.h), bounds(two.h))
        for window, source, view in fixtures:
            assert source.original and bounds(source.h)[0] >= work[0]
        first.color, second.color = 'green', 'yellow'
        first.update()
        second.update()
        wait(lambda: color(a) == '#008000' and color(b) == '#ffff00')
        host.focus(two)
        QTest.qWait(300)
        assert bounds(two.h)[0] < work[0] <= bounds(one.h)[0]
        b.close()
        assert one.original and bounds(one.h)[0] >= work[0]
        a.close()
        assert bounds(one.h)[0] < work[0]
        print('multi-window OK')
    finally:
        for window, source, view in fixtures:
            if source.views:
                view.close()
            window.close()


app = QApplication([])
app.setQuitOnLastWindowClosed(False)
host = Host()
f = Fixture()
f.resize(400, 240)
f.move(100, 100)
f.show()
QTest.qWait(300)
h = int(f.winId())
try:
    from JieMirror import virtual_work, virtual_adapter
    work = virtual_work()
    print('virtual desktop', work)
    if work and '--geometry' not in sys.argv:
        multiple_windows(host, work)
    original = gui.GetWindowRect(h)
    print('test hotkey', user.RegisterHotKey(wt.HWND(int(host.winId())), 1, 0x4003, ord('J')))
    host.sources[h] = s = Source(h)
    a = View(host, s)
    crop(a, -.24)
    from unittest.mock import patch
    with patch.object(gui, 'GetForegroundWindow', return_value=int(a.winId())):
        gui.PostMessage(int(host.winId()), 0x312, 1, 0x4a0003)
        wait(lambda: len(s.views) == 2)
    b = next(iter(s.views-{a}))
    crop(b, .24)
    print(bounds(h), s.image.size(), color(a), color(b))
    assert color(a) == '#ff0000' and color(b) == '#0000ff'
    cover = QWidget()
    cover.setGeometry(40, 40, 560, 420)
    cover.show()
    QTest.qWait(300)
    f.color = 'green'
    f.update()
    wait(lambda: color(a) == '#008000')
    print('covered OK')
    host.keep.setChecked(False)
    f.showMinimized()
    QTest.qWait(400)
    assert gui.IsIconic(h)
    host.keep.setChecked(True)
    if not work and virtual_adapter():
        QTest.qWait(400)
        assert gui.IsIconic(h)
        f.showNormal()
    wait(lambda: not gui.IsIconic(h))
    QTest.qWait(400)
    f.color = 'yellow'
    f.update()
    wait(lambda: color(a) == '#ffff00')
    print('restore OK', bounds(h), s.image.size())
    if work:
        x,y,r,bottom = gui.GetWindowRect(h)
        assert work[0] <= x < r <= work[2] and work[1] <= y < bottom <= work[3]
        assert all(gui.GetWindowRect(int(v.winId()))[2] <= work[0] for v in s.views)
        assert color(b) == '#0000ff'
        print('separate screens OK')
    a.interactive = True
    QTest.mouseClick(a, Qt.LeftButton, pos=a.rect().center())
    wait(lambda: f.click is not None)
    print('click', f.click)
    assert 94 < f.click.x() < 112
    from PySide6.QtGui import QWheelEvent
    center = a.rect().center()
    a.wheelEvent(QWheelEvent(center, a.mapToGlobal(center), QPoint(), QPoint(0, -120),
                             Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
    wait(lambda: f.wheel == -120)
    print('wheel OK')
    if work:
        s.bring_back()
        QTest.qWait(300)
        assert gui.GetWindowRect(h) == original
        cover.activateWindow()
        QTest.qWait(200)
        assert s.park()
        QTest.qWait(300)
        f.color = 'magenta'
        f.update()
        wait(lambda: color(a) == '#ff00ff')
        assert gui.GetWindowRect(h)[0] >= work[0]
    a.close()
    assert len(s.views) == 1 and color(b) == '#0000ff'
    b.close()
    assert not host.sources and f.isVisible()
    assert gui.GetWindowRect(h) == original
    if work:
        f.showMaximized()
        QTest.qWait(400)
        host.sources[h] = s = Source(h)
        v = View(host, s)
        wait(lambda: v.target.width() > 0)
        center = v.target.bottomRight().toPoint()-QPoint(
            round(500*v.target.width()/s.image.width()),
            round(250*v.target.height()/s.image.height()))
        QTest.mousePress(v, Qt.LeftButton, pos=center-QPoint(36, 24))
        QTest.mouseRelease(v, Qt.LeftButton, pos=center+QPoint(36, 24))
        QTest.qWait(200)
        before = v.grab().toImage()
        assert color(v) == '#00ffff'
        print('before', f.size(), s.image.size(), v.crop)
        f.showMinimized()
        QTest.qWait(900)
        print('maximized transfer', bounds(h), s.original)
        assert s.original and bounds(h)[0] >= work[0]
        print('parked', f.size(), s.image.size(), v.crop, color(v))
        assert color(v) == '#00ffff'
        assert before == v.grab().toImage()
        s.bring_back()
        QTest.qWait(500)
        assert bounds(h)[0] < work[0]
        assert before == v.grab().toImage()
        print('pixel match on both screens and after return')
        v.close()
        QTest.qWait(400)
        print('returned', bounds(h), gui.GetWindowPlacement(h))
        assert gui.GetWindowPlacement(h)[1] == 3 and bounds(h)[0] < work[0]
    print('PASS')
finally:
    host.shutdown()
    f.close()
