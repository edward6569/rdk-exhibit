"""音量调节：右上角悬浮音量按钮 + 弹出面板（− / 百分比 / + / 静音），以及可嵌入管理页的音量条。

只调程序内的播放音量（Player 软件音量，0–100%，每档 10%），不改系统/ALSA 硬件音量，也不写回配置：
重启后恢复 config/app.json 中 audio.volume 的默认值。
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from modules.audio import Player
from modules.audio.wavutil import make_tone
from modules.paths import runtime_dir

from . import theme

STEP = 0.1
PANEL_AUTO_CLOSE_MS = 6000


def _pct(v: float) -> int:
    return int(round(v * 100))


def draw_speaker(p: QPainter, r: QRectF, color: QColor, level: float, muted: bool, width: float = 3.0):
    """在 r 内画喇叭图标：level 决定声波条数（0–3），静音时画 ×。"""
    s = min(r.width(), r.height())
    c = r.center()
    left = c.x() - s * 0.42
    body = QPainterPath(QPointF(left, c.y() - s * 0.14))
    body.lineTo(left + s * 0.18, c.y() - s * 0.14)
    body.lineTo(left + s * 0.42, c.y() - s * 0.36)
    body.lineTo(left + s * 0.42, c.y() + s * 0.36)
    body.lineTo(left + s * 0.18, c.y() + s * 0.14)
    body.lineTo(left, c.y() + s * 0.14)
    body.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawPath(body)
    pen = QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    x0 = left + s * 0.42
    if muted or level <= 0:
        d = s * 0.14
        cx = x0 + s * 0.26
        p.drawLine(QPointF(cx - d, c.y() - d), QPointF(cx + d, c.y() + d))
        p.drawLine(QPointF(cx - d, c.y() + d), QPointF(cx + d, c.y() - d))
        return
    waves = 1 if level < 0.34 else (2 if level < 0.67 else 3)
    for i in range(waves):
        rad = s * (0.16 + 0.14 * i)
        p.drawArc(QRectF(x0 - rad + s * 0.04, c.y() - rad, rad * 2, rad * 2), -50 * 16, 100 * 16)


class VolumeButton(QAbstractButton):
    """右上角悬浮音量按钮（64×64），外观与左上角“返回主页”按钮一致；图标随音量/静音变化。"""

    def __init__(self, player: Player, parent=None):
        super().__init__(parent)
        self._player = player
        self.setFixedSize(theme.MIN_TOUCH, theme.MIN_TOUCH)
        self.setToolTip("音量")
        self.setAccessibleName("音量")
        self.setCheckable(True)
        player.volumeChanged.connect(lambda *_: self.update())

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        on = self.isDown() or self.isChecked()
        p.setBrush(QColor(theme.ACCENT) if on else QColor(*theme.rgba(theme.BG_EDGE, 150)))
        p.setPen(QPen(QColor(theme.ACCENT), 1.5))
        p.drawEllipse(r)
        fg = QColor(theme.BG) if on else QColor(theme.TEXT)
        icon = QRectF(0, 0, r.width() * 0.5, r.width() * 0.5)
        icon.moveCenter(r.center() + QPointF(r.width() * 0.03, 0))
        draw_speaker(p, icon, fg, self._player.volume(), self._player.is_muted())
        p.end()


class _RoundButton(QAbstractButton):
    """面板里的大圆形 − / + 按钮。"""

    def __init__(self, sign: str, parent=None):
        super().__init__(parent)
        self._sign = sign
        self.setFixedSize(76, 76)
        self.setAccessibleName("调小音量" if sign == "-" else "调大音量")

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        en = self.isEnabled()
        down = self.isDown()
        p.setBrush(QColor(theme.ACCENT if down else (theme.CARD if en else theme.PANEL)))
        p.setPen(QPen(QColor(theme.ACCENT if en else theme.CARD_BORDER), 2))
        p.drawEllipse(r)
        fg = QColor(theme.BG if down else (theme.TEXT if en else theme.MUTED))
        p.setPen(QPen(fg, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        c, d = r.center(), r.width() * 0.2
        p.drawLine(QPointF(c.x() - d, c.y()), QPointF(c.x() + d, c.y()))
        if self._sign == "+":
            p.drawLine(QPointF(c.x(), c.y() - d), QPointF(c.x(), c.y() + d))
        p.end()


class _LevelBar(QWidget):
    """10 格音量条，静音时整体变暗。"""

    def __init__(self, player: Player, parent=None):
        super().__init__(parent)
        self._player = player
        self.setFixedHeight(14)
        player.volumeChanged.connect(lambda *_: self.update())

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n, gap = 10, 6
        w = (self.width() - gap * (n - 1)) / n
        lit = _pct(self._player.volume()) // 10
        muted = self._player.is_muted()
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(n):
            on = i < lit
            col = QColor(theme.MUTED if muted else theme.ACCENT) if on else QColor(theme.CARD_BORDER)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(i * (w + gap), 0, w, self.height()), 4, 4)
        p.end()


class VolumeControl(QWidget):
    """音量调节控件：[−] 80% [+] + 音量条 + 静音键。悬浮面板与管理页共用。

    每次调整后播放一声短提示音试听（正在播放解说/回答时不打断，直接实时生效）。
    调整音量时自动取消静音。
    """

    changed = Signal()  # 任何一次操作（用于面板重置自动关闭计时）

    def __init__(self, player: Player, compact: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("volumeControl")
        self._player = player
        self._tick = ""
        self.minus, self.plus = _RoundButton("-"), _RoundButton("+")
        self.value = QLabel()
        self.value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.value.setMinimumWidth(120)
        self.value.setStyleSheet(f"font-size: {theme.FONT_TITLE + 8}px; font-weight: bold; color: {theme.TEXT};"
                                 " background: transparent;")
        self.mute = _MuteButton(player)
        self.bar = _LevelBar(player)

        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.minus)
        row.addWidget(self.value, 1)
        row.addWidget(self.plus)
        if compact:  # 管理页：一行排开
            self.minus.setFixedSize(64, 64)
            self.plus.setFixedSize(64, 64)
            self.value.setMinimumWidth(96)
            self.value.setStyleSheet(self.value.styleSheet().replace(f"{theme.FONT_TITLE + 8}px", f"{theme.FONT_TITLE}px"))
            row.addSpacing(4)
            row.addWidget(self.mute)
            lay = QVBoxLayout(self)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.addLayout(row)
        else:
            lay = QVBoxLayout(self)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(14)
            lay.addLayout(row)
            lay.addWidget(self.bar)
            lay.addWidget(self.mute)

        self.minus.clicked.connect(lambda: self._step(-STEP))
        self.plus.clicked.connect(lambda: self._step(STEP))
        self.mute.clicked.connect(self._toggle_mute)
        player.volumeChanged.connect(lambda *_: self._sync())
        self._sync()

    def _sync(self):
        v, muted = self._player.volume(), self._player.is_muted()
        self.value.setText("静音" if muted else f"{_pct(v)}%")
        self.minus.setEnabled(muted or v > 0.001)
        self.plus.setEnabled(muted or v < 0.999)
        self.mute.update()

    def _step(self, d: float):
        p = self._player
        if p.is_muted():
            p.set_muted(False)
        else:
            p.set_volume(p.volume() + d)
        self._preview()
        self.changed.emit()

    def _toggle_mute(self):
        self._player.set_muted(not self._player.is_muted())
        self._preview()
        self.changed.emit()

    def _preview(self):
        if self._player.is_playing() or self._player.effective_volume() <= 0:
            return  # 正在播放时音量已实时生效，不用提示音打断
        if not self._tick:
            self._tick = make_tone(str(runtime_dir() / "volume-tick.wav"), freq=880, seconds=0.15, volume=0.5)
        self._player.play(self._tick)


class _MuteButton(QAbstractButton):
    """静音开关：药丸形，带喇叭图标与文字。"""

    def __init__(self, player: Player, parent=None):
        super().__init__(parent)
        self._player = player
        self.setMinimumSize(150, theme.MIN_TOUCH)
        self.setMaximumHeight(theme.MIN_TOUCH)
        self.setAccessibleName("静音")

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        on = self._player.is_muted() or self.isDown()
        p.setBrush(QColor(theme.ACCENT if on else theme.CARD))
        p.setPen(QPen(QColor(theme.ACCENT if on else theme.CARD_BORDER), 1))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        fg = QColor(theme.BG if on else theme.TEXT)
        f = QFont(self.font())
        f.setPixelSize(theme.FONT_BODY)
        p.setFont(f)
        text = "取消静音" if self._player.is_muted() else "静音"
        tw = p.fontMetrics().horizontalAdvance(text)
        total = 26 + 10 + tw
        x = r.center().x() - total / 2
        draw_speaker(p, QRectF(x, r.center().y() - 13, 26, 26), fg, 0 if self._player.is_muted() else 1.0,
                     self._player.is_muted(), 2.5)
        p.setPen(fg)
        p.drawText(QRectF(x + 36, r.top(), tw + 4, r.height()), Qt.AlignmentFlag.AlignVCenter, text)
        p.end()


class _Scrim(QWidget):
    """面板外的透明遮罩：点一下关闭面板（并吞掉这次点击，避免误触下面的内容）。"""

    pressed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet("background: rgba(0, 0, 0, 70);")

    def mousePressEvent(self, ev):  # noqa: N802
        ev.accept()
        self.pressed.emit()


class VolumePanel(QWidget):
    """从音量按钮下方弹出的调节面板（主窗口内的子控件，不新开窗口，避免 kiosk 焦点问题）。

    点击面板外区域、切换页面或 6 秒无操作时自动收起。
    """

    closed = Signal()

    def __init__(self, player: Player, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("volumePanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(f"QWidget#volumePanel {{ background: {theme.PANEL}; border: 2px solid {theme.ACCENT};"
                           f" border-radius: {theme.RADIUS}px; }}")
        self.scrim = _Scrim(parent)
        self.scrim.hide()
        self.scrim.pressed.connect(self.close_panel)
        title = QLabel("音量")
        title.setStyleSheet(f"font-size: {theme.FONT_H2}px; font-weight: bold; color: {theme.ACCENT}; background: transparent;")
        self.control = VolumeControl(player)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 20)
        lay.setSpacing(12)
        lay.addWidget(title)
        lay.addWidget(self.control)
        self.setFixedSize(340, 270)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(PANEL_AUTO_CLOSE_MS)
        self._timer.timeout.connect(self.close_panel)
        self.control.changed.connect(self._timer.start)
        self.hide()

    def open_at(self, top_right_x: int, y: int):
        par = self.parentWidget()
        self.scrim.setGeometry(par.rect())
        self.scrim.show()
        self.scrim.raise_()
        self.move(max(8, top_right_x - self.width()), y)
        self.show()
        self.raise_()
        self._timer.start()

    def close_panel(self):
        if self.isHidden():
            return
        self._timer.stop()
        self.hide()
        self.scrim.hide()
        self.closed.emit()

    def mousePressEvent(self, ev):  # noqa: N802  点到面板空白处不穿透
        ev.accept()
        self._timer.start()
