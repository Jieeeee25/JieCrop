import ctypes as c
from ctypes import wintypes as wt
import os
from pathlib import Path
import sys
import time
import threading
import weakref
from parking_layout import park_layout, valid_layout
from window_edges import MirrorWindow
from desktop_selection import DesktopSelection
from mirror_input import MirrorInput, BUTTONS
_PARKED = weakref.WeakSet()
from auto_park import AutoParkDelay
from mirror_diagnostics import DIAG, CaptureTrace, DiagnosticLog
import json
import display_profile

sys.path.insert(0, str(Path(__file__).parent / 'wgc-diagnostic' / 'lib'))
user = c.windll.user32
from mirror_settings import (load_settings, save_settings, normalize_settings,
                             normalize_hotkey, parse_hotkey_text, hotkey_label,
                             HotkeyRegistration)
APP_ROOT = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).parent
SETTINGS_PATH = APP_ROOT/'settings.json'
CONFIG = load_settings(SETTINGS_PATH)
try:
    import numpy as np
    import win32gui as gui
    import win32api
    import win32process
    from windows_capture import WindowsCapture
    from PySide6.QtCore import Qt, QTimer, QRectF, QPoint, QPointF, QEvent, QVariantAnimation, QEasingCurve, QAbstractAnimation
    from PySide6.QtGui import QImage, QPainter, QColor, QPen, QPainterPath, QLinearGradient, QFont, QKeySequence
    from PySide6.QtWidgets import QApplication, QWidget, QMenu, QSystemTrayIcon, QStyle, QMessageBox, QAbstractButton, QDialog, QVBoxLayout, QFormLayout, QComboBox, QDoubleSpinBox, QKeySequenceEdit, QDialogButtonBox, QLabel
except Exception as exc:
    user.MessageBoxW(None, str(exc), 'Jie 多区镜像', 16)
    raise


def mirror_log(message):
    try:
        with (Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) /
              'JieCrop' / 'mirror-session.log').open('a', encoding='utf-8') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S')+' '+message+'\n')
    except Exception:
        pass


def pid(h):
    return win32process.GetWindowThreadProcessId(h)[1]


def source_executable(pid_value):
    # Only executable basename, never the absolute path or window title.
    kernel=c.windll.kernel32
    kernel.OpenProcess.argtypes=[wt.DWORD,wt.BOOL,wt.DWORD]
    kernel.OpenProcess.restype=wt.HANDLE
    kernel.CloseHandle.argtypes=[wt.HANDLE]
    kernel.QueryFullProcessImageNameW.argtypes=[wt.HANDLE,wt.DWORD,wt.LPWSTR,c.POINTER(wt.DWORD)]
    process=kernel.OpenProcess(0x1000,False,pid_value)
    if not process:return None
    try:
        buf=c.create_unicode_buffer(32768);length=wt.DWORD(len(buf))
        if kernel.QueryFullProcessImageNameW(process,0,buf,c.byref(length)):
            return Path(buf.value).name
    finally:kernel.CloseHandle(process)
    return None


def virtual_adapter():
    for i in range(64):
        try:
            adapter = win32api.EnumDisplayDevices(None, i)
        except win32api.error:
            break
        if adapter.DeviceString == 'Virtual Display Driver' and adapter.DeviceID.lower() == r'root\mttvdd':
            return adapter
    return None


def virtual_work():
    adapter = virtual_adapter()
    if not adapter:
        return None
    for monitor, _, _ in win32api.EnumDisplayMonitors():
        info = win32api.GetMonitorInfo(monitor)
        if not info['Flags'] & 1 and adapter.DeviceName == info['Device']:
            return info['Work']
    return None


def switch_display():
    adapter = virtual_adapter()
    if not adapter or adapter.StateFlags & 4:
        raise ValueError('未找到可切换的虚拟副屏')
    name = adapter.DeviceName
    mode = win32api.EnumDisplaySettings(name, -2)
    if virtual_work():
        mode.PelsWidth = mode.PelsHeight = 0
        mode.Position_x = mode.Position_y = 0
        mode.Fields = 0x180020
    else:
        display_profile.match_virtual(enable=True)
        return
    for flags in (2, 0):
        if win32api.ChangeDisplaySettingsEx(name, mode, flags) != 0:
            raise ValueError('切换失败，请检查 Windows 显示设置')


def bounds(h):
    r = wt.RECT()
    if c.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(h), 9, c.byref(r), c.sizeof(r)):
        raise ValueError('无法读取窗口位置')
    return r.left, r.top, r.right-r.left, r.bottom-r.top




