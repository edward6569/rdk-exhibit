"""时间线：横向可滑动的节点条（带时间轴），点击节点在页内打开详情。文字全部来自 data/timeline.json。"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QPushButton, QScrollArea, QScroller,
                               QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from modules.touch import enable_kinetic_scroll

from . import theme
from .widgets import ImageBox, NarrationButton, Page, header, label

CARD_W = 340        # 节点卡片宽度：约 2.8 张可见，提示可滑动
AXIS_H = 44         # 卡片上方时间轴区域高度
AXIS_Y = 22         # 时间轴线在条带中的 y
DRAG_SLOP = 40      # 按下到抬起移动超过此像素视为拖动（需大于 QScroller 的拖动阈值，避免轻点无反应）
FONT_YEAR = 40
FONT_CARD_TITLE = 24
FONT_CARD_SUMMARY = 17
FONT_DETAIL_BODY = 20


def _s(v) -> str:
    """JSON 值转显示文字（None/非字符串安全）。"""
    if v is None:
        return ""
    return str(v)


def _asset(services, rel):
    """资源路径；非字符串或缺失返回 None。"""
    return services.content.asset(rel) if isinstance(rel, str) and rel else None


def _elide_lines(text: str, px: int, width: int, max_lines: int) -> str:
    """把文字限制在 max_lines 行内（按给定字号和宽度折行），超出部分以省略号结尾。"""
    f = QFont()
    f.setPixelSize(px)
    fm = QFontMetrics(f)
    lines: list[str] = []
    cur = ""
    for ch in text.replace("\n", " "):
        if fm.horizontalAdvance(cur + ch) > width:
            lines.append(cur)
            cur = ch
            if len(lines) == max_lines:
                break
        else:
            cur += ch
    else:
        if cur:
            lines.append(cur)
        return "".join(lines) if len(lines) <= max_lines else text
    last = fm.elidedText(lines[max_lines - 1] + "……", Qt.TextElideMode.ElideRight, width)
    return "".join(lines[: max_lines - 1]) + last


def _px(lb, px: int, color: str | None = None, bold: bool = False):
    css = f"font-size: {px}px;"
    if color:
        css += f" color: {color};"
    if bold:
        css += " font-weight: bold;"
    lb.setStyleSheet(css)
    return lb


class NodeCard(QAbstractButton):
    """时间线节点：上方是轴上的圆点，下方是卡片（年份、缩略图、标题、摘要）。整块都是点击热区。"""

    def __init__(self, node: dict, services, parent=None):
        super().__init__(parent)
        self.setFixedWidth(CARD_W)
        self.setMinimumHeight(300)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._press_pos: QPointF | None = None
        self.moved = False  # 本次按下是否发生了拖动（或按下时列表仍在惯性滚动）
        self.busy_check = lambda: False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, AXIS_H + 14, 18, 16)
        lay.setSpacing(8)
        year = _px(label(_s(node.get("year")), "h2", wrap=False), FONT_YEAR, theme.ACCENT, bold=True)
        title_text = _s(node.get("title"))
        self.image = ImageBox(_asset(services, node.get("image")), title_text)
        self.image.setMinimumSize(120, 80)
        self.image.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        title = _px(label(title_text, "body"), FONT_CARD_TITLE, theme.TEXT, bold=True)
        # 卡片高度固定、列表不能竖向滚动：摘要最多 3 行，完整文字在详情页显示
        summary = _px(label(_elide_lines(_s(node.get("summary")), FONT_CARD_SUMMARY, CARD_W - 40, 3), "body"),
                      FONT_CARD_SUMMARY, theme.SUBTEXT)
        summary.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        lay.addWidget(year)
        lay.addWidget(self.image, 1)
        lay.addWidget(title)
        lay.addWidget(summary)
        # 子控件不吃鼠标事件，点击统一交给卡片本身
        for w in (year, self.image, title, summary):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAccessibleName(f"{_s(node.get('year'))} {title_text}")

    def mousePressEvent(self, ev):  # noqa: N802
        self._press_pos = ev.globalPosition()
        self.moved = bool(self.busy_check())
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):  # noqa: N802
        if self._press_pos is not None and (ev.globalPosition() - self._press_pos).manhattanLength() > DRAG_SLOP:
            self.moved = True
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):  # noqa: N802
        if self._press_pos is not None and (ev.globalPosition() - self._press_pos).manhattanLength() > DRAG_SLOP:
            self.moved = True
        super().mouseReleaseEvent(ev)

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pressed = self.isDown()
        cx = self.width() / 2
        # 轴上圆点 + 连接短线
        p.setPen(QPen(QColor(theme.ACCENT), 3))
        p.drawLine(QPointF(cx, AXIS_Y), QPointF(cx, AXIS_H + 4))
        p.setBrush(QColor(theme.ACCENT) if not pressed else QColor(theme.TEXT))
        p.setPen(QPen(QColor(theme.BG), 3))
        p.drawEllipse(QPointF(cx, AXIS_Y), 11, 11)
        # 卡片
        r = QRectF(2, AXIS_H + 2, self.width() - 4, self.height() - AXIS_H - 4)
        if pressed:
            r = r.adjusted(4, 4, -4, -4)
        path = QPainterPath()
        path.addRoundedRect(r, theme.RADIUS, theme.RADIUS)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        if pressed:
            g.setColorAt(0, QColor(theme.ACCENT_DARK))
            g.setColorAt(1, QColor(theme.CARD))
        else:
            g.setColorAt(0, QColor(theme.CARD).lighter(115))
            g.setColorAt(1, QColor(theme.CARD))
        p.fillPath(path, g)
        p.setPen(QPen(QColor(theme.ACCENT if pressed else theme.CARD_BORDER), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.end()


class Strip(QWidget):
    """横向节点条，背景画一条贯穿的时间轴。"""

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.CARD_BORDER), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(8, AXIS_Y), QPointF(self.width() - 8, AXIS_Y))
        # 末端箭头，表示时间方向
        x = self.width() - 8
        arrow = QPainterPath(QPointF(x - 14, AXIS_Y - 9))
        arrow.lineTo(x, AXIS_Y)
        arrow.lineTo(x - 14, AXIS_Y + 9)
        p.drawPath(arrow)
        p.end()


class TimelinePage(Page):
    name = "timeline"

    def __init__(self, services, parent=None):
        super().__init__(services, parent)
        data = services.content.load("timeline")
        if not isinstance(data, dict):
            data = {}
        nodes = data.get("nodes")
        self.nodes: list[dict] = [n for n in nodes if isinstance(n, dict)] if isinstance(nodes, list) else []
        self.index = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 8, 0, theme.MARGIN)
        root.setSpacing(4)
        root.addWidget(header(_s(data.get("title")) or "时间线", _s(data.get("subtitle"))))

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.list_view = self._build_list()
        self.detail_view = self._build_detail()
        self.stack.addWidget(self.list_view)
        self.stack.addWidget(self.detail_view)

    # ---------- 列表 ----------
    def _build_list(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.cards: list[NodeCard] = []
        self.scroll: QScrollArea | None = None

        if not self.nodes:
            lay.addStretch(1)
            e = _px(label("时间线内容正在准备中，敬请期待", "subtitle"), theme.FONT_H2, theme.SUBTEXT)
            e.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(e)
            lay.addStretch(1)
            return w

        hint = _px(label("←  左右滑动，点击节点查看详情  →", "muted", wrap=False), theme.FONT_BODY, theme.SUBTEXT)
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)

        strip = Strip()
        row = QHBoxLayout(strip)
        row.setContentsMargins(theme.MARGIN + 8, 0, theme.MARGIN + 40, 6)
        row.setSpacing(theme.GAP + 8)
        for i, node in enumerate(self.nodes):
            card = NodeCard(node, self.s)
            card.busy_check = self._scroller_busy
            card.clicked.connect(lambda _=False, idx=i, c=card: self._on_card(idx, c))
            row.addWidget(card)
            self.cards.append(card)

        sc = QScrollArea()
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        sc.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sc.setWidget(strip)
        enable_kinetic_scroll(sc)
        self.scroll = sc

        lay.addWidget(sc, 1)
        lay.addWidget(hint)
        return w

    def _scroller_busy(self) -> bool:
        if self.scroll is None:
            return False
        st = QScroller.scroller(self.scroll.viewport()).state()
        return st in (QScroller.State.Dragging, QScroller.State.Scrolling)

    def _on_card(self, idx: int, card: NodeCard):
        # 拖动滑动后松手不应误开详情
        if card.moved or self._scroller_busy():
            card.moved = False
            return
        self.show_detail(idx)

    # ---------- 详情 ----------
    def _build_detail(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(theme.MARGIN, 4, theme.MARGIN, 0)
        outer.setSpacing(theme.GAP - 4)

        body = QHBoxLayout()
        body.setSpacing(theme.GAP + 8)
        self.d_image = ImageBox(None, "")
        self.d_image.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        body.addWidget(self.d_image, 5)

        right = QVBoxLayout()
        right.setSpacing(8)
        self.d_date = _px(label("", "subtitle"), theme.FONT_H2, theme.ACCENT)
        self.d_title = _px(label("", "h2"), theme.FONT_TITLE + 4, theme.TEXT, bold=True)
        self.d_text = _px(label("", "body"), FONT_DETAIL_BODY, theme.TEXT)
        self.d_text.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        text_holder = QWidget()
        th = QVBoxLayout(text_holder)
        th.setContentsMargins(0, 0, 10, 0)
        th.addWidget(self.d_text)
        th.addStretch(1)
        self.d_scroll = QScrollArea()
        self.d_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.d_scroll.setWidgetResizable(True)
        self.d_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.d_scroll.setWidget(text_holder)
        enable_kinetic_scroll(self.d_scroll)
        self.narration = NarrationButton(self.s)
        self.narration.setFixedWidth(220)
        right.addWidget(self.d_date)
        right.addWidget(self.d_title)
        right.addWidget(self.d_scroll, 1)
        right.addWidget(self.narration, 0, Qt.AlignmentFlag.AlignLeft)
        body.addLayout(right, 6)
        outer.addLayout(body, 1)

        nav = QHBoxLayout()
        nav.setSpacing(theme.GAP)
        self.btn_prev = QPushButton("◀  上一个")
        self.btn_next = QPushButton("下一个  ▶")
        self.btn_back = QPushButton("返回时间线")
        for b in (self.btn_prev, self.btn_next, self.btn_back):
            b.setMinimumHeight(theme.MIN_TOUCH)
            b.setMinimumWidth(170)
            b.setStyleSheet(f"font-size: {theme.FONT_H2 - 2}px;")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.d_pos = _px(label("", "muted", wrap=False), theme.FONT_BODY, theme.SUBTEXT)
        self.d_pos.setAlignment(Qt.AlignmentFlag.AlignCenter)
        nav.addWidget(self.btn_prev)
        nav.addWidget(self.btn_next)
        nav.addStretch(1)
        nav.addWidget(self.d_pos)
        nav.addStretch(1)
        nav.addWidget(self.btn_back)
        outer.addLayout(nav)

        self.btn_prev.clicked.connect(lambda: self.show_detail(self.index - 1))
        self.btn_next.clicked.connect(lambda: self.show_detail(self.index + 1))
        self.btn_back.clicked.connect(self.show_list)
        return w

    def show_detail(self, idx: int):
        if not self.nodes:
            self.show_list()
            return
        idx = max(0, min(idx, len(self.nodes) - 1))
        self.index = idx
        node = self.nodes[idx]
        title = _s(node.get("title"))
        self.d_image.set_image(_asset(self.s, node.get("image")), title)
        date = _s(node.get("date")) or _s(node.get("year"))
        self.d_date.setText(date)
        self.d_date.setVisible(bool(date))
        self.d_title.setText(title)
        self.d_text.setText(_s(node.get("text")) or _s(node.get("summary")))
        self.d_scroll.verticalScrollBar().setValue(0)
        self.narration.set_audio(_asset(self.s, node.get("audio")))  # set_audio 会先停止当前解说
        self.btn_prev.setEnabled(idx > 0)
        self.btn_next.setEnabled(idx < len(self.nodes) - 1)
        self.d_pos.setText(f"{idx + 1} / {len(self.nodes)}")
        self.stack.setCurrentWidget(self.detail_view)

    def show_list(self):
        self.narration.stop()
        self.stack.setCurrentWidget(self.list_view)
        # 回到列表时让刚看过的节点可见
        if self.scroll is not None and 0 <= self.index < len(self.cards):
            self.scroll.ensureWidgetVisible(self.cards[self.index], theme.MARGIN, 0)

    # ---------- 生命周期 ----------
    def _stop_scrollers(self):
        for sc in (self.scroll, self.d_scroll):
            if sc is not None:
                QScroller.scroller(sc.viewport()).stop()

    def on_enter(self, **kwargs):
        self._stop_scrollers()
        self.narration.stop()
        self.index = 0
        for c in self.cards:
            c.moved = False
        if self.scroll is not None:
            self.scroll.horizontalScrollBar().setValue(0)
        idx = kwargs.get("index")
        if isinstance(idx, int) and self.nodes:
            self.show_detail(idx)
        else:
            self.stack.setCurrentWidget(self.list_view)

    def on_leave(self):
        self.narration.stop()
        self._stop_scrollers()
