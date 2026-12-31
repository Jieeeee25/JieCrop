"""Snap only native title-bar moves. RECT coordinates are physical screen pixels."""
import ctypes as c
from ctypes import wintypes as wt

from PySide6.QtCore import Qt, QRect, QRectF, QPointF, QTimer
from PySide6.QtGui import QPainterPath, QPainter, QColor, QPen
from PySide6.QtWidgets import QWidget, QToolButton

user = c.windll.user32


def snap_offset(rect, neighbors, scale=1.0):
    limit, gap = round(12 * scale), round(6 * scale)
    l, t, r, b = rect
    choices = []
    for x, y, right, bottom in neighbors:
        dx = min((right + gap - l, x - gap - r), key=abs)
        dy = min((bottom + gap - t, y - gap - b), key=abs)
        if abs(dx) <= limit and min(b, bottom) > max(t, y):
            align = min((y - t, bottom - b), key=abs)
            choices.append((abs(dx), dx, align if abs(align) <= limit else 0))
        if abs(dy) <= limit and min(r, right) > max(l, x):
            align = min((x - l, right - r), key=abs)
            choices.append((abs(dy), align if abs(align) <= limit else 0, dy))
    return min(choices)[1:] if choices else (0, 0)


def continuous_rect(rect, radius):
    # Each pair of mirrored cubics starts and ends with zero curvature.
    p = QPainterPath()
    x, y, r, b = rect.left(), rect.top(), rect.right(), rect.bottom()
    d = min(radius * 1.5, rect.width()/2, rect.height()/2)
    p.moveTo(x+d, y)
    for corner, incoming, outgoing in (
            ((r,y), (-d,0), (0,d)), ((r,b), (0,-d), (-d,0)),
            ((x,b), (d,0), (0,-d)), ((x,y), (0,d), (d,0))):
        center, a, z = QPointF(*corner), QPointF(*incoming), QPointF(*outgoing)
        p.lineTo(center+a)
        p.cubicTo(center+a*.57, center+a*.375, center+(a+z)*.1875)
        p.cubicTo(center+z*.375, center+z*.57, center+z)
    p.closeSubpath()
    return p