class Source:
    def __init__(self, h):
        self.h, self.pid = h, pid(h)
        self.trace = CaptureTrace(self.h, self.pid)
        self.trace.event("source_opened",exe=source_executable(self.pid))
        self.views = set()
        self.latest = self.image = None
        self.ended = False
        self.paused = True
        self.restore_at = 0
        self.auto_park = AutoParkDelay(CONFIG["auto_park_delay_seconds"])
        self.original = None
        self.rescale = False
        self.last = time.monotonic()
        self.sent_at = None
        self.sent_frame = None
        # WGC may lose its session after window/display changes without a window closing.
        # Keep the original HWND and placement; only recycle the capture session.
        self.lock = threading.Lock()
        self.generation = 0
        self.capture = self.control = None
        self.capture_broken = False
        self.reconnecting = False
        self.next_retry = 0
        self.arrived = self.last
        self.start_capture(self.generation)

    def start_capture(self, generation):
        self.trace.event("capture_start",generation=generation)
        capture = WindowsCapture(window_hwnd=self.h, cursor_capture=False,
                                 minimum_update_interval=CONFIG["capture_interval_ms"])
        def on_frame(frame, control):
            if frame.width <= 1 or frame.height <= 1:
                return
            data = np.ascontiguousarray(frame.frame_buffer)
            q = QImage(data.data, frame.width, frame.height,
                       data.strides[0], QImage.Format_RGB32).copy()
            with self.lock:
                if not self.ended and self.generation == generation:
                    self.latest = q
                    self.arrived = time.monotonic()
                    self.capture_broken = False
                    self.trace.frame(data,frame.width,frame.height,self.arrived)
        def on_closed():
            with self.lock:
                if self.generation == generation and not self.ended:
                    self.capture_broken = True
                    self.trace.event("capture_closed",generation=generation)
        capture.frame_handler = on_frame
        capture.closed_handler = on_closed
        control = capture.start_free_threaded()
        with self.lock:
            discard = self.ended or self.generation != generation
            if not discard:
                self.capture, self.control = capture, control
        if discard:
            control.stop()
        if not discard:self.trace.event("capture_opened",generation=generation)
        return not discard

    def reconnect(self, reason='manual'):
        if self.ended or self.reconnecting or not self.valid() or gui.IsIconic(self.h):
            return False
        now = time.monotonic()
        with self.lock:
            self.generation += 1
            generation = self.generation
            old = self.control
            self.capture = self.control = None
            self.latest = None
            self.capture_broken = False
            self.reconnecting = True
            self.arrived = now
            self.next_retry = now+CONFIG["retry_interval_seconds"]
        self.paused = True
        if hasattr(self,'trace'):self.trace.event("reconnect_requested",reason=reason,generation=generation)
        mirror_log('capture reconnect '+reason+' source='+str(self.h)+' generation='+str(generation))
        def worker():
            try:
                if old is not None:
                    old.stop()
                if self.ended or self.generation != generation:
                    return
                if self.start_capture(generation):
                    mirror_log('capture session opened generation='+str(generation))
            except Exception as e:
                mirror_log('capture reconnect failed: '+type(e).__name__)
                if hasattr(self,'trace'):self.trace.event('reconnect_failed',error_type=type(e).__name__,generation=generation)
                with self.lock:
                    if self.generation == generation:
                        self.capture_broken = True
            finally:
                with self.lock:
                    if self.generation == generation:
                        self.reconnecting = False
        threading.Thread(target=worker, daemon=True, name='JieMirrorReconnect').start()
        return True

    def valid(self):
        return not self.ended and gui.IsWindow(self.h) and pid(self.h) == self.pid


    def source_focused(self):
        foreground = gui.GetForegroundWindow()
        if not foreground:
            return True  # no foreground (e.g. secure desktop): do not move
        try:
            # Owned dialogs count as the original window too.
            return foreground == self.h or gui.GetAncestor(foreground, 3) == gui.GetAncestor(self.h, 3)
        except Exception:
            return foreground == self.h

    def park(self):
        work = virtual_work()
        if not work or self.original or not self.valid():
            return False
        others = [s for s in _PARKED if s is not self and s.original and s.valid()]
        # Capture the actual visible source size before unmaximizing.
        # A maximized source must not become the size of the giant virtual desktop.
        self.original = gui.GetWindowPlacement(self.h)
        try:
            if gui.IsIconic(self.h):
                if self.image is None:
                    raise ValueError("No valid source frame before parking")
                desired = (self.image.width(),self.image.height())
            else:
                desired = bounds(self.h)[2:]
            existing=[]
            for source in others:
                x,y,w,h=bounds(source.h)
                existing.append((x,y,x+w,y+h))
            targets=park_layout(work,existing,desired)
            target=targets[-1]
            if self.original[1] != 1:
                gui.ShowWindow(self.h,4)
            # Account for invisible non-client borders on a restored window.
            # Check the resulting visible bounds, not the requested outer rectangle.
            for _ in range(3):
                x,y,r,b=gui.GetWindowRect(self.h)
                bx,by,bw,bh=bounds(self.h)
                tx,ty,tr,tb=target
                outer=(tx+x-bx,ty+y-by,tr-tx+(r-x)-bw,tb-ty+(b-y)-bh)
                gui.SetWindowPos(self.h,0,*outer,0x214)
                ox,oy,ow,oh=bounds(self.h)
                actual=(ox,oy,ox+ow,oy+oh)
                if (ow,oh)==desired and valid_layout(existing+[actual],work):
                    break
            else:
                raise ValueError("无法在虚拟屏保持原窗口尺寸")
            _PARKED.add(self)
            self.park_retry_at=0
            self.rescale=True
            if hasattr(self,'trace'):
                self.trace.event("source_parked")
                self.trace.event("single_screen_layout",window_count=len(others)+1,
                                 preserved_size=True,sizes=[[q[2]-q[0],q[3]-q[1]] for q in existing+[actual]])
            return True
        except Exception as exc:
            if hasattr(self,'trace'):self.trace.event("source_park_failed",error_type=type(exc).__name__)
            # No existing source was moved. Restore this new source; retry slowly.
            try:self.bring_back()
            finally:self.park_retry_at=time.monotonic()+30
            raise

    def bring_back(self):
        if self.original and gui.IsWindow(self.h) and pid(self.h) == self.pid:
            placement = list(self.original)
            if placement[1] == 2:
                placement[1] = 3 if placement[0] & 2 else 4
            if placement[1] == 3:
                gui.SetWindowPlacement(self.h, (0, 4, placement[2], placement[3], placement[4]))
            gui.SetWindowPlacement(self.h, tuple(placement))
            self.original = None
            self.rescale = True
            if hasattr(self,'trace'):self.trace.event("source_restored")
        _PARKED.discard(self)

    def stop(self):
        if hasattr(self,'trace'):self.trace.event("source_closed")
        with self.lock:
            self.ended = True
            self.generation += 1
            control = self.control
            self.capture = self.control = None
            self.latest = self.image = None
        try:
            self.bring_back()
        finally:
            if control is not None:
                def stop_session():
                    try:
                        control.stop()
                    except Exception as e:
                        mirror_log('capture stop failed: '+type(e).__name__)
                threading.Thread(target=stop_session, daemon=True, name='JieMirrorStop').start()


    def tick(self, keep):
        if not self.valid():
            for v in list(self.views):
                v.close()
            return
        now = time.monotonic()
        minimized = gui.IsIconic(self.h)
        cropped = any(v.crop and v.isVisible() and not v.isMinimized() for v in self.views)
        # The source must be absent from the foreground for a full delay.
        # A foreground original or owned dialog is never relocated.
        DIAG.heartbeat("source:"+str(self.h)+":window_position")
        ready = bool(virtual_work()) if keep and cropped else False
        if self.auto_park.due(now, enabled=keep, cropped=cropped,
                              focused=self.source_focused(), parked=bool(self.original),
                              ready=ready) and now >= max(self.restore_at, getattr(self,"park_retry_at",0)):
            self.restore_at = now + 5
            try:
                if not self.source_focused() and self.park():
                    mirror_log('auto parked source='+str(self.h))
            except Exception as exc:
                mirror_log('auto park failed: '+type(exc).__name__)
        elif minimized and keep and cropped and self.original and ready and now >= self.restore_at:
            # If an already parked window is minimized, restore without raising it.
            self.restore_at = now + 2
            user.ShowWindowAsync(wt.HWND(self.h), 4)
        minimized = gui.IsIconic(self.h)
        # No offscreen/always-on-top fallback: without a virtual display, leave the source alone.
        # Static screens may legitimately send no frames. Reopen infrequently,
        # only when the source and a preview are visible, not on each idle tick.
        with self.lock:
            frame = self.latest
            arrived = self.arrived
            broken = self.capture_broken
            reconnecting = self.reconnecting
            control = self.control
            captured_seq = self.trace.captured if hasattr(self,'trace') else 0
        DIAG.heartbeat("source:"+str(self.h)+":capture_status")
        if control is not None and not reconnecting:
            try:
                broken = broken or control.is_finished()
            except Exception:
                broken = True
        visible = any(v.isVisible() and not v.isMinimized() for v in self.views)
        if visible and not minimized and not reconnecting and now >= self.next_retry and (
                broken or (frame is None and now-arrived > CONFIG["stale_seconds"])):
            self.reconnect('session closed' if broken else 'first frame timeout')
            frame = None
        DIAG.heartbeat("source:"+str(self.h)+":present_frame")
        if not minimized and frame is not None and frame is not self.image:
            if self.rescale and self.image is not None and frame.size() != self.image.size():
                sx = frame.width()/self.image.width()
                sy = frame.height()/self.image.height()
                for v in self.views:
                    if v.crop:
                        r = v.crop
                        v.crop = QRectF(r.x()*sx, r.y()*sy, r.width()*sx, r.height()*sy)
            if self.rescale and bounds(self.h)[2:] == (frame.width(), frame.height()):
                self.rescale = False
            self.image, self.last = frame, now
            if hasattr(self,'trace'):self.trace.present(captured_seq,now)
            for v in self.views:
                v.update()
        self.paused = (minimized or self.reconnecting or broken or self.capture_broken
                       or self.control is None or self.latest is None or self.image is None)
        if self.sent_frame is not None and arrived > self.sent_frame:
            self.sent_frame = self.sent_at = None
        idle = not self.paused and now-arrived > 5
        if minimized:
            status = '原窗已最小化 · 暂停操作'
        elif self.reconnecting:
            status = '正在重连画面'
        elif broken or self.capture_broken:
            status = '捕获已断开 · 右键重连'
        elif self.paused:
            status = '等待首帧'
        elif self.sent_at is not None and now-self.sent_at > 2:
            status = '操作已发送 · 尚无新画面'
        elif idle:
            status = '画面暂无变化'
        else:
            status = ''
        if hasattr(self,'trace'):
            self.diagnostic_snapshot(keep,now=now,minimized=minimized,visible=visible,broken=bool(broken or self.capture_broken))
        for v in self.views:
            v.sync_return_state()
            if self.paused and v.interactive and v.pointer.buttons:
                v.pointer.cancel()
            title = '拖选区域 · Esc 取消' if not v.crop else (
                ('键鼠 · 暂停' if self.paused else
                 '键盘已连接' if gui.GetForegroundWindow() == self.h else '键鼠 · 点击后输入')
                if v.interactive else '镜像 · 右键菜单')
            v.setWindowTitle(title + (' | '+status if status else ''))

    def diagnostic_snapshot(self,keep,force=False,now=None,minimized=None,visible=None,broken=None):
        if not hasattr(self,'trace'):return
        try:
            now=time.monotonic() if now is None else now
            minimized=gui.IsIconic(self.h) if minimized is None else minimized
            visible=any(v.isVisible() and not v.isMinimized() for v in self.views) if visible is None else visible
            broken=self.capture_broken if broken is None else broken
            views=[]
            for v in self.views:
                views.append({'visible':bool(v.isVisible() and not v.isMinimized()),
                    'cropped':bool(v.crop),'interactive':bool(v.interactive),
                    'painted_seq':int(getattr(v,'diag_painted_seq',0)),
                    'paint_age_s':round(max(0,now-getattr(v,'diag_paint_at',now)),2)})
            state={'generation':self.generation,'minimized':bool(minimized),
                'source_visible':bool(gui.IsWindowVisible(self.h)),
                'preview_visible':bool(visible),'parked':bool(self.original),
                'auto_park':bool(keep),'broken':bool(broken),'reconnecting':bool(self.reconnecting),
                'paused':bool(self.paused),'rescale':bool(self.rescale),'control_present':self.control is not None}
            if not minimized and (force or self.rescale or now-self.trace.last_snapshot>=10):
                try:self.trace.source_size=list(bounds(self.h)[2:])
                except Exception:pass
            self.trace.observe(now,state,views,force=force)
        except Exception as exc:
            self.trace.event('snapshot_error',error_type=type(exc).__name__)



