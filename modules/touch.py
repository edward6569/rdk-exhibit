"""触摸屏通用适配。

Linux 内核已内置 hid-multitouch / usbhid，标准 USB HID 触摸屏插上即可用，无需额外驱动。
本模块负责：枚举触摸设备（Qt 与 evdev 两个来源，便于排查）、给滚动区域加惯性滑动、
提供触摸坐标测试画布（四角命中 + 实时坐标）用于部署时验证触摸与屏幕是否对齐。
"""
from __future__ import annotations

import struct
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QInputDevice, QPainter, QPen
from PySide6.QtWidgets import QAbstractScrollArea, QScroller, QScrollerProperties, QWidget

ABS_MT_POSITION_X = 0x35
BTN_TOUCH = 0x14A


@dataclass
class TouchDevice:
    name: str
    source: str  # "qt" 或 "evdev"
    detail: str = ""


def qt_touch_devices() -> list[TouchDevice]:
    out = []
    for d in QInputDevice.devices():
        if d.type() == QInputDevice.DeviceType.TouchScreen:
            pts = getattr(d, "maximumPoints", lambda: 0)()
            out.append(TouchDevice(d.name(), "qt", f"最多 {pts} 点" if pts else ""))
    return out


def _bitmap_has(hexwords: str, bit: int) -> bool:
    word_bits = struct.calcsize("l") * 8  # 内核 long 的位数，aarch64 为 64
    value = 0
    for i, w in enumerate(reversed(hexwords.split())):
        value |= int(w, 16) << (word_bits * i)
    return bool(value >> bit & 1)


def evdev_touch_devices() -> list[TouchDevice]:
    path = Path("/proc/bus/input/devices")
    if not sys.platform.startswith("linux") or not path.exists():
        return []
    out = []
    for block in path.read_text(errors="ignore").split("\n\n"):
        name = handlers = ""
        abs_bits = key_bits = "0"
        for line in block.splitlines():
            if line.startswith("N: Name="):
                name = line.split("=", 1)[1].strip('"')
            elif line.startswith("H: Handlers="):
                handlers = line.split("=", 1)[1]
            elif line.startswith("B: ABS="):
                abs_bits = line.split("=", 1)[1]
            elif line.startswith("B: KEY="):
                key_bits = line.split("=", 1)[1]
        multitouch = _bitmap_has(abs_bits, ABS_MT_POSITION_X)
        single = _bitmap_has(key_bits, BTN_TOUCH) and _bitmap_has(abs_bits, 0)
        if name and (multitouch or single):
            ev = next((h for h in handlers.split() if h.startswith("event")), "")
            out.append(TouchDevice(name, "evdev", f"/dev/input/{ev} {'多点' if multitouch else '单点'}"))
    return out


def enable_kinetic_scroll(area: QAbstractScrollArea) -> None:
    """手指拖动滚动 + 惯性。触摸会被合成为鼠标事件，所以抓取左键手势即可同时支持触摸和鼠标。"""
    QScroller.grabGesture(area.viewport(), QScroller.ScrollerGestureType.LeftMouseButtonGesture)
    sc = QScroller.scroller(area.viewport())
    props = sc.scrollerProperties()
    off = QScrollerProperties.OvershootPolicy.OvershootAlwaysOff
    props.setScrollMetric(QScrollerProperties.ScrollMetric.HorizontalOvershootPolicy, off)
    props.setScrollMetric(QScrollerProperties.ScrollMetric.VerticalOvershootPolicy, off)
    props.setScrollMetric(QScrollerProperties.ScrollMetric.DragStartDistance, 0.004)
    # 默认按下事件会被延迟约 0.5 秒才交给子控件，快速点击看不到按下反馈；缩短到 50 ms
    props.setScrollMetric(QScrollerProperties.ScrollMetric.MousePressEventDelay, 0.05)
    sc.setScrollerProperties(props)


class TouchTestCanvas(QWidget):
    """触摸坐标测试：依次点击四角和中心的靶子，命中变绿；同时显示每个触点的实时坐标。"""

    TARGET_R = 28
    BG = "#10223d"      # 背景与说明文字颜色，界面层可按主题覆盖
    FG = "#9fb3d1"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents)
        self.setMinimumSize(300, 240)
        self._points: dict[int, QPointF] = {}
        self._hit: set[int] = set()

    def reset(self):
        self._hit.clear()
        self._points.clear()
        self.update()

    def _targets(self) -> list[QPointF]:
        m = self.TARGET_R + 6
        w, h = self.width(), self.height()
        return [QPointF(m, m), QPointF(w - m, m), QPointF(m, h - m), QPointF(w - m, h - m), QPointF(w / 2, h / 2)]

    def _register(self, p: QPointF):
        for i, t in enumerate(self._targets()):
            if (p - t).manhattanLength() <= self.TARGET_R * 1.5:
                self._hit.add(i)

    def event(self, ev):
        t = ev.type()
        if t in (QEvent.Type.TouchBegin, QEvent.Type.TouchUpdate, QEvent.Type.TouchEnd, QEvent.Type.TouchCancel):
            self._points.clear()
            if t not in (QEvent.Type.TouchEnd, QEvent.Type.TouchCancel):
                for tp in ev.points():
                    self._points[tp.id()] = tp.position()
                    self._register(tp.position())
            self.update()
            ev.accept()
            return True
        return super().event(ev)

    # 鼠标（PC 调试）走同样逻辑
    def mousePressEvent(self, ev):  # noqa: N802
        self._points = {0: ev.position()}
        self._register(ev.position())
        self.update()

    def mouseMoveEvent(self, ev):  # noqa: N802
        self.mousePressEvent(ev)

    def mouseReleaseEvent(self, ev):  # noqa: N802
        self._points.clear()
        self.update()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(self.BG))
        for i, t in enumerate(self._targets()):
            color = QColor("#3ecf6e") if i in self._hit else QColor("#e0b04a")
            p.setPen(QPen(color, 3))
            p.drawEllipse(t, self.TARGET_R, self.TARGET_R)
            p.drawLine(t - QPointF(self.TARGET_R, 0), t + QPointF(self.TARGET_R, 0))
            p.drawLine(t - QPointF(0, self.TARGET_R), t + QPointF(0, self.TARGET_R))
        p.setFont(QFont(self.font().family(), 11))
        for pid, pos in self._points.items():
            p.setPen(QPen(QColor("#ffffff"), 2))
            p.setBrush(QColor(255, 255, 255, 60))
            p.drawEllipse(pos, 22, 22)
            p.drawText(QRectF(pos.x() + 26, pos.y() - 12, 160, 24), f"#{pid} ({pos.x():.0f}, {pos.y():.0f})")
        p.setPen(QColor(self.FG))
        p.drawText(self.rect().adjusted(0, 0, 0, -220), Qt.AlignmentFlag.AlignCenter,
                   f"触摸测试 {len(self._hit)}/5 已命中\n画布 {self.width()}×{self.height()}")
        p.end()