class WindowButton(QToolButton):
    def __init__(self, parent, kind, label, action):
        super().__init__(parent)
        self.kind = kind
        self.setAutoRaise(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip(label)
        self.setAccessibleName(label)
        self.clicked.connect(action)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.underMouse() or self.isDown():
            fill = QColor('#cf3545') if self.kind == 'close' else QColor('#41454e')
            p.fillPath(continuous_rect(QRectF(self.rect()).adjusted(1,0,-1,0), 7),
                       fill.darker(120) if self.isDown() else fill)
        p.translate(self.width()//2, self.height()//2)
        p.setPen(QPen(QColor('#f1f3f7'), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if self.kind == 'minimize':
            p.drawLine(-6, 0, 6, 0)
        elif self.kind == 'close':
            p.drawLine(-6, -6, 6, 6)
            p.drawLine(-6, 6, 6, -6)
        elif self.window().isMaximized():
            p.drawRoundedRect(QRectF(-6,-3,10,10), 2, 2)
            back = QPainterPath(QPointF(-3,-3))
            back.lineTo(-3,-4)
            back.quadTo(-3,-7,0,-7)
            back.lineTo(4,-7)
            back.quadTo(7,-7,7,-4)
            back.lineTo(7,0)
            back.quadTo(7,3,4,3)
            p.drawPath(back)
        else:
            p.drawRoundedRect(QRectF(-6,-6,12,12), 2.5, 2.5)


class MirrorWindow(QWidget):
    HEADER = 32
    CORNER_RADIUS = 16

    def __init__(self, parent, flags):
        super().__init__(parent, flags | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.peer_timer = QTimer(self)
        self.peer_timer.setSingleShot(True)
        self.peer_timer.timeout.connect(self.update_peer_buttons)
        self.windowTitleChanged.connect(lambda _: self.update())
        self.caption_buttons = (
            WindowButton(self, 'minimize', '最小化', self.showMinimized),
            WindowButton(self, 'maximize', '最大化或还原', self.toggle_size),
            WindowButton(self, 'close', '关闭', self.close),
        )

    def resizeEvent(self, event):
        # Keep a drag handle even on the narrowest crop.
        width = min(42, (self.width()-42)//3)
        for i, button in enumerate(self.caption_buttons):
            button.setGeometry(self.width()-7-(3-i)*width, 4, width, self.HEADER-8)
            button.update()
        super().resizeEvent(event)

    def neighbors(self):
        for source in self.host.sources.values():
            for view in source.views:
                if view is not self and view.crop and view.isVisible() and not view.isMinimized():
                    yield view

    def button_fits(self, right, top, width, height):
        box = QRect(right-width, top, width, height)
        return not any(box.intersects(view.frameGeometry()) for view in self.neighbors())

    def update_peer_buttons(self):
        for view in self.neighbors():
            view.position_toolbar()

    def toggle_size(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def paint_frame(self, p):
        p.setRenderHint(QPainter.Antialiasing)
        radius = 0 if self.isMaximized() else self.CORNER_RADIUS
        path = continuous_rect(QRectF(self.rect()).adjusted(.5,.5,-.5,-.5), radius)
        p.fillPath(path, QColor('#21232a'))
        p.setPen(QPen(QColor(255,255,255,70), 1))
        p.drawPath(path)
        p.setClipPath(path)
        left = 14
        room = self.caption_buttons[0].x() - left - 6
        if room >= 42:
            font = p.font()
            font.setPixelSize(13)
            p.setFont(font)
            text = p.fontMetrics().elidedText(self.windowTitle(), Qt.ElideRight, room)
            p.setPen(QColor('#e3e5eb'))
            p.drawText(QRectF(left,0,room,self.HEADER), Qt.AlignLeft | Qt.AlignVCenter, text)
        p.fillRect(0, self.HEADER, self.width(), self.height()-self.HEADER, QColor('#16202c'))

    def crop_scale(self, width, height):
        return min(1/self.devicePixelRatioF(), 900/width, 600/height)

    def paint_selection(self, painter, box, preview_scale):
        if box.isEmpty() or preview_scale <= 0:
            return
        output_scale = self.crop_scale(box.width()/preview_scale, box.height()/preview_scale)
        radius = self.CORNER_RADIUS * preview_scale / output_scale
        path = continuous_rect(box, radius)
        painter.fillPath(path, QColor(43, 170, 244, 60))
        painter.strokePath(path, QPen(QColor('#49d8ff'), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))

    def resize_edges(self, pos):
        edges = Qt.Edge(0)
        if self.isMaximized():
            return edges
        if pos.x() < 5: edges |= Qt.LeftEdge
        if pos.x() >= self.width()-5: edges |= Qt.RightEdge
        if pos.y() < 5: edges |= Qt.TopEdge
        if pos.y() >= self.height()-5: edges |= Qt.BottomEdge
        return edges

    def frame_press(self, e):
        if e.button() != Qt.LeftButton:
            return False
        edges = self.resize_edges(e.position())
        if edges:
            self.windowHandle().startSystemResize(edges)
            return True
        if e.position().y() < self.HEADER:
            self.windowHandle().startSystemMove()
            return True
        return False

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton and event.position().y() < self.HEADER:
            self.toggle_size()
        else:
            super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event):
        edges = self.resize_edges(event.position())
        if not edges:
            self.unsetCursor()
        elif edges in (Qt.LeftEdge, Qt.RightEdge):
            self.setCursor(Qt.SizeHorCursor)
        elif edges in (Qt.TopEdge, Qt.BottomEdge):
            self.setCursor(Qt.SizeVerCursor)
        elif edges in (Qt.TopEdge | Qt.LeftEdge, Qt.BottomEdge | Qt.RightEdge):
            self.setCursor(Qt.SizeFDiagCursor)
        else:
            self.setCursor(Qt.SizeBDiagCursor)

    def nativeEvent(self, kind, message):
        msg = wt.MSG.from_address(int(message))
        if (msg.message == 0x0216 and msg.lParam and getattr(self, 'crop', None)
                and not self.isMaximized() and not user.GetAsyncKeyState(0x10) & 0x8000):
            proposed = wt.RECT.from_address(msg.lParam)
            peers = []
            for view in self.neighbors():
                frame = wt.RECT()
                if not view.isMaximized() and user.GetWindowRect(wt.HWND(int(view.winId())), c.byref(frame)):
                    peers.append((frame.left, frame.top, frame.right, frame.bottom))
            dx, dy = snap_offset((proposed.left, proposed.top, proposed.right, proposed.bottom),
                                 peers, self.devicePixelRatioF())
            if dx or dy:
                proposed.left += dx
                proposed.right += dx
                proposed.top += dy
                proposed.bottom += dy
                return True, 1
        return super().nativeEvent(kind, message)