class MorphReturnButton(QAbstractButton):
    """Right-anchored live capsule; timers and paint are independent of preview."""
    HEIGHT = 44
    EXPANDED_WIDTH = 156
    DELAY_MS = 3000
    HOVER_DELAY_MS = 500
    ANIMATION_MS = 380

    def __init__(self, parent, anchor):
        super().__init__(parent)
        self.anchor = anchor
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self._parked = False
        self.setText('聚焦')
        self.setToolTip('聚焦：将原窗口移至虚拟屏，保留实时镜像')
        self.setAccessibleName('聚焦')
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self._morph_width = self.EXPANDED_WIDTH
        self.setFixedHeight(self.HEIGHT)
        self.setMinimumWidth(self.HEIGHT)
        self.setMaximumWidth(self.EXPANDED_WIDTH)
        self.resize(self._morph_width, self.HEIGHT)
        self._hovered = False
        self._initial = True
        self._expanded = True
        self._pending = None
        self.collapse_timer = QTimer(self)
        self.collapse_timer.setSingleShot(True)
        self.collapse_timer.setTimerType(Qt.PreciseTimer)
        self.collapse_timer.timeout.connect(self._collapse)
        self.expand_timer = QTimer(self)
        self.expand_timer.setSingleShot(True)
        self.expand_timer.setTimerType(Qt.PreciseTimer)
        self.expand_timer.timeout.connect(self._hover_expand)
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(self.ANIMATION_MS)
        self.animation.setEasingCurve(QEasingCurve.OutCubic)
        self.animation.valueChanged.connect(self._set_width)
        self.animation.finished.connect(self._animation_done)
        self.pressed.connect(self._pause_animation)
        self.released.connect(self._resume_animation)

    def set_parked(self, parked):
        parked = bool(parked)
        if parked == self._parked:
            return
        self._parked = parked
        label = '返回原窗口' if parked else '聚焦'
        self.setText(label)
        self.setAccessibleName(label)
        self.setToolTip('返回原窗口并激活（从虚拟屏恢复）' if parked else '聚焦：将原窗口移至虚拟屏，保留实时镜像')
        self.update()

    def _set_width(self, value):
        self._morph_width = int(value)
        if self.isVisible():
            self.anchor()
        else:
            self.resize(self._morph_width, self.HEIGHT)
        self.update()

    def _animate(self, expanded):
        if self.isDown():
            self._pending = expanded
            return
        self._pending = None
        self._expanded = expanded
        self.animation.stop()
        goal = self.EXPANDED_WIDTH if expanded else self.HEIGHT
        if self.width() == goal:
            self._animation_done()
            return
        self.animation.setStartValue(self.width())
        self.animation.setEndValue(goal)
        self.animation.start()

    def _collapse(self):
        self._initial = False
        self.expand_timer.stop()
        self._animate(False)

    def _hover_expand(self):
        if self._hovered and not self._expanded:
            self._animate(True)

    def _animation_done(self):
        if not self._expanded and self._hovered and self.isVisible():
            self.expand_timer.start(self.HOVER_DELAY_MS)

    def _pause_animation(self):
        if self.animation.state() == QAbstractAnimation.Running:
            self.animation.pause()

    def _resume_animation(self):
        if self._pending is not None:
            self._animate(self._pending)
        elif self.animation.state() == QAbstractAnimation.Paused:
            self.animation.resume()

    def showEvent(self, event):
        super().showEvent(event)
        self.animation.stop()
        self.expand_timer.stop()
        self._initial = self._expanded = True
        self._hovered = False
        self._pending = None
        self._morph_width = self.EXPANDED_WIDTH
        self.resize(self._morph_width, self.HEIGHT)
        self.collapse_timer.start(self.DELAY_MS)
        self.update()

    def hideEvent(self, event):
        self.animation.stop()
        self.collapse_timer.stop()
        self.expand_timer.stop()
        self._hovered = False
        super().hideEvent(event)

    def enterEvent(self, event):
        super().enterEvent(event)
        self._hovered = True
        if self._expanded:
            if not self._initial:
                self.collapse_timer.stop()
        elif self.animation.state() == QAbstractAnimation.Stopped:
            self.expand_timer.start(self.HOVER_DELAY_MS)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._hovered = False
        self.expand_timer.stop()
        if self._expanded:
            self.collapse_timer.start(self.DELAY_MS)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        outline = QRectF(1, 1, w-2, h-2)
        gradient = QLinearGradient(0, 0, w, h)
        if self.isDown():
            gradient.setColorAt(0, QColor('#1656ba')); gradient.setColorAt(1, QColor('#233ea0'))
        elif self._hovered:
            gradient.setColorAt(0, QColor('#2499f5')); gradient.setColorAt(1, QColor('#3365e9'))
        else:
            gradient.setColorAt(0, QColor('#087fe7')); gradient.setColorAt(1, QColor('#2455d4'))
        painter.setBrush(gradient)
        painter.setPen(QPen(QColor('#b4e0ff'), 1.6))
        painter.drawRoundedRect(outline, (h-2)/2, (h-2)/2)

        # Keep the icon permanently on the right anchor at a fixed 18px size.
        cx, cy = w-h/2, h/2
        if self._parked:
            arrow = QPainterPath(QPointF(cx-8, cy-3))
            arrow.lineTo(cx+2, cy-3)
            arrow.cubicTo(cx+8, cy-3, cx+8, cy+7, cx+1, cy+7)
            arrow.lineTo(cx-1, cy+7)
            head = QPainterPath(QPointF(cx-3, cy-8))
            head.lineTo(cx-8, cy-3); head.lineTo(cx-3, cy+2)
        else:
            arrow = QPainterPath(QPointF(cx-8, cy))
            arrow.lineTo(cx+8, cy)
            head = QPainterPath(QPointF(cx+3, cy-5))
            head.lineTo(cx+8, cy); head.lineTo(cx+3, cy+5)
        pen = QPen(QColor('#ffffff'), 2.35, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen); painter.setBrush(Qt.NoBrush)
        painter.drawPath(arrow); painter.drawPath(head)
        # One line only. Fade fully before the available text space vanishes.
        opacity = max(0.0, min(1.0, (w-94)/float(self.EXPANDED_WIDTH-94)))
        if opacity > 0:
            painter.save()
            painter.setOpacity(opacity)
            painter.setClipRect(QRectF(10, 0, max(0, w-h-10), h))
            font = QFont('Microsoft YaHei UI')
            font.setPixelSize(15); font.setWeight(QFont.DemiBold)
            painter.setFont(font); painter.setPen(QColor('#ffffff'))
            painter.drawText(QRectF(14, 0, self.EXPANDED_WIDTH-h-14, h),
                             Qt.AlignVCenter | Qt.AlignLeft | Qt.TextSingleLine, self.text())
            painter.restore()


