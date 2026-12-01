"""人物页：23 位“两弹一星”功勋奖章获得者。

列表：可惯性滑动的肖像卡片网格（按 JSON 顺序），追授者右上角显示金色“追授”角标。
详情：左侧肖像 + 解说按钮，右侧姓名 / 年代与领域 / 可滑动正文，底部 上一位 · 下一位 · 返回列表。
全部展览文字来自 data/people.json；数据缺失时显示友好提示，不崩溃。
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QScroller, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from modules.touch import enable_kinetic_scroll

from . import theme
from .widgets import ImageBox, NarrationButton, Page, header, label, paint_card

CARD_MIN_W = 140
CARD_H = 200
CARD_SPACING = 12
MAX_COLS = 6
NAME_PX = 20
TEXT_PX = 20
DETAIL_PORTRAIT_W = 260
POSTHUMOUS_TEXT = "追授"


def _s(v) -> str:
    """把任意 JSON 值安全地转成展示用字符串。"""
    if v is None:
        return ""
    return v.strip() if isinstance(v, str) else str(v)


def _flag(v) -> bool:
    """严格解析是否追授：只认 true/1/"是"/"追授" 等明确取值，避免字符串 "false" 被当成真。"""
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v == 1
    if isinstance(v, str):
        return v.strip().lower() in ("true", "1", "yes", "y", "是", "追授")
    return False


def _people(data) -> list[dict]:
    if not isinstance(data, dict):
        return []
    people = data.get("people")
    if not isinstance(people, list):
        return []
    return [p for p in people if isinstance(p, dict)]


class Badge(QLabel):
    """金色“追授”角标。"""

    def __init__(self, text: str = POSTHUMOUS_TEXT, px: int = 15, parent=None):
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setStyleSheet(
            f"QLabel {{ background: {theme.ACCENT}; color: {theme.BG}; border-radius: 8px;"
            f" padding: 2px 10px; font-size: {px}px; font-weight: bold; }}")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.ensurePolished()
        self.adjustSize()


class Seal(QWidget):
    """姓名印章：方形朱红底 + 金色边框，四字从右列往左列竖读（三字名加“印”，两字名加“之印”）。"""

    SIDE = 56

    def __init__(self, parent=None):
        super().__init__(parent)
        self._chars = ""
        self.setFixedSize(self.SIDE, self.SIDE)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def set_name(self, name: str):
        name = (name or "").strip()
        if len(name) == 2:
            name += "之印"
        elif len(name) == 3:
            name += "印"
        self._chars = name if len(name) == 4 else ""
        self.setVisible(bool(self._chars))
        self.update()

    def paintEvent(self, _):  # noqa: N802
        if not self._chars:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setBrush(QColor(theme.BG_CENTER))
        p.setPen(QPen(QColor(theme.ACCENT), 2))
        p.drawRoundedRect(r, 4, 4)
        p.setPen(QPen(QColor(*theme.rgba(theme.ACCENT, 120)), 1))
        p.drawRoundedRect(r.adjusted(4, 4, -4, -4), 2, 2)
        f = QFont(self.font())
        f.setPixelSize(19)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(theme.ACCENT))
        inner = r.adjusted(6, 6, -6, -6)
        cw, ch = inner.width() / 2, inner.height() / 2
        # 第 1、2 字在右列，第 3、4 字在左列
        for i, c in enumerate(self._chars):
            col = 1 - i // 2
            row = i % 2
            p.drawText(QRectF(inner.left() + col * cw, inner.top() + row * ch, cw, ch), Qt.AlignmentFlag.AlignCenter, c)
        p.end()


class PersonCard(QAbstractButton):
    """肖像卡片：上方 ImageBox，下方姓名；按下时变金色。"""

    NAME_H = 44

    def __init__(self, name: str, image, posthumous: bool, parent=None):
        super().__init__(parent)
        self._name = name
        self.setMinimumSize(CARD_MIN_W, CARD_H)
        self.setFixedHeight(CARD_H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(name)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, self.NAME_H)
        self.img = ImageBox(image, "")
        self.img.setMinimumSize(80, 80)
        self.img.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(self.img)
        self.badge = Badge(px=14, parent=self) if posthumous else None

    def sizeHint(self):  # noqa: N802
        return QSize(CARD_MIN_W + 10, CARD_H)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        if self.badge is not None:
            self.badge.move(self.width() - 8 - self.badge.width() - 4, 8 + 4)
            self.badge.raise_()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        down = self.isDown()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, theme.RADIUS, theme.RADIUS)
        paint_card(p, path, down)
        f = QFont(self.font())
        f.setPixelSize(NAME_PX)
        f.setBold(True)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT))
        name_rect = QRectF(r.left() + 6, r.bottom() - self.NAME_H, r.width() - 12, self.NAME_H)
        text = QFontMetrics(f).elidedText(self._name, Qt.TextElideMode.ElideRight, int(name_rect.width()))
        p.drawText(name_rect, Qt.AlignmentFlag.AlignCenter, text)
        p.end()


class _GridHost(QWidget):
    """网格容器：按自身宽度自动决定列数（最多 6 列，卡片最小宽 140）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cards: list[PersonCard] = []
        self._cols = 0
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, theme.MARGIN)
        self.grid.setSpacing(CARD_SPACING)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)

    def set_cards(self, cards: list[PersonCard]):
        self.cards = cards
        self._cols = 0
        self._relayout()

    def _relayout(self):
        w = max(1, self.width())
        cols = max(2, min(MAX_COLS, (w + CARD_SPACING) // (CARD_MIN_W + CARD_SPACING)))
        if cols == self._cols:
            return
        self._cols = cols
        for c in self.cards:
            self.grid.removeWidget(c)
        for i in range(MAX_COLS):
            self.grid.setColumnStretch(i, 1 if i < cols else 0)
        for i, c in enumerate(self.cards):
            self.grid.addWidget(c, i // cols, i % cols)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._relayout()


class PeoplePage(Page):
    name = "people"

    def __init__(self, services, parent=None):
        super().__init__(services, parent)
        data = services.content.load("people")
        self.data = data if isinstance(data, dict) else {}
        self.people = _people(data)
        self.index = -1
        self._drag_moved = False
        self._prev_state = QScroller.State.Inactive
        self._press_scroll = 0

        self.stack = QStackedWidget(self)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.stack)
        self.list_view = self._build_list()
        self.detail_view = self._build_detail()
        self.stack.addWidget(self.list_view)
        self.stack.addWidget(self.detail_view)
        self.stack.setCurrentWidget(self.list_view)

    # ---------------- 列表 ----------------
    def _build_list(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(8)
        head = header(_s(self.data.get("title")) or "人物", _s(self.data.get("subtitle")), kicker="03 / PEOPLE")
        # 副标题可能较长：允许换行并可压缩，避免撑大窗口最小宽度
        for lb in head.findChildren(QLabel):
            if lb.objectName() == "subtitle":
                lb.setWordWrap(True)
                lb.setStyleSheet(f"QLabel {{ font-size: {theme.FONT_SMALL + 2}px; }}")
                hl = head.layout()
                if isinstance(hl, QHBoxLayout):
                    hl.setStretchFactor(lb, 100)  # 让副标题占满剩余宽度，避免过早折行
        lay.addWidget(head)

        if not self.people:
            self.list_scroll = None
            self.grid_host = None
            empty = label("暂无人物资料", "h2")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addStretch(1)
            lay.addWidget(empty)
            lay.addStretch(2)
            return w

        self.grid_host = _GridHost()
        cards = []
        for i, p in enumerate(self.people):
            card = PersonCard(_s(p.get("name")), self.s.content.asset(_s(p.get("image")) or None),
                              _flag(p.get("posthumous")))
            card.pressed.connect(self._on_card_pressed)
            card.clicked.connect(lambda _=False, idx=i: self._on_card_clicked(idx))
            cards.append(card)
        self.grid_host.set_cards(cards)

        self.list_scroll = QScrollArea()
        self.list_scroll.setWidgetResizable(True)
        self.list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.list_scroll.setWidget(self.grid_host)
        enable_kinetic_scroll(self.list_scroll)
        QScroller.scroller(self.list_scroll.viewport()).stateChanged.connect(self._on_scroll_state)

        wrap = QHBoxLayout()
        wrap.setContentsMargins(theme.MARGIN, 0, theme.MARGIN - 6, 0)
        wrap.addWidget(self.list_scroll)
        lay.addLayout(wrap, 1)
        return w

    def _on_scroll_state(self, state):
        if state in (QScroller.State.Dragging, QScroller.State.Scrolling):
            self._drag_moved = True
        elif state == QScroller.State.Pressed:
            # 惯性滚动中再按下 = 让列表停下，不算点击
            self._drag_moved = self._prev_state in (QScroller.State.Dragging, QScroller.State.Scrolling)
        self._prev_state = state

    def _on_card_pressed(self):
        if self.list_scroll is not None:
            self._press_scroll = self.list_scroll.verticalScrollBar().value()

    def _on_card_clicked(self, idx: int):
        if self.list_scroll is not None:
            sc = QScroller.scroller(self.list_scroll.viewport())
            moved = abs(self.list_scroll.verticalScrollBar().value() - self._press_scroll) > 4
            if self._drag_moved or moved or sc.state() in (QScroller.State.Dragging, QScroller.State.Scrolling):
                self._drag_moved = False
                return
        self.show_detail(idx)

    # ---------------- 详情 ----------------
    def _build_detail(self) -> QWidget:
        w = QWidget()
        root = QHBoxLayout(w)
        root.setContentsMargins(theme.MARGIN, theme.MARGIN, theme.MARGIN, theme.MARGIN)
        root.setSpacing(theme.GAP + 8)

        # 左列：顶部让出 SAFE 区，肖像 + 解说按钮
        left = QVBoxLayout()
        left.setContentsMargins(0, theme.SAFE - theme.MARGIN, 0, 0)
        left.setSpacing(theme.GAP)
        self.d_img = ImageBox(None, "")
        self.d_img.setFixedWidth(DETAIL_PORTRAIT_W)
        self.d_img.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        left.addWidget(self.d_img, 1)
        self.narr = NarrationButton(self.s)
        self.narr.setFixedWidth(DETAIL_PORTRAIT_W)
        left.addWidget(self.narr)
        root.addLayout(left)

        # 右列
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(10)

        name_row = QHBoxLayout()
        name_row.setContentsMargins(0, 0, theme.SAFE - theme.MARGIN, 0)  # 右上角留给音量按钮
        name_row.setSpacing(14)
        self.d_name = label("", "title", wrap=False)
        self.d_name.setStyleSheet(f"QLabel {{ font-size: {theme.FONT_TITLE + 8}px; }}")
        self.d_name.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.d_seal = Seal()
        name_row.addWidget(self.d_seal, 0, Qt.AlignmentFlag.AlignVCenter)
        name_row.addWidget(self.d_name, 0, Qt.AlignmentFlag.AlignVCenter)
        self.d_badge = Badge(px=17)
        name_row.addWidget(self.d_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        name_row.addStretch(1)
        self.d_pos = label("", "muted", wrap=False)
        self.d_pos.setStyleSheet(f"QLabel {{ {theme.num_css(20, 1)} color: {theme.ACCENT}; }}")
        name_row.addWidget(self.d_pos, 0, Qt.AlignmentFlag.AlignVCenter)
        right.addLayout(name_row)

        self.d_meta = label("", "h2")
        right.addWidget(self.d_meta)
        self.d_summary = label("", "subtitle")
        self.d_summary.setStyleSheet(f"QLabel {{ font-size: {theme.FONT_BODY + 1}px; }}")
        right.addWidget(self.d_summary)

        self.d_text = label("", "body")
        self.d_text.setTextFormat(Qt.TextFormat.PlainText)
        self.d_text.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.d_text.setStyleSheet(f"QLabel {{ font-size: {TEXT_PX}px; }}")
        text_host = QWidget()
        th = QVBoxLayout(text_host)
        th.setContentsMargins(0, 4, 12, 8)
        th.addWidget(self.d_text)
        th.addStretch(1)
        self.text_scroll = QScrollArea()
        self.text_scroll.setWidgetResizable(True)
        self.text_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.text_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.text_scroll.setWidget(text_host)
        enable_kinetic_scroll(self.text_scroll)
        right.addWidget(self.text_scroll, 1)

        btns = QHBoxLayout()
        btns.setSpacing(theme.GAP)
        self.b_prev = self._button("上一位")
        self.b_next = self._button("下一位")
        self.b_back = self._button("返回列表")
        self.b_prev.clicked.connect(lambda: self.show_detail(self.index - 1))
        self.b_next.clicked.connect(lambda: self.show_detail(self.index + 1))
        self.b_back.clicked.connect(self.show_list)
        btns.addWidget(self.b_prev)
        btns.addWidget(self.b_next)
        btns.addStretch(1)
        btns.addWidget(self.b_back)
        right.addLayout(btns)

        root.addLayout(right, 1)
        return w

    @staticmethod
    def _button(text: str) -> QPushButton:
        b = QPushButton(text)
        b.setMinimumSize(140, theme.MIN_TOUCH)
        b.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return b

    def show_detail(self, idx: int):
        if not self.people or not 0 <= idx < len(self.people):
            return
        self.narr.stop()
        self.index = idx
        p = self.people[idx]
        name = _s(p.get("name"))
        self.d_name.setText(name)
        self.d_seal.set_name(name)
        self.d_badge.setVisible(_flag(p.get("posthumous")))
        self.d_pos.setText(f"{idx + 1} / {len(self.people)}")
        meta = "　·　".join(x for x in (_s(p.get("years")), _s(p.get("field"))) if x)
        self.d_meta.setText(meta)
        self.d_meta.setVisible(bool(meta))
        summary = _s(p.get("summary"))
        self.d_summary.setText(summary)
        self.d_summary.setVisible(bool(summary))
        text = _s(p.get("text"))
        self.d_text.setText(text or "暂无介绍")
        self.d_img.set_image(self.s.content.asset(_s(p.get("image")) or None), name)
        self.narr.set_audio(self.s.content.asset(_s(p.get("audio")) or None))
        self.b_prev.setEnabled(idx > 0)
        self.b_next.setEnabled(idx < len(self.people) - 1)
        QScroller.scroller(self.text_scroll.viewport()).stop()
        self.text_scroll.verticalScrollBar().setValue(0)
        self.stack.setCurrentWidget(self.detail_view)

    def show_list(self):
        self.narr.stop()
        QScroller.scroller(self.text_scroll.viewport()).stop()
        self.stack.setCurrentWidget(self.list_view)

    # ---------------- 生命周期 ----------------
    def _stop_all(self):
        self.narr.stop()
        QScroller.scroller(self.text_scroll.viewport()).stop()
        if self.list_scroll is not None:
            QScroller.scroller(self.list_scroll.viewport()).stop()
        self._drag_moved = False

    def on_enter(self, **kwargs):
        self._stop_all()
        self.index = -1
        self.stack.setCurrentWidget(self.list_view)
        if self.list_scroll is not None:
            self.list_scroll.verticalScrollBar().setValue(0)
        idx = kwargs.get("index")
        if isinstance(idx, int):
            self.show_detail(idx)

    def on_leave(self):
        self._stop_all()
