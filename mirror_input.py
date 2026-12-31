"""Route pointer events only to the selected window. Windows handles keyboard input."""
import win32gui as gui
from PySide6.QtCore import Qt


# WM_*BUTTONDOWN, UP and DBLCLK are consecutive for each button.
BUTTONS = {
    Qt.LeftButton: (0x201, 1),
    Qt.RightButton: (0x204, 2),
    Qt.MiddleButton: (0x207, 16),
}


def packed(x, y):
    if not (-32768 <= x <= 32767 and -32768 <= y <= 32767):
        raise ValueError('窗口坐标超出鼠标消息范围')
    return (x & 65535) | ((y & 65535) << 16)


def hit_client(root, screen):
    target = root
    while True:
        point = gui.ScreenToClient(target, screen)
        _, _, width, height = gui.GetClientRect(target)
        if not (0 <= point[0] < width and 0 <= point[1] < height):
            raise ValueError('仅支持原窗口的内容区')
        child = gui.ChildWindowFromPointEx(target, point, 7)
        if not child or child == target:
            return target
        target = child


class MirrorInput:
    def __init__(self, source, bounds):
        self.source = source
        self.bounds = bounds
        self.buttons = 0
        self.target = None
        self.hover = None

    def belongs(self, hwnd):
        return bool(hwnd and self.source.valid() and
                    (hwnd == self.source.h or gui.IsChild(self.source.h, hwnd)))

    def leave(self):
        old, self.hover = self.hover, None
        if self.belongs(old):
            try:
                gui.PostMessage(old, 0x2a3, 0, 0)  # WM_MOUSELEAVE
            except gui.error:
                pass

    def cancel(self):
        target, buttons = self.target, self.buttons
        self.target, self.buttons = None, 0
        if buttons and self.belongs(target):
            try:
                gui.PostMessage(target, 0x1f, 0, 0)  # WM_CANCELMODE
                for down, flag in BUTTONS.values():
                    if buttons & flag:
                        gui.PostMessage(target, down+1, 0, packed(-1,-1))
            except gui.error:
                pass
        self.leave()

    def screen_point(self, point):
        s = self.source
        if (not s.valid() or s.paused or s.image is None or gui.IsIconic(s.h)
                or not gui.IsWindowVisible(s.h) or not gui.IsWindowEnabled(s.h)):
            raise ValueError('原窗口不可操作，请先检查原窗口或重新连接')
        x,y,w,h = self.bounds(s.h)
        if abs(w-s.image.width()) > 2 or abs(h-s.image.height()) > 2:
            raise ValueError('画面尺寸不匹配，请在原窗口操作')
        return (x+min(w-1,max(0,round(point.x()))),
                y+min(h-1,max(0,round(point.y()))))

    def dispatch(self, action, event, point):
        screen = self.screen_point(point)
        target = self.target if self.buttons else hit_client(self.source.h, screen)
        if not self.belongs(target) or not gui.IsWindowEnabled(target):
            raise ValueError('原控件已关闭或不可用')
        if target != self.hover:
            self.leave()
            self.hover = target
        modifiers = event.modifiers()
        flags = (4 if modifiers & Qt.ShiftModifier else 0) | (8 if modifiers & Qt.ControlModifier else 0)
        pos = packed(*gui.ScreenToClient(target, screen))
        if action == 'wheel':
            delta = event.angleDelta()
            for message, amount in ((0x20a, delta.y()), (0x20e, delta.x())):
                if amount:
                    gui.PostMessage(target, message, packed(flags | self.buttons, amount), packed(*screen))
            return
        if action == 'move':
            gui.PostMessage(target, 0x200, flags | self.buttons, pos)
            return
        down, flag = BUTTONS[event.button()]
        if action == 'up':
            if not self.buttons & flag:
                return
            remaining = self.buttons & ~flag
            gui.PostMessage(target, down+1, flags | remaining, pos)
            self.buttons = remaining
            if not remaining:
                self.target = None
            return
        gui.PostMessage(target, 0x200, flags | self.buttons, pos)
        self.target = target
        self.buttons |= flag
        gui.PostMessage(target, down+2 if action == 'double' else down, flags | self.buttons, pos)

    def activate_keyboard(self, mirror):
        # Never steal focus from a third window or type into an arbitrary recipient.
        root = self.source.h
        if not self.source.valid() or self.source.paused or gui.IsIconic(root):
            return False
        if gui.GetForegroundWindow() == mirror and gui.IsWindowEnabled(root):
            try:
                gui.SetForegroundWindow(root)
            except gui.error:
                pass
        return gui.GetForegroundWindow() == root