class View(MirrorWindow):
    TOOLBAR_HEIGHT = 54
    def __init__(self, host, source, crop=None, screen=None):
        super().__init__(None, Qt.Window | Qt.WindowStaysOnTopHint)
        self.host, self.source = host, source
        self.pointer = MirrorInput(source, bounds)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.interactive = False
        self.crop = self.start = None
        self.target = QRectF()
        self.diag_painted_seq=0
        self.diag_paint_at=time.monotonic()
        self._toolbar_inset = False
        self.return_button = MorphReturnButton(self, self.position_toolbar)
        self.return_button.clicked.connect(self.toggle_source)
        self.return_button.hide()
        if screen is not None:
            self.setScreen(screen)
        self.setMinimumSize(120, 48 + self.HEADER)
        self.resize(CONFIG["initial_view_width"], CONFIG["initial_view_height"])
        source.views.add(self)
        if crop is not None:
            self.apply_crop(crop)
            self.setWindowTitle('镜像 · 右键菜单')
        self.show()

    def return_to_source(self):
        # A real child button consumes the click, never forwards it to the crop.
        self.host.focus(self.source)

    def sync_return_state(self):
        self.return_button.set_parked(bool(self.source.original))

    def toggle_source(self):
        # Recheck the actual source state as auto-parking may have just occurred.
        if not self.source.valid():
            return
        if self.source.original:
            self.host.focus(self.source)
        else:
            self.park()
        for view in list(self.source.views):
            view.sync_return_state()

    def sync_toolbar(self):
        self.setMinimumSize(120, 48 + self.HEADER)
        self.position_toolbar()

    def position_toolbar(self):
        if not hasattr(self, 'return_button'):
            return
        button = self.return_button
        self.sync_return_state()
        if not self.crop or not self.isVisible() or self.isMinimized():
            button.hide()
            self._toolbar_inset = False
            return
        screen = self.screen()
        if screen is None:
            button.hide()
            return
        available = screen.availableGeometry()
        frame = self.frameGeometry()
        origin = self.mapToGlobal(QPoint(0, 0))
        full = button.EXPANDED_WIDTH
        h = button.HEIGHT
        gap, margin = 6, 9
        # Decide with full capsule size, not transient width: expansion cannot
        # change placement or shift the right edge. Small crops stay unobstructed.
        small = (self.width() < 300 or self.height()-self.HEADER < 150 or
                 full*h > self.width()*self.height()*0.12)
        inset = False
        if not small:
            right, y = origin.x()+self.width()-margin, origin.y()+self.height()-h-margin
        elif (frame.bottom()+gap+h+1 <= available.bottom() and
              self.button_fits(frame.right()+1, frame.bottom()+gap+1, full, h)):
            right, y = frame.right()+1, frame.bottom()+gap+1
        elif (frame.right()+gap+full+1 <= available.right() and
              self.button_fits(frame.right()+gap+full+1, frame.bottom()-h+1, full, h)):
            right, y = frame.right()+gap+full+1, frame.bottom()-h+1
        else:
            # No outside room near a screen corner: a separate bottom stripe.
            inset = True
            right = origin.x()+self.width()-margin
            y = origin.y()+self.height()-h-5
        right = max(available.left()+full+2, min(right, available.right()-1))
        y = max(available.top()+2, min(y, available.bottom()-h-1))
        if self._toolbar_inset != inset:
            self._toolbar_inset = inset
            self.setMinimumSize(170 if inset else 120, 48 + (self.TOOLBAR_HEIGHT if inset else self.HEADER))
            self.update()
        if not button.isVisible():
            button.show()
            button.raise_()
        button.setGeometry(right-button._morph_width, y, button._morph_width, h)

    def resizeEvent(self, event):
        self.peer_timer.start(40)
        self.position_toolbar()
        super().resizeEvent(event)

    def moveEvent(self, event):
        self.peer_timer.start(40)
        self.position_toolbar()
        super().moveEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self.position_toolbar()

    def hideEvent(self, event):
        if hasattr(self, 'return_button'):
            self.pointer.cancel()
            self.return_button.hide()
        super().hideEvent(event)
        self.update_peer_buttons()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.ActivationChange and not self.isActiveWindow() and hasattr(self, 'pointer'):
            self.pointer.cancel()
        if event.type() == QEvent.WindowStateChange:
            QTimer.singleShot(0, self.position_toolbar)

    def paintEvent(self, event):
        p = QPainter(self)
        self.paint_frame(p)
        bottom = self.TOOLBAR_HEIGHT if self.crop and self._toolbar_inset else 0
        content = QRectF(0, self.HEADER, self.width(), max(1, self.height()-bottom-self.HEADER))
        if bottom:
            y = self.height()-bottom
            p.fillRect(QRectF(0, y, self.width(), bottom), QColor('#1c2938'))
            p.setPen(QPen(QColor('#33485c'), 1))
            p.drawLine(0, y, self.width(), y)
        image = self.source.image
        if image is None:
            p.setPen(Qt.white)
            p.drawText(content, Qt.AlignCenter, '正在等待原窗口绘制…')
            return
        r = self.crop or QRectF(image.rect())
        scale = min(content.width()/r.width(), content.height()/r.height())
        w, h = r.width()*scale, r.height()*scale
        self.target = QRectF((content.width()-w)/2, content.top()+(content.height()-h)/2, w, h)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(self.target, image, r)
        if isinstance(getattr(self.source,'trace',None),CaptureTrace):
            self.diag_painted_seq=self.source.trace.presented_seq
            self.diag_paint_at=time.monotonic()
        if self.start is not None:
            box = QRectF(self.start, self.end).normalized().intersected(self.target)
            self.paint_selection(p, box, scale)

    def map_point(self, point):
        r = self.crop or QRectF(self.source.image.rect())
        return r.topLeft() + (point-self.target.topLeft())*(r.width()/self.target.width())

    def set_interactive(self, enabled):
        self.pointer.cancel()
        self.interactive = enabled
        if enabled:
            self.host.notify('点击输入框并确认光标后再打字。键盘直接操作原窗口。右键标题栏可退出键鼠模式。')

    def forward(self, e, action):
        s = self.source
        try:
            pos = e.position()
            if self.pointer.buttons:
                # Keep drags inside this crop even when the pointer crosses its edge.
                pos = QPointF(max(self.target.left(), min(pos.x(), self.target.right()-.01)),
                              max(self.target.top(), min(pos.y(), self.target.bottom()-.01)))
            before = s.arrived
            trace = getattr(s, 'trace', None)
            seq = trace.captured if isinstance(trace, CaptureTrace) else None
            issued = time.monotonic()
            self.pointer.dispatch(action, e, self.map_point(pos))
            if action == 'move':
                return
            if action == 'up' and e.button() == Qt.LeftButton and not self.pointer.buttons:
                if not self.pointer.activate_keyboard(int(self.winId())):
                    self.host.notify('原窗口未获得键盘焦点，请确认标题栏显示“键盘已连接”后再输入。')
            if action in ('up', 'wheel'):
                s.sent_at, s.sent_frame = issued, before
                if isinstance(trace, CaptureTrace):
                    trace.input_sent('wheel' if action == 'wheel' else 'click', issued, seq=seq)
        except Exception as exc:
            self.pointer.cancel()
            if action != 'move':
                if isinstance(getattr(s,'trace',None),CaptureTrace):
                    s.trace.event('input_dispatch_failed',error_type=type(exc).__name__,paused=bool(s.paused))
                self.host.notify(str(exc))

    def mousePressEvent(self, e):
        if self.frame_press(e) or not self.target.contains(e.position()):
            return
        if not self.crop and e.button() == Qt.LeftButton:
            self.start = self.end = e.position()
        elif self.crop and self.interactive and e.button() in BUTTONS:
            self.forward(e, 'down')
        elif isinstance(getattr(self.source,'trace',None),CaptureTrace):
            self.source.trace.event("input_ignored_interaction_disabled")

    def mouseDoubleClickEvent(self, e):
        if self.interactive and self.target.contains(e.position()) and e.button() in BUTTONS:
            self.forward(e, 'double')
        else:
            super().mouseDoubleClickEvent(e)

    def wheelEvent(self, e):
        if self.interactive and self.target.contains(e.position()):
            self.forward(e, 'wheel')

    def mouseMoveEvent(self, e):
        if self.start is not None:
            self.end = e.position()
            self.update()
        else:
            super().mouseMoveEvent(e)
            if self.interactive and (self.pointer.buttons or self.target.contains(e.position())):
                self.forward(e, 'move')
            elif self.interactive:
                self.pointer.leave()

    def leaveEvent(self, e):
        if not self.pointer.buttons:
            self.pointer.leave()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if self.interactive and self.pointer.buttons and e.button() in BUTTONS:
            self.forward(e, 'up')
            return
        if self.start is None:
            return
        box = QRectF(self.start, e.position()).normalized().intersected(self.target)
        self.start = None
        if min(box.width(), box.height()) >= 6:
            self.apply_crop(QRectF(self.map_point(box.topLeft()), self.map_point(box.bottomRight())))
        self.update()

    def apply_crop(self, crop):
        self.crop = crop
        self.source.auto_park.reset()
        k = self.crop_scale(crop.width(), crop.height())
        self.sync_toolbar()
        self.resize(round(crop.width()*k), self.HEADER+round(crop.height()*k)+(self.TOOLBAR_HEIGHT if self._toolbar_inset else 0))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and not self.crop:
            self.close()

    def contextMenuEvent(self, e):
        if self.interactive and self.target.contains(e.pos()):
            e.accept()
            return
        menu = QMenu(self)
        menu.addAction('同一窗口再选一区', lambda: View(self.host, self.source))
        def reset():
            self.set_interactive(False)
            self.crop = self.start = None
            self.sync_toolbar()
            self.resize(CONFIG["initial_view_width"], CONFIG["initial_view_height"])
            self.update()
        menu.addAction('重新框选', reset)
        def reconnect():
            if not self.source.reconnect():
                self.host.notify('原窗口已最小化、已关闭或正在重连，请稍后重试')
        menu.addAction('重新连接画面', reconnect)
        if self.crop:
            if not self.source.original:
                menu.addAction('聚焦' if virtual_work() else '连接虚拟副屏并聚焦', self.park)
            a = menu.addAction('键鼠操作（右键标题栏退出）')
            a.setCheckable(True)
            a.setChecked(self.interactive)
            a.triggered.connect(self.set_interactive)
        menu.addAction('回到原窗口', self.return_to_source)
        menu.addAction('关闭此区域', self.close)
        menu.addAction('标记画面卡住（记录诊断）', lambda: self.host.mark_diagnostics(self.source))
        menu.exec(e.globalPos())
        menu.deleteLater()

    def park(self):
        try:
            if not virtual_work() and virtual_adapter():
                switch_display()
            if not self.source.park():
                self.host.notify('未找到已扩展的 Virtual Display Driver 副屏')
        except Exception as exc:
            self.host.notify(str(exc))

    def closeEvent(self, e):
        self.pointer.cancel()
        self.return_button.hide()
        s = self.source
        s.views.discard(self)
        if not s.views and self.host.sources.pop(s.h, None):
            s.stop()
        e.accept()


