"""展品页：列表（3×2 大卡片，可上下滑动）+ 详情（多图左右滑动、文字、音频解说）。

全部展览文字来自 data/exhibits.json：{title, subtitle, items:[{id, title, summary, text, images[], audio}]}。
"""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QScroller, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from modules.touch import enable_kinetic_scroll

from . import theme
from .widgets import ImageBox, NarrationButton, Page, header, label, paint_card

COLS = 3
CARD_MIN = QSize(260, 220)
DETAIL_TEXT_PX = theme.FONT_BODY + 3
CLICK_GUARD_S = 0.3  # 滑动结束后这段时间内的点击视为误触


def _s(v) -> str:
    """把任意 JSON 值安全地转成字符串。"""
    if v is None:
        return ""
    return v if isinstance(v, str) else str(v)


# ---------------------------------------------------------------- 列表卡片
class ExhibitCard(QAbstractButton):
    """展品卡片：上方缩略图（第一张图，缺图画占位），下方标题与简介。按下变金色并内缩。"""

    def __init__(self, title: str, summary: str, image: Path | None, parent=None, code: str = ""):
        super().__init__(parent)
        self._code = code
        self.setMinimumSize(CARD_MIN)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(title)

        self.thumb = ImageBox(image, title)
        self.thumb.setMinimumSize(100, 80)
        self.title_lb = QLabel(title)
        self.title_lb.setWordWrap(False)
        # 标题过长时裁切而不是把卡片撑宽（保证 1024 宽下不溢出）
        self.title_lb.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.sum_lb = QLabel(summary)
        self.sum_lb.setWordWrap(True)
        self.sum_lb.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.sum_lb.setVisible(bool(summary))
        if code:
            self.title_lb.setContentsMargins(0, 0, 52, 0)  # 右侧给编号让位
        for w in (self.thumb, self.title_lb, self.sum_lb):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._apply_colors(False)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(4)
        lay.addWidget(self.thumb, 1)
        lay.addWidget(self.title_lb)
        lay.addWidget(self.sum_lb)
        self.pressed.connect(lambda: self._apply_colors(True))
        self.released.connect(lambda: self._apply_colors(False))

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def _apply_colors(self, down: bool):  # noqa: ARG002  按下态由 paintEvent 的淡金色叠层表示，文字颜色不变
        self.title_lb.setStyleSheet(f"font-size: {theme.FONT_H2}px; font-weight: bold; color: {theme.TEXT};"
                                    " letter-spacing: 1px; background: transparent;")
        self.sum_lb.setStyleSheet(f"font-size: {theme.FONT_SMALL + 1}px; color: {theme.SUBTEXT}; background: transparent;")
        self.sum_lb.setMaximumHeight(int((theme.FONT_SMALL + 1) * 1.45 * 2) + 2)  # 简介最多约两行

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        down = self.isDown()
        path = QPainterPath()
        path.addRoundedRect(r, theme.RADIUS, theme.RADIUS)
        paint_card(p, path, down)
        if self._code:
            # 编号写在缩略图下沿右侧、标题行的右上方
            f = theme.num_font(13)
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
            p.setFont(f)
            p.setPen(QColor(theme.ACCENT))
            y = self.thumb.geometry().bottom() + 4
            p.drawText(QRectF(r.left(), y, r.width() - 14, 20),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop, self._code)
        p.end()


