"""Kiosk 通用行为：全屏无边框、隐藏光标、屏蔽退出快捷键、无操作超时、隐藏管理员热区。"""
from __future__ import annotations

import logging
import time

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QApplication, QWidget

log = logging.getLogger(__name__)

_INPUT_EVENTS = {
    QEvent.Type.MouseButtonPress,
    QEvent.Type.MouseMove,
    QEvent.Type.TouchBegin,
    QEvent.Type.TouchUpdate,
    QEvent.Type.KeyPress,
    QEvent.Type.Wheel,
}


class KioskKeyFilter(QObject):
    """吞掉可能导致退出或切换的按键。开发窗口模式下保留 Ctrl+Shift+Q 退出。"""

    def __init__(self, dev_mode: bool, parent=None):
        super().__init__(parent)
        self._dev = dev_mode

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() != QEvent.Type.KeyPress:
            return False
        key, mods = ev.key(), ev.modifiers()
        if self._dev and key == Qt.Key.Key_Q and mods & Qt.KeyboardModifier.ControlModifier and mods & Qt.KeyboardModifier.ShiftModifier:
            QApplication.quit()
            return True
        if key in (Qt.Key.Key_Escape, Qt.Key.Key_F11, Qt.Key.Key_Meta, Qt.Key.Key_Super_L, Qt.Key.Key_Super_R):
            return True
        if mods & (Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier):
            return True
        return False


class IdleWatcher(QObject):
    """任意输入事件都会重置计时；超时发出 timeout。可 pause()/resume()（例如 AI 正在说话时）。"""

    timeout = Signal()

    def __init__(self, seconds: int, parent=None):
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(max(1, seconds) * 1000)
        self._timer.timeout.connect(self.timeout)
        self._paused = False
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() in _INPUT_EVENTS and not self._paused:
            self._timer.start()
        return False

    def start(self):
        self._paused = False
        self._timer.start()

    def stop(self):
        """停止计时，直到下一次 start()/resume() 前输入都不会重新启动它。"""
        self._paused = True
        self._timer.stop()

    def pause(self):
        self._paused = True
        self._timer.stop()

    def resume(self):
        self.start()


class HiddenHotspot(QWidget):
    """透明热区：window_s 秒内连续点击 taps 次发出 triggered（用于管理员入口）。"""

    triggered = Signal()

    def __init__(self, parent: QWidget, taps: int = 5, window_s: float = 3.0, size: int = 72):
        super().__init__(parent)
        self._need, self._window = taps, window_s
        self._hits: list[float] = []
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("background: transparent;")

    def mousePressEvent(self, ev):  # noqa: N802  触摸会被 Qt 合成为鼠标事件
        now = time.monotonic()
        self._hits = [t for t in self._hits if now - t <= self._window] + [now]
        if len(self._hits) >= self._need:
            self._hits.clear()
            self.triggered.emit()
        ev.accept()


class KioskWindowGuard(QObject):
    """拒绝关闭主窗口（窗口管理器的关闭请求等）；失去焦点时把窗口拉回最前。
    程序要退出时调用 QApplication.quit()，不受此限制。"""

    def __init__(self, window: QWidget, parent=None):
        super().__init__(parent)
        self._win = window
        window.installEventFilter(self)

    def eventFilter(self, obj, ev):  # noqa: N802
        if obj is self._win:
            if ev.type() == QEvent.Type.Close:
                ev.ignore()
                return True
            if ev.type() == QEvent.Type.WindowDeactivate:
                QTimer.singleShot(200, self._refocus)
        return False

    def _refocus(self):
        # 自己弹出的对话框（如管理员密码框）/弹出菜单应保持在最前，不能被主窗口盖住
        if QApplication.activePopupWidget() is not None:
            return
        modal = QApplication.activeModalWidget()
        if modal is not None and modal is not self._win:
            modal.raise_()
            modal.activateWindow()
            return
        active = QApplication.activeWindow()
        if active is not None and active is not self._win:
            return
        self._win.raise_()
        self._win.activateWindow()


def is_kiosk_mode(cfg: dict, windowed: bool) -> bool:
    return not windowed and bool(cfg["display"].get("fullscreen", True))


def apply_kiosk(app: QApplication, window: QWidget, cfg: dict, windowed: bool) -> None:
    d = cfg["display"]
    kiosk = is_kiosk_mode(cfg, windowed)
    app.installEventFilter(KioskKeyFilter(dev_mode=not kiosk, parent=app))
    if kiosk and app.platformName() in ("offscreen", "minimal"):
        # 平台插件（xcb/eglfs）加载失败时 Qt 可能退到 offscreen，界面不会出现在屏幕上。
        # 直接失败退出，让 systemd 日志里能看到原因并按策略重启。
        log.critical("Qt 平台插件为 %s，界面无法显示到屏幕。请检查 DISPLAY/QT_QPA_PLATFORM 及系统库（如 libxcb-cursor0）",
                     app.platformName())
        raise SystemExit(3)
    if not kiosk:
        window.setFixedSize(d["design_width"], d["design_height"])
        window.show()
        log.info("窗口模式 %dx%d（Ctrl+Shift+Q 退出）", d["design_width"], d["design_height"])
        return
    app.setQuitOnLastWindowClosed(False)
    window._kiosk_guard = KioskWindowGuard(window, window)  # noqa: SLF001  保持引用
    window.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
    if d.get("hide_cursor", True):
        QGuiApplication.setOverrideCursor(QCursor(Qt.CursorShape.BlankCursor))
    screen = QGuiApplication.primaryScreen()
    if screen:
        window.setScreen(screen)
        # 没有窗口管理器时（kiosk 的 xinit 会话），X 不处理“全屏”请求，窗口保持默认大小；
        # 所以显式铺满整块屏幕，并在屏幕尺寸变化（如热插拔/旋转）时跟随。
        window.setGeometry(screen.geometry())
        screen.geometryChanged.connect(lambda g: window.setGeometry(g))
    window.showFullScreen()
    if screen:
        QTimer.singleShot(0, lambda: window.setGeometry(screen.geometry()))
    screen = window.screen()
    if screen:
        g = screen.geometry()
        log.info("全屏（%s）：逻辑 %dx%d，devicePixelRatio %.3f", app.platformName(), g.width(), g.height(),
                 screen.devicePixelRatio())