class SettingsDialog(QDialog):
    def __init__(self, host):
        super().__init__(None, Qt.Dialog | Qt.WindowStaysOnTopHint)
        self.host = host
        self.setWindowTitle('JieCrop 设置')
        self.setMinimumWidth(390)
        layout = QVBoxLayout(self)
        title = QLabel('镜像裁剪器设置')
        font=title.font();font.setPointSize(15);font.setBold(True);title.setFont(font)
        layout.addWidget(title)
        form = QFormLayout();form.setSpacing(12);layout.addLayout(form)
        self.mode=QComboBox()
        self.mode.addItem('自动移屏（离开原窗口后自动移出）', True)
        self.mode.addItem('手动移屏（仅点击双向按钮）', False)
        self.mode.setCurrentIndex(0 if CONFIG['auto_park'] else 1)
        form.addRow('移屏方式',self.mode)
        self.delay=QDoubleSpinBox();self.delay.setRange(0.5,300)
        self.delay.setDecimals(1);self.delay.setSingleStep(0.5);self.delay.setSuffix(' 秒')
        self.delay.setValue(CONFIG['auto_park_delay_seconds'])
        self.delay.setEnabled(CONFIG['auto_park'])
        self.mode.currentIndexChanged.connect(lambda _index:self.delay.setEnabled(bool(self.mode.currentData())))
        form.addRow('自动移屏等待',self.delay)
        self.shortcut=QKeySequenceEdit(QKeySequence(hotkey_label(CONFIG['hotkey'],qt=True)))
        if hasattr(self.shortcut,'setMaximumSequenceLength'):self.shortcut.setMaximumSequenceLength(1)
        form.addRow('框选快捷键',self.shortcut)
        hint=QLabel('点击快捷键输入框，按下想用的新组合。保存后立即生效。手动模式不会自动移窗；原窗口仍可通过双向按钮移出或返回。')
        hint.setWordWrap(True);hint.setStyleSheet('color: #687888;');layout.addWidget(hint)
        buttons=QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText('保存并应用')
        buttons.button(QDialogButtonBox.Cancel).setText('取消')
        buttons.accepted.connect(self.submit);buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def submit(self):
        try:
            hotkey=parse_hotkey_text(self.shortcut.keySequence().toString(QKeySequence.PortableText))
            self.host.apply_settings({**CONFIG,'auto_park':bool(self.mode.currentData()),
                                      'auto_park_delay_seconds':self.delay.value(),'hotkey':hotkey})
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,'无法保存设置',str(exc));return
        self.accept()


