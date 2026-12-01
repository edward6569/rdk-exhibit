"""通用触摸控件与页面基类。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QImageReader, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap)
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from modules.audio import AudioRouter, Player
from modules.content import Content

from . import theme


@dataclass
class Services:
    """页面共享的服务。"""
    cfg: dict
    content: Content
    router: AudioRouter
    player: Player
    nav: Callable[..., None] = lambda name, **kw: None  # nav("people", index=3)
    idle: object | None = None  # IdleWatcher：AI 页“正在想/正在说”时 pause()，结束后 resume()


class Page(QWidget):
    """所有页面的基类。切换进入时调用 on_enter(**kwargs)，离开时调用 on_leave()（必须停止动画/音频）。"""

    name = ""

    def __init__(self, services: Services, parent=None):
        super().__init__(parent)
        self.s = services
        self.setObjectName("page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)

    def on_enter(self, **kwargs):  # noqa: ARG002
        pass

    def on_leave(self):
        pass


class _ElidedLabel(QLabel):
    """单行标签：过长时末尾显示省略号，不会撑宽页面（JSON 文案长度不可控）。"""

    def __init__(self, text: str, obj_name: str):
        super().__init__()
        self.setObjectName(obj_name)
        self._full = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)
        self.setToolTip(text)

    def setText(self, text: str):  # noqa: N802
        self._full = text
        self._refresh()

    def text(self) -> str:
        return self._full

    def sizeHint(self):  # noqa: N802
        return QSize(self.fontMetrics().horizontalAdvance(self._full) + 4, super().sizeHint().height())

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._refresh()

    def _refresh(self):
        if self.wordWrap():  # 页面选择折行显示时不省略
            QLabel.setText(self, self._full)
            return
        QLabel.setText(self, self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, max(0, self.width())))


def header(title: str, subtitle: str = "") -> QWidget:
    """页面标题栏：左侧预留 SAFE 宽度给返回主页按钮，右侧预留 SAFE 宽度给音量按钮。"""
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(theme.SAFE, 0, theme.SAFE, 0)
    lay.setSpacing(12)
    t = _ElidedLabel(title, "title")
    # 标题按自然宽度占位（最多 560），只有超长时才省略；用样式表里的标题字号计算宽度
    tf = QFont()
    tf.setPixelSize(theme.FONT_TITLE)
    tf.setBold(True)
    t.setMinimumWidth(min(QFontMetrics(tf).horizontalAdvance(title) + 12, 560))
    t.setMaximumWidth(560)
    lay.addWidget(t)
    if subtitle:
        s = _ElidedLabel(subtitle, "subtitle")
        lay.addWidget(s, 1, Qt.AlignmentFlag.AlignBottom)
    lay.addStretch(1 if not subtitle else 0)
    w.setFixedHeight(theme.SAFE - 8)
    return w


def label(text: str, kind: str = "body", wrap: bool = True) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(kind)
    lb.setWordWrap(wrap)
    lb.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
    return lb


class PressableCard(QAbstractButton):
    """大触摸卡片：标题 + 副标题 + 可选图片；按下变金色并轻微内缩。"""

    def __init__(self, title: str, subtitle: str = "", image: Path | None = None, min_size: QSize = QSize(200, 120),
                 parent=None, title_px: int = theme.FONT_H2 + 4):
        super().__init__(parent)
        self._title, self._subtitle, self._title_px = title, subtitle, title_px
        self._pix = load_pixmap(image, 1024)
        self._cache = _ScaledCache()
        self.setMinimumSize(min_size)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def set_subtitle(self, text: str):
        if text != self._subtitle:
            self._subtitle = text
            self.update()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pressed = self.isDown()
        full = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        r = QRectF(full)
        if pressed:
            r = r.adjusted(4, 4, -4, -4)
        path = QPainterPath()
        path.addRoundedRect(r, theme.RADIUS, theme.RADIUS)
        if pressed:
            p.fillPath(path, QColor(theme.ACCENT))
        else:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, QColor(theme.CARD).lighter(115))
            g.setColorAt(1, QColor(theme.CARD))
            p.fillPath(path, g)
            p.setPen(QPen(QColor(theme.CARD_BORDER), 2))
            p.drawPath(path)
        text_rect = r.adjusted(20, 16, -20, -16)
        if not self._pix.isNull():
            p.save()
            p.setClipPath(path)
            # 按未按下时的尺寸缩放一次并复用（按下时的内缩由裁剪路径处理）
            img = self._cache.get(self._pix, full.size().toSize(), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            p.setOpacity(0.35 if not pressed else 0.15)
            p.drawPixmap(full.topLeft(), img)
            p.restore()
        fg = QColor(theme.BG) if pressed else QColor(theme.TEXT)
        sub = QColor(theme.BG) if pressed else QColor(theme.SUBTEXT)
        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom | Qt.TextFlag.TextWordWrap
        title_rect = QRectF(text_rect)
        if self._subtitle:
            fs = QFont(self.font())
            fs.setPixelSize(theme.FONT_SMALL + 1)
            sub_h = QFontMetrics(fs).boundingRect(text_rect.toRect(), int(align), self._subtitle).height()
            sub_h = min(sub_h, int(text_rect.height() / 2))
            p.setFont(fs)
            p.setPen(sub)
            p.save()
            p.setClipRect(QRectF(text_rect.left(), text_rect.bottom() - sub_h, text_rect.width(), sub_h))
            p.drawText(text_rect, align, self._subtitle)
            p.restore()
            title_rect.adjust(0, 0, 0, -(sub_h + 6))
        f = QFont(self.font())
        f.setPixelSize(self._title_px)
        f.setBold(True)
        p.setFont(f)
        p.setPen(fg)
        p.drawText(title_rect, align, self._title)
        p.end()


class HomeButton(QAbstractButton):
    """左上角“返回主页”悬浮按钮（64×64，热区覆盖整个控件）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(theme.MIN_TOUCH, theme.MIN_TOUCH)
        self.setToolTip("返回主页")
        self.setAccessibleName("返回主页")

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        p.setBrush(QColor(theme.ACCENT) if self.isDown() else QColor(theme.CARD))
        p.setPen(QPen(QColor(theme.ACCENT), 2))
        p.drawEllipse(r)
        c = r.center()
        s = r.width() * 0.22
        fg = QColor(theme.BG) if self.isDown() else QColor(theme.TEXT)
        p.setPen(QPen(fg, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        roof = QPainterPath(QPointF(c.x() - s * 1.3, c.y()))
        roof.lineTo(c.x(), c.y() - s * 1.2)
        roof.lineTo(c.x() + s * 1.3, c.y())
        p.drawPath(roof)
        p.drawRect(QRectF(c.x() - s * 0.9, c.y() - s * 0.1, s * 1.8, s * 1.3))
        p.end()


def load_pixmap(path: Path | None, max_side: int = 1280) -> QPixmap:
    """解码图片：超过 max_side 时在解码阶段就缩小（省内存与 CPU），并按 EXIF 方向旋转。"""
    if not path:
        return QPixmap()
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and max(size.width(), size.height()) > max_side:
        reader.setScaledSize(size.scaled(QSize(max_side, max_side), Qt.AspectRatioMode.KeepAspectRatio))
    img = reader.read()
    return QPixmap.fromImage(img) if not img.isNull() else QPixmap()


class _ScaledCache:
    """按目标尺寸缓存缩放结果，避免每次 paint 都做平滑缩放（ARM 板上很耗 CPU）。"""

    def __init__(self):
        self._key = None
        self._pix = QPixmap()

    def get(self, src: QPixmap, size: QSize, mode: Qt.AspectRatioMode) -> QPixmap:
        key = (src.cacheKey(), size.width(), size.height(), mode)
        if key != self._key:
            self._pix = src.scaled(size, mode, Qt.TransformationMode.SmoothTransformation)
            self._key = key
        return self._pix


class ImageBox(QWidget):
    """按比例显示图片；文件缺失时画占位图（标注“占位图”和说明文字）。"""

    MAX_SIDE = 1280

    def __init__(self, path: Path | None = None, placeholder: str = "", parent=None):
        super().__init__(parent)
        self._pix = QPixmap()
        self._cache = _ScaledCache()
        self._text = ""
        self.setMinimumSize(120, 90)
        self.set_image(path, placeholder)

    def set_image(self, path: Path | None, placeholder: str = ""):
        self._pix = load_pixmap(path, self.MAX_SIDE)
        self._text = placeholder
        self.update()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.setClipPath(path)
        if not self._pix.isNull():
            p.fillRect(r, QColor(theme.PANEL))
            img = self._cache.get(self._pix, self.size(), Qt.AspectRatioMode.KeepAspectRatio)
            p.drawPixmap(int((r.width() - img.width()) / 2), int((r.height() - img.height()) / 2), img)
        else:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, QColor(theme.IMG_TOP))
            g.setColorAt(1, QColor(theme.IMG_BOTTOM))
            p.fillRect(r, g)
            p.setPen(QPen(QColor(theme.CARD_BORDER), 1, Qt.PenStyle.DashLine))
            p.drawRoundedRect(r.adjusted(6, 6, -6, -6), 10, 10)
            f = QFont(self.font())
            f.setPixelSize(max(12, min(22, int(r.height() / 8))))
            p.setFont(f)
            p.setPen(QColor(theme.SUBTEXT))
            p.drawText(r.adjusted(12, 12, -12, -12), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       f"{self._text}\n【占位图】" if self._text else "【占位图】")
        p.end()


class NarrationButton(QAbstractButton):
    """音频解说按钮：播放 / 停止切换。文件缺失时禁用并显示“暂无解说”。"""

    stateChanged = Signal(bool)

    def __init__(self, services: Services, parent=None):
        super().__init__(parent)
        self.s = services
        self._path: Path | None = None
        self._playing = False
        self.setMinimumSize(180, theme.MIN_TOUCH)
        self.setMaximumHeight(theme.MIN_TOUCH)
        self._starting = False
        self.clicked.connect(self._toggle)
        self.s.player.started.connect(self._on_any_start)
        self.s.player.finished.connect(self._on_end)
        self.s.player.failed.connect(lambda _m: self._on_end())

    def set_audio(self, path: Path | None):
        self.stop()
        self._path = path
        self.setEnabled(path is not None)
        self.update()

    def stop(self):
        if self._playing:
            self.s.player.stop()
        self._set_playing(False)

    def _toggle(self):
        if self._playing:
            self.stop()
        elif self._path:
            self._starting = True
            ok = self.s.player.play(str(self._path))
            self._starting = False
            self._set_playing(ok)

    def _on_any_start(self):
        # 播放器是共享的：别的控件开始播放时，本按钮复位
        if not self._starting:
            self._set_playing(False)

    def _on_end(self):
        self._set_playing(False)

    def _set_playing(self, v: bool):
        if self._playing != v:
            self._playing = v
            self.stateChanged.emit(v)
        self.update()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        enabled = self.isEnabled()
        bg = QColor(theme.ACCENT) if (self.isDown() or self._playing) else QColor(theme.CARD if enabled else theme.PANEL)
        p.setBrush(bg)
        p.setPen(QPen(QColor(theme.CARD_BORDER if enabled else theme.PANEL), 1))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        fg = QColor(theme.BG) if (self.isDown() or self._playing) else QColor(theme.TEXT if enabled else theme.MUTED)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fg)
        ic = QRectF(r.left() + 20, r.center().y() - 11, 22, 22)
        if self._playing:
            p.drawRoundedRect(ic.adjusted(2, 2, -2, -2), 3, 3)
        else:
            tri = QPainterPath(ic.topLeft())
            tri.lineTo(ic.right(), ic.center().y())
            tri.lineTo(ic.bottomLeft())
            tri.closeSubpath()
            p.drawPath(tri)
        f = QFont(self.font())
        f.setPixelSize(theme.FONT_BODY)
        p.setFont(f)
        p.setPen(fg)
        text = "停止解说" if self._playing else ("播放解说" if enabled else "暂无解说")
        p.drawText(r.adjusted(54, 0, -12, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        p.end()


def vbox(*widgets, margins=(0, 0, 0, 0), spacing=theme.GAP) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    for w in widgets:
        if isinstance(w, int):
            lay.addStretch(w)
        else:
            lay.addWidget(w)
    return lay