# ---------------------------------------------------------------- 轮播部件
class ArrowButton(QAbstractButton):
    """64×64 圆形箭头按钮（自绘，不依赖字体里的箭头字符）。direction: -1 左 / +1 右。"""

    def __init__(self, direction: int, parent=None):
        super().__init__(parent)
        self._dir = direction
        self.setFixedSize(theme.MIN_TOUCH, theme.MIN_TOUCH)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("上一张" if direction < 0 else "下一张")

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        down = self.isDown()
        p.setBrush(QColor(theme.ACCENT) if down else QColor(theme.CARD))
        p.setPen(QPen(QColor(theme.ACCENT if down else theme.CARD_BORDER), 2))
        p.drawEllipse(r)
        c = r.center()
        s = r.width() * 0.16
        fg = QColor(theme.BG) if down else QColor(theme.TEXT)
        p.setPen(QPen(fg, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        d = self._dir
        chev = QPainterPath(QPointF(c.x() - d * s * 0.6, c.y() - s * 1.4))
        chev.lineTo(c.x() + d * s * 0.8, c.y())
        chev.lineTo(c.x() - d * s * 0.6, c.y() + s * 1.4)
        p.drawPath(chev)
        p.end()


class PageDots(QWidget):
    """页码圆点（仅显示，不可点）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._n, self._cur = 0, 0
        self.setMinimumHeight(24)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def set_state(self, n: int, cur: int):
        self._n, self._cur = n, cur
        self.update()

    def paintEvent(self, _):  # noqa: N802
        if self._n <= 1:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        step = 26 if self._n * 26 <= self.width() else max(8, self.width() / self._n)
        x0 = (self.width() - step * (self._n - 1)) / 2
        cy = self.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(self._n):
            on = i == self._cur
            p.setBrush(QColor(theme.ACCENT if on else theme.CARD_BORDER))
            rad = 7 if on else 5
            p.drawEllipse(QPointF(x0 + i * step, cy), rad, rad)
        p.end()


class SwipeImage(ImageBox):
    """可横向滑动的图片：手指左滑 → swiped(+1)，右滑 → swiped(-1)。"""

    swiped = Signal(int)

    def __init__(self, parent=None):
        super().__init__(None, "", parent)
        self._start: QPointF | None = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.MouseButton.LeftButton:
            self._start = ev.position()
        ev.accept()

    def mouseMoveEvent(self, ev):  # noqa: N802
        ev.accept()

    def mouseReleaseEvent(self, ev):  # noqa: N802
        start, self._start = self._start, None
        ev.accept()
        if start is None:
            return
        d = ev.position() - start
        if abs(d.x()) >= max(48.0, self.width() * 0.08) and abs(d.x()) > abs(d.y()) * 1.2:
            self.swiped.emit(1 if d.x() < 0 else -1)

    def cancel(self):
        self._start = None


class Carousel(QWidget):
    """图片轮播：滑动 + 左右箭头 + 页码圆点；只有一张图时隐藏控制条。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._paths: list[Path | None] = []
        self._caption = ""
        self._i = 0
        self.image = SwipeImage()
        self.image.swiped.connect(self.step)
        self.prev_btn = ArrowButton(-1)
        self.next_btn = ArrowButton(1)
        self.prev_btn.clicked.connect(lambda: self.step(-1))
        self.next_btn.clicked.connect(lambda: self.step(1))
        self.dots = PageDots()
        self.counter = label("", "muted", wrap=False)
        self.counter.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.controls = QWidget()
        cl = QHBoxLayout(self.controls)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(8)
        mid = QVBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(0)
        mid.addWidget(self.dots)
        mid.addWidget(self.counter)
        cl.addWidget(self.prev_btn)
        cl.addLayout(mid, 1)
        cl.addWidget(self.next_btn)
        self.controls.setFixedHeight(theme.MIN_TOUCH)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(self.image, 1)
        lay.addWidget(self.controls)

    def set_images(self, paths: list[Path | None], caption: str):
        self._paths = paths or [None]
        self._caption = caption
        self._i = 0
        self.image.cancel()
        multi = len(self._paths) > 1
        self.controls.setVisible(multi)
        self._refresh()

    def step(self, d: int):
        n = len(self._paths)
        if n <= 1:
            return
        self._i = (self._i + d) % n
        self._refresh()

    def _refresh(self):
        n = len(self._paths)
        ph = self._caption if n <= 1 else f"{self._caption}  {self._i + 1}/{n}"
        self.image.set_image(self._paths[self._i], ph)
        self.dots.set_state(n, self._i)
        self.counter.setText(f"{self._i + 1} / {n}" if n > 1 else "")


# ---------------------------------------------------------------- 页面
class ExhibitsPage(Page):
    name = "exhibits"

    def __init__(self, services, parent=None):
        super().__init__(services, parent)
        data = services.content.load("exhibits")
        if not isinstance(data, dict):
            data = {}
        raw = data.get("items")
        self.items: list[dict] = [it for it in raw if isinstance(it, dict)] if isinstance(raw, list) else []
        self._index = -1
        self._last_scroll_motion = 0.0
        self._moving = False

        self.head = header(_s(data.get("title")) or "展品", _s(data.get("subtitle")), kicker="02 / EXHIBITS")
        self._head_sub = self.head.findChild(QLabel, "subtitle")

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_list())
        self.stack.addWidget(self._build_detail())

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 8, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.head)
        root.addWidget(self.stack, 1)

    # ---- 列表 ----
    def _build_list(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(theme.MARGIN, 0, theme.MARGIN, theme.MARGIN)
        lay.setSpacing(0)
        if not self.items:
            self.list_scroll = None
            lay.addStretch(1)
            empty = label("暂无展品内容，敬请期待", "title")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(empty)
            lay.addStretch(1)
            return w

        inner = QWidget()
        grid = QGridLayout(inner)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(theme.GAP)
        for i, it in enumerate(self.items):
            imgs = it.get("images")
            first = imgs[0] if isinstance(imgs, list) and imgs else None
            card = ExhibitCard(_s(it.get("title")) or "展品", _s(it.get("summary")),
                               self.s.content.asset(_s(first)) if first else None, code=f"NO.{i + 1:02d}")
            card.clicked.connect(lambda _=False, idx=i: self._on_card(idx))
            grid.addWidget(card, i // COLS, i % COLS)
        for c in range(COLS):
            grid.setColumnStretch(c, 1)

        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sc.setWidget(inner)
        enable_kinetic_scroll(sc)
        QScroller.scroller(sc.viewport()).stateChanged.connect(self._on_list_scroll_state)
        self.list_scroll = sc
        lay.addWidget(sc, 1)
        return w

    def _on_list_scroll_state(self, state):
        # 记录最近一次“拖动/惯性滚动”的时间，松手后短时间内的 clicked 视为滑动误触
        if state in (QScroller.State.Dragging, QScroller.State.Scrolling):
            self._moving = True
            self._last_scroll_motion = time.monotonic()
        elif state == QScroller.State.Inactive and self._moving:
            self._moving = False
            self._last_scroll_motion = time.monotonic()

    def _list_busy(self) -> bool:
        if self.list_scroll is None:
            return False
        st = QScroller.scroller(self.list_scroll.viewport()).state()
        if st in (QScroller.State.Dragging, QScroller.State.Scrolling):
            return True
        return time.monotonic() - self._last_scroll_motion < CLICK_GUARD_S

    def _on_card(self, idx: int):
        if self._list_busy():  # 拖动滚动后的松手不算点击
            return
        self.show_detail(idx)

    # ---- 详情 ----
    def _build_detail(self) -> QWidget:
        w = QWidget()
        self.carousel = Carousel()
        self.carousel.setMinimumSize(300, 260)

        self.d_title = label("", "h2")
        self.d_counter = label("", "muted", wrap=False)
        self.d_text = QLabel()
        self.d_text.setWordWrap(True)
        self.d_text.setTextFormat(Qt.TextFormat.PlainText)
        self.d_text.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.d_text.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.d_text.setStyleSheet(f"font-size: {DETAIL_TEXT_PX}px; color: {theme.TEXT}; background: transparent;")
        self.d_text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        text_inner = QWidget()
        tl = QVBoxLayout(text_inner)
        tl.setContentsMargins(0, 0, 8, 0)
        tl.setSpacing(0)
        tl.addWidget(self.d_text)
        tl.addStretch(1)
        self.text_scroll = QScrollArea()
        self.text_scroll.setWidgetResizable(True)
        self.text_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.text_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.text_scroll.setWidget(text_inner)
        enable_kinetic_scroll(self.text_scroll)

        self.narration = NarrationButton(self.s)
        self.narration.setMinimumWidth(200)

        self.prev_btn = QPushButton("上一个")
        self.next_btn = QPushButton("下一个")
        self.back_btn = QPushButton("返回列表")
        for b in (self.prev_btn, self.next_btn, self.back_btn):
            b.setMinimumSize(96, theme.MIN_TOUCH)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.back_btn.setStyleSheet(f"QPushButton {{ border-color: {theme.ACCENT}; }}")
        self.prev_btn.clicked.connect(lambda: self._step_item(-1))
        self.next_btn.clicked.connect(lambda: self._step_item(1))
        self.back_btn.clicked.connect(self.show_list)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_row.addWidget(self.d_title, 1)
        title_row.addWidget(self.d_counter, 0, Qt.AlignmentFlag.AlignTop)

        nav = QHBoxLayout()
        nav.setSpacing(10)
        nav.addWidget(self.prev_btn)
        nav.addWidget(self.next_btn)
        nav.addWidget(self.back_btn)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(10)
        right.addLayout(title_row)
        right.addWidget(self.text_scroll, 1)
        right.addWidget(self.narration, 0, Qt.AlignmentFlag.AlignLeft)
        right.addLayout(nav)

        body = QHBoxLayout(w)
        body.setContentsMargins(theme.MARGIN, 0, theme.MARGIN, theme.MARGIN)
        body.setSpacing(theme.GAP + 4)
        body.addWidget(self.carousel, 54)
        body.addLayout(right, 46)
        return w

    def show_detail(self, idx: int):
        if not self.items:
            return
        idx = max(0, min(idx, len(self.items) - 1))
        self._index = idx
        it = self.items[idx]
        title = _s(it.get("title")) or "展品"
        imgs = it.get("images")
        paths = [self.s.content.asset(_s(p)) for p in imgs if p] if isinstance(imgs, list) else []
        self.carousel.set_images(paths, title)
        self.d_title.setText(title)
        n = len(self.items)
        self.d_counter.setText(f"{idx + 1} / {n}")
        self.d_text.setText(_s(it.get("text")) or _s(it.get("summary")) or "暂无介绍文字")
        self.text_scroll.verticalScrollBar().setValue(0)
        QScroller.scroller(self.text_scroll.viewport()).stop()
        self.narration.set_audio(self.s.content.asset(_s(it.get("audio"))) if it.get("audio") else None)
        self.prev_btn.setEnabled(idx > 0)
        self.next_btn.setEnabled(idx < n - 1)
        if self._head_sub is not None:
            self._head_sub.hide()
        self.stack.setCurrentIndex(1)

    def _step_item(self, d: int):
        j = self._index + d
        if 0 <= j < len(self.items):
            self.show_detail(j)

    def show_list(self):
        self.narration.stop()
        self.carousel.image.cancel()
        self._index = -1
        if self._head_sub is not None:
            self._head_sub.show()
        self.stack.setCurrentIndex(0)

    # ---- 页面生命周期 ----
    def on_enter(self, **kwargs):
        self.show_list()
        if self.list_scroll is not None:
            QScroller.scroller(self.list_scroll.viewport()).stop()
            self.list_scroll.verticalScrollBar().setValue(0)
        self._last_scroll_motion = 0.0
        # 支持从其它页面直接跳到某件展品：nav("exhibits", index=2) 或 nav("exhibits", id="yumin")
        idx = kwargs.get("index")
        ex_id = kwargs.get("id")
        if ex_id is not None:
            idx = next((i for i, it in enumerate(self.items) if it.get("id") == ex_id), None)
        if isinstance(idx, int) and 0 <= idx < len(self.items):
            self.show_detail(idx)

    def on_leave(self):
        self.narration.stop()
        self.carousel.image.cancel()
        QScroller.scroller(self.text_scroll.viewport()).stop()
        if self.list_scroll is not None:
            QScroller.scroller(self.list_scroll.viewport()).stop()