class Host(QWidget):
    def __init__(self):
        super().__init__()
        self.sources = {}
        self.selection = None
        DIAG.start()
        self._settings_open = False
        self.hotkeys = HotkeyRegistration(
            lambda ident,mods,key: bool(user.RegisterHotKey(wt.HWND(int(self.winId())),ident,mods,key)),
            lambda ident: user.UnregisterHotKey(wt.HWND(int(self.winId())),ident))
        self.tray = QSystemTrayIcon(self.style().standardIcon(QStyle.SP_ComputerIcon), self)
        menu = QMenu(self)
        self.hotkey_action=menu.addAction('')
        self.hotkey_action.setEnabled(False)
        self.keep=menu.addAction('')
        self.keep.setCheckable(True)
        self.keep.triggered.connect(self.set_auto_mode)
        menu.addAction('设置：移屏方式、等待时间、快捷键', self.open_settings)
        menu.addAction('标记卡顿（记录当前诊断）', lambda: self.mark_diagnostics())
        menu.addAction('打开诊断日志目录', self.open_diagnostics)
        self.update_settings_ui()
        toggle = menu.addAction('虚拟副屏', self.toggle_display)
        menu.aboutToShow.connect(lambda: toggle.setText('断开虚拟副屏' if virtual_work() else '连接虚拟副屏'))
        menu.addAction('匹配虚拟副屏与主屏', self.match_display)
        menu.addAction('打开 settings.json（高级配置）', lambda: os.startfile(str(SETTINGS_PATH)))
        menu.addAction('退出多区镜像', QApplication.quit)
        self.tray.setContextMenu(menu)
        self.tray.show()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(100)
        QApplication.instance().aboutToQuit.connect(self.shutdown)

    def open_diagnostics(self):
        try:
            DIAG.directory.mkdir(parents=True,exist_ok=True)
            os.startfile(str(DIAG.directory))
        except OSError as exc:self.notify(str(exc))

    def mark_diagnostics(self,source=None):
        DIAG.emit("user_reported_stall",source=(source.h if source is not None else None))
        for item in ([source] if source is not None else list(self.sources.values())):
            item.diagnostic_snapshot(self.keep.isChecked(),force=True)
        self.notify('已记录卡顿诊断，请保留该日志。')

    def update_settings_ui(self):
        label=hotkey_label(CONFIG['hotkey'])
        self.tray.setToolTip('JieCrop 镜像裁剪器 · '+label)
        self.hotkey_action.setText(label+'  框选当前窗口')
        self.keep.setText(f"自动移屏（{CONFIG['auto_park_delay_seconds']:g} 秒；取消勾选为手动）")
        self.keep.setChecked(CONFIG['auto_park'])

    def open_settings(self):
        if self._settings_open:return
        self._settings_open=True
        try:SettingsDialog(self).exec()
        finally:self._settings_open=False

    def apply_settings(self, proposed):
        # Validate explicitly; a bad hotkey is never silently substituted.
        proposed=dict(proposed)
        proposed['hotkey']=normalize_hotkey(proposed['hotkey'])
        candidate=normalize_settings(proposed)
        token=self.hotkeys.prepare(candidate['hotkey'])
        try:save_settings(SETTINGS_PATH,candidate)
        except BaseException:
            self.hotkeys.rollback(token)
            raise
        self.hotkeys.commit(token)
        changed=(CONFIG['auto_park']!=candidate['auto_park'] or
                 CONFIG['auto_park_delay_seconds']!=candidate['auto_park_delay_seconds'])
        CONFIG.clear();CONFIG.update(candidate)
        if changed:
            for source in self.sources.values():
                source.auto_park.seconds=CONFIG['auto_park_delay_seconds']
                source.auto_park.reset()
        self.update_settings_ui()

    def set_auto_mode(self, checked):
        try:self.apply_settings({**CONFIG,'auto_park':bool(checked)})
        except (ValueError,OSError) as exc:
            self.update_settings_ui();self.notify(str(exc))

    def notify(self, text):
        self.tray.showMessage('Jie 多区镜像', text)

    def toggle_display(self):
        try:
            if virtual_work():
                for s in self.sources.values():
                    s.bring_back()
            switch_display()
        except Exception as exc:
            self.notify(str(exc))

    def match_display(self):
        try:
            result=display_profile.match_virtual(enable=True)
            self.notify(f"虚拟副屏已匹配：{result['primary_resolution'][0]}×{result['primary_resolution'][1]}，{result['primary_scale']}%")
        except Exception as e:
            self.notify(str(e))

    def focus(self, s):
        try:
            if s.valid():
                s.bring_back()
                s.auto_park.reset()
                if gui.IsIconic(s.h):
                    gui.ShowWindow(s.h, 9)
                try:
                    gui.SetForegroundWindow(s.h)
                except Exception:
                    # A directly clicked mirror normally owns foreground permission.
                    # A normal z-order raise may help; never set TOPMOST.
                    gui.BringWindowToTop(s.h)
                    gui.SetForegroundWindow(s.h)
        except Exception:
            self.notify('请从任务栏切换回原窗口')

    def select(self):
        if self.selection is not None:
            self.selection.close()
            return
        h = gui.GetForegroundWindow()
        if not h or gui.GetClassName(h) in ('Shell_TrayWnd', 'WorkerW', 'Progman'):
            self.notify('请先点击要镜像的应用窗口，再按快捷键。')
            return
        for s in self.sources.values():
            if any(int(v.winId()) == h or
                   (v.return_button.isVisible() and int(v.return_button.winId()) == h)
                   for v in s.views):
                self.focus(s)
                h = s.h
                break
        owner = pid(h)
        if owner == os.getpid() or gui.IsIconic(h):
            return
        frame = bounds(h)

        def finish(crop):
            screen = self.selection.screen()
            self.selection = None
            if crop is None:
                return
            try:
                if (not gui.IsWindow(h) or pid(h) != owner or not gui.IsWindowVisible(h)
                        or gui.IsIconic(h) or bounds(h) != frame):
                    self.notify('原窗口已移动、缩放或关闭，请重新框选。')
                    return
                if h not in self.sources:
                    self.sources[h] = Source(h)
                View(self, self.sources[h], crop, screen)
            except Exception as exc:
                self.notify(str(exc))

        self.selection = DesktopSelection(h, frame, finish)
        self.selection.begin()

    def nativeEvent(self, kind, message):
        msg = wt.MSG.from_address(int(message))
        if msg.message == 0x312:
            if msg.wParam != self.hotkeys.current_id or self._settings_open:
                return True, 0
            try:
                self.select()
            except Exception as exc:
                self.notify(str(exc))
            return True, 0
        return super().nativeEvent(kind, message)

    def tick(self):
        DIAG.heartbeat("ui_tick_start")
        for s in list(self.sources.values()):
            try:
                DIAG.heartbeat("source_tick:"+str(s.h))
                selecting = self.selection is not None and self.selection.hwnd == s.h
                s.tick(self.keep.isChecked() and not selecting)
            except Exception as exc:
                DIAG.emit("source_tick_exception",source=s.h,error_type=type(exc).__name__)
                self.notify(str(exc))
                for v in list(s.views):
                    v.close()

        DIAG.heartbeat("ui_tick_complete")

    def shutdown(self):
        self.timer.stop()
        if self.selection is not None:
            self.selection.close()
        self.hotkeys.close()
        for s in list(self.sources.values()):
            for v in list(s.views):
                v.close()
        self.tray.hide()
        DIAG.close()


