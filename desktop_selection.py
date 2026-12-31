"""Live on-screen selection. No desktop bitmap is captured or saved."""
import win32gui
from PySide6.QtCore import Qt, QPointF, QRectF, QEvent, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget
from window_edges import continuous_rect, MirrorWindow


def screen_rect(screen):
    g = screen.geometry()
    scale = screen.devicePixelRatio()
    return QRectF(g.x(), g.y(), round(g.width()*scale), round(g.height()*scale))


def local_crop(box, origin, scale, frame):
    """Convert Qt local logical edges to source-relative physical pixel edges."""
    x, y, width, height = frame
    left = max(0, origin[0]+round(box.left()*scale)-x)
    top = max(0, origin[1]+round(box.top()*scale)-y)
    right = min(width, origin[0]+round(box.right()*scale)-x)
    bottom = min(height, origin[1]+round(box.bottom()*scale)-y)
    return QRectF(left, top, max(0, right-left), max(0, bottom-top))


class DesktopSelection(QWidget):
    def __init__(self, hwnd, frame, finished):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setCursor(Qt.CrossCursor)
        self.hwnd, self.frame, self.finished = hwnd, frame, finished
        self.anchor = None
        self.box = QRectF()
        self.result = None
        self.deactivated = QTimer(self)
        self.deactivated.setSingleShot(True)
        self.deactivated.timeout.connect(self.close)
        target = QRectF(*frame)
        def overlap(screen):
            area = screen_rect(screen).intersected(target)
            return area.width()*area.height()
        screen = max(QApplication.screens(), key=overlap)
        if not overlap(screen):
            raise ValueError('原窗口不在可见屏幕内，请先移回桌面。')
        self.setScreen(screen)
        self.setGeometry(screen.geometry())

    def begin(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def origin(self):
        return win32gui.ClientToScreen(int(self.winId()), (0, 0))

    def area(self):
        x,y,w,h = self.frame
        ox,oy = self.origin()
        k = self.devicePixelRatioF()
        return QRectF((x-ox)/k, (y-oy)/k, w/k, h/k).intersected(QRectF(self.rect()))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(6, 12, 22, 110))
        area = self.area()
        p.setCompositionMode(QPainter.CompositionMode_Source)
        # A nonzero alpha keeps mouse input on this overlay, even inside the box.
        p.fillRect(area, QColor(6, 12, 22, 50 if self.anchor is not None else 12))
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        if self.anchor is None:
            p.setPen(QPen(QColor('#5bd3ff'), 2))
            p.drawRect(area.adjusted(1,1,-1,-1))
            hint = '拖动框选实时镜像   ·   Esc 或右键取消'
            width = p.fontMetrics().horizontalAdvance(hint)+32
            label = QRectF((self.width()-width)/2, 22, width, 36)
            p.fillPath(continuous_rect(label, 12), QColor(24,28,36,235))
            p.setPen(Qt.white)
            p.drawText(label, Qt.AlignCenter, hint)
        elif not self.box.isEmpty():
            radius = MirrorWindow.CORNER_RADIUS * max(1, self.box.width()/900, self.box.height()/600)
            path = continuous_rect(self.box, radius)
            p.setCompositionMode(QPainter.CompositionMode_Source)
            p.fillPath(path, QColor(0,0,0,1))
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            p.strokePath(path, QPen(QColor('#49d8ff'), 2))

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self.close()
        elif event.button() == Qt.LeftButton:
            self.anchor = QPointF(event.position())
            self.update()

    def mouseMoveEvent(self, event):
        if self.anchor is not None:
            self.box = QRectF(self.anchor, event.position()).normalized().intersected(self.area())
            self.update()

    def mouseReleaseEvent(self, event):
        if self.anchor is None or event.button() != Qt.LeftButton:
            return
        self.mouseMoveEvent(event)
        self.anchor = None
        if min(self.box.width(), self.box.height()) < 6:
            self.box = QRectF()
            self.update()
            return
        self.result = local_crop(self.box, self.origin(), self.devicePixelRatioF(), self.frame)
        self.close()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.ActivationChange and self.isVisible():
            if self.isActiveWindow():
                self.deactivated.stop()
            elif self.anchor is not None:
                self.deactivated.start(100)

    def closeEvent(self, event):
        done, self.finished = self.finished, None
        if done:
            self.hide()
            done(self.result)
        event.accept()