if __name__ == '__main__':
    # Setup checks run without creating a tray or registering a hotkey.
    if len(sys.argv)==3 and sys.argv[1] in ('--self-test','--configure-display','--primary-profile'):
        result={'ok':False}
        try:
            if sys.argv[1]=='--primary-profile':
                w,h,_=display_profile.get_mode(display_profile.primary_device())
                result={'ok':True,'width':w,'height':h}
            elif sys.argv[1]=='--configure-display':
                result=display_profile.match_virtual(enable=True);result['ok']=True
            else:
                app=QApplication([])
                probe_parent=QWidget()
                probe=MorphReturnButton(probe_parent,lambda:None)
                assert (probe.width(),probe.height())==(156,44)
                assert probe.text()=='聚焦' and probe.accessibleName()=='聚焦'
                probe.set_parked(True); assert probe.text()=='返回原窗口'
                probe.set_parked(False); assert probe.text()=='聚焦'
                assert probe.DELAY_MS==3000 and probe.HOVER_DELAY_MS==500 and probe.ANIMATION_MS==380
                assert AutoParkDelay(5).seconds==5
                probe.close()
                settings_probe=SettingsDialog(None)
                assert settings_probe.mode.count()==2
                assert settings_probe.delay.minimum()==0.5 and settings_probe.delay.maximum()==300
                assert parse_hotkey_text('Ctrl+Alt+J')['key']=='J'
                settings_probe.close()
                from tempfile import TemporaryDirectory
                with TemporaryDirectory() as td:
                    log=DiagnosticLog(td);log.start()
                    log.emit("self_test",ok=True);log.close()
                    rows=[json.loads(line) for line in log.path.read_text(encoding='utf-8').splitlines()]
                    assert any(row.get("event")=="self_test" and row.get("ok") for row in rows)
                    assert any(row.get("event")=="app_start" and row.get("app_version")=="1.5.1" for row in rows)
                from parking_layout import park_layout
                test_work=(0,0,7680,4272); test_rects=[]
                for _ in range(9):test_rects=park_layout(test_work,test_rects,(2560,1392))
                assert valid_layout(test_rects,test_work)
                try:display_status=display_profile.status()
                except Exception as exc:display_status={"available":False,"error_type":type(exc).__name__}
                result={'ok':True,'frozen':bool(getattr(sys,'frozen',False)),
                        'diagnostics':True,'size_preserving_canvas':True,
                        'settings_dialog':True,'delay_range':[0.5,300],
                        'morph_button':{'expanded':156,'collapsed':44,'delay_ms':3000,'hover_ms':500,'animation_ms':380},
                        'qt':__import__('PySide6').__version__,'numpy':np.__version__,
                        'display':display_status}
        except Exception as e:
            result={'ok':False,'error':str(e)}
        Path(sys.argv[2]).write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
        sys.exit(0 if result['ok'] else 1)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    host = Host()
    try:
        host.hotkeys.commit(host.hotkeys.prepare(CONFIG['hotkey']))
        if not SETTINGS_PATH.exists():save_settings(SETTINGS_PATH,CONFIG)
    except (ValueError,OSError) as exc:
        QMessageBox.information(None,'JieCrop 镜像裁剪器',str(exc))
        host.shutdown()
        sys.exit(1)
    host.notify('点击原窗口，按 '+hotkey_label(CONFIG['hotkey'])+' 框选；右键托盘可修改设置')
    sys.exit(app.exec())
