"""游戏 1：科学家猜猜乐（记忆翻牌配对）。

4×3 共 12 张卡、6 对：每对是同一位元勋的“照片卡”和“姓名卡”。每局从 data/games.json 的人物名单里随机抽 6 位。
点击翻牌；两张配对成功则保持翻开并显示成就标签，失败 800 ms 后翻回。全部配对后显示步数和用时。
"""
from __future__ import annotations

import logging
import math
import random

from PySide6.QtCore import QElapsedTimer, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QFrame, QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from .. import theme
from ..widgets import Page, header, label, load_pixmap
from .common import big_button, play_sfx, section, text

log = logging.getLogger(__name__)

COLS, ROWS = 4, 3
FLIP_MS = 220
MISS_DELAY_MS = 800


class MemoryCard(QAbstractButton):
    """一张卡片。kind 为 "photo" 或 "name"；person 含 name/field/tag 与已解码的 pix。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.kind = "photo"
        self.person: dict = {}
        self.face_up = False
        self.matched = False
        self._shown_up = False   # 当前画的是正面还是背面（翻转动画过半时切换）
        self._t = 1.0            # 翻转进度 0→1
        self._cache_key = None
        self._cache = QPixmap()
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(FLIP_MS)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._on_anim)
        self.setMinimumSize(QSize(120, 100))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def setup(self, kind: str, person: dict):
        self._anim.stop()
        self.kind, self.person = kind, person
        self.face_up = self.matched = self._shown_up = False
        self._t = 1.0
        self._cache_key = None
        self.update()

    @property
    def key(self) -> str:
        return self.person.get("id", "")

    def flip(self, up: bool, animate: bool = True):
        if up == self.face_up:
            return
        self.face_up = up
        if animate:
            self._anim.stop()
            self._anim.start()
        else:
            self._shown_up = up
            self._t = 1.0
            self.update()

    def set_matched(self):
        self.matched = True
        self.update()

    def _on_anim(self, v):
        self._t = float(v)
        if self._t >= 0.5:
            self._shown_up = self.face_up
        self.update()

    def _photo(self, size: QSize) -> QPixmap:
        src = self.person.get("pix")
        if not isinstance(src, QPixmap) or src.isNull():
            return QPixmap()
        key = (src.cacheKey(), size.width(), size.height())
        if key != self._cache_key:
            scaled = src.scaled(size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                Qt.TransformationMode.SmoothTransformation)
            # 水平居中、垂直偏上裁剪（人像的脸一般在上半部分）
            x = (scaled.width() - size.width()) // 2
            y = int((scaled.height() - size.height()) * 0.3)
            self._cache = scaled.copy(x, y, size.width(), size.height())
            self._cache_key = key
        return self._cache

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        full = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        # 翻转：绕竖轴缩放宽度
        sx = abs(1.0 - 2.0 * self._t) if self._anim.state() == QVariantAnimation.State.Running else 1.0
        w = max(1.0, full.width() * sx)
        r = QRectF(full.center().x() - w / 2, full.top(), w, full.height())
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        if not self._shown_up:
            self._paint_back(p, r, path)
        elif self.kind == "photo":
            self._paint_photo(p, r, full, path)
        else:
            self._paint_name(p, r, path)
        p.end()

    def _paint_back(self, p: QPainter, r: QRectF, path: QPainterPath):
        # 牌背：半透明深红 + 金色细描边，中间一圈“轨道”环绕五角星
        p.fillPath(path, QColor(*theme.rgba(theme.BG_EDGE, 130)))
        if self.isDown():
            p.fillPath(path, QColor(*theme.rgba(theme.ACCENT, 60)))
        p.setPen(QPen(QColor(*theme.rgba(theme.ACCENT, 140)), 1.5))
        p.drawPath(path)
        if r.width() < 40:
            return
        c0 = r.center()
        orbit = min(r.width(), r.height()) * 0.30
        p.setPen(QPen(QColor(*theme.rgba(theme.ACCENT, 90)), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(c0, orbit, orbit)
        p.setPen(QPen(QColor(*theme.rgba(theme.ACCENT, 60)), 1))
        p.drawEllipse(c0, orbit * 1.35, orbit * 0.55)
        # 中间一颗五角星
        c = r.center()
        rad = min(r.width(), r.height()) * 0.18
        star = QPainterPath()
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5
            rr = rad if i % 2 == 0 else rad * 0.42
            x, y = c.x() + rr * math.cos(a), c.y() + rr * math.sin(a)
            if i == 0:
                star.moveTo(x, y)
            else:
                star.lineTo(x, y)
        star.closeSubpath()
        p.fillPath(star, QColor(theme.ACCENT))

    def _paint_photo(self, p: QPainter, r: QRectF, full: QRectF, path: QPainterPath):
        p.fillPath(path, QColor(theme.PANEL))
        pix = self._photo(full.size().toSize())
        if not pix.isNull():
            p.save()
            p.setClipPath(path)
            sx = r.width() / full.width()
            p.translate(r.left(), r.top())
            p.scale(sx, 1.0)
            p.drawPixmap(0, 0, pix)
            p.restore()
        else:
            p.setPen(QColor(theme.MUTED))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, "暂无照片")
        if self.matched and r.width() > 60:
            band = QRectF(r.left(), r.bottom() - 52, r.width(), 52)
            bp = QPainterPath()
            bp.addRect(band)
            p.save()
            p.setClipPath(path)
            p.fillPath(bp, QColor(*theme.rgba(theme.PANEL, 225)))
            p.restore()
            self._text(p, band.adjusted(6, 2, -6, -26), self.person.get("name", ""), theme.FONT_BODY, theme.ACCENT, True)
            self._text(p, band.adjusted(6, 24, -6, -2), self.person.get("tag", ""), theme.FONT_SMALL, theme.TEXT)
        self._border(p, path)

    def _paint_name(self, p: QPainter, r: QRectF, path: QPainterPath):
        p.fillPath(path, QColor(*theme.rgba(theme.BG_EDGE, 130)))
        if r.width() > 60:
            name_box = QRectF(r.left() + 6, r.top(), r.width() - 12, r.height() * (0.5 if self.matched else 0.62))
            self._text(p, name_box, self.person.get("name", ""), 34, theme.ACCENT, True, Qt.AlignmentFlag.AlignBottom)
            if self.matched:
                self._text(p, QRectF(r.left() + 8, r.top() + r.height() * 0.54, r.width() - 16, r.height() * 0.42),
                           self.person.get("tag", ""), theme.FONT_BODY, theme.TEXT, wrap=True,
                           valign=Qt.AlignmentFlag.AlignTop)
            else:
                self._text(p, QRectF(r.left() + 6, r.top() + r.height() * 0.66, r.width() - 12, 28),
                           self.person.get("field", ""), theme.FONT_SMALL, theme.SUBTEXT)
        self._border(p, path)

    def _border(self, p: QPainter, path: QPainterPath):
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(theme.ACCENT) if self.matched else QColor(*theme.rgba(theme.ACCENT, 140)),
                      3 if self.matched else 1.5))
        p.drawPath(path)

    @staticmethod
    def _text(p: QPainter, r: QRectF, s: str, px: int, color: str, bold: bool = False,
              valign=Qt.AlignmentFlag.AlignVCenter, wrap: bool = False):
        f = QFont(p.font())
        f.setPixelSize(px)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QColor(color))
        flags = Qt.AlignmentFlag.AlignHCenter | valign
        if wrap:
            flags |= Qt.TextFlag.TextWordWrap
            p.drawText(r, flags, s)
        else:
            p.drawText(r, flags, p.fontMetrics().elidedText(s, Qt.TextElideMode.ElideRight, int(r.width())))


class _ResultOverlay(QWidget):
    """全部配对后盖在卡片上的结算面板。"""

    again = Signal()
    back = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(f"background: rgba{theme.rgba(theme.BG, 190)};")
        outer = QVBoxLayout(self)
        outer.addStretch(1)
        box = QFrame()
        box.setObjectName("resultBox")
        box.setStyleSheet(f"QFrame#resultBox {{ background: {theme.PANEL}; border: 3px solid {theme.ACCENT};"
                          f" border-radius: 20px; }} QLabel {{ background: transparent; }}")
        box.setFixedWidth(520)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(32, 24, 32, 24)
        lay.setSpacing(12)
        self.title = label("全部配对成功！", "title")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setStyleSheet(f"color: {theme.ACCENT}; font-size: 34px; font-weight: bold;")
        self.detail = label("", "h2")
        self.detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail.setStyleSheet(f"color: {theme.TEXT};")
        btns = QHBoxLayout()
        btns.setSpacing(theme.GAP)
        a = big_button("再玩一次", primary=True)
        a.clicked.connect(self.again)
        b = big_button("换个游戏")
        b.clicked.connect(self.back)
        btns.addWidget(a)
        btns.addWidget(b)
        lay.addWidget(self.title)
        lay.addWidget(self.detail)
        lay.addSpacing(8)
        lay.addLayout(btns)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(box)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)
        self.hide()

    def show_result(self, steps: int, seconds: int):
        self.detail.setText(f"共 {steps} 步　用时 {seconds // 60}:{seconds % 60:02d}")
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()


class MemoryGamePage(Page):
    name = "game_memory"

    def __init__(self, services, parent=None):
        super().__init__(services, parent)
        cfg = section(services.content.load("games"), "memory")
        self._pairs = max(2, min(6, int(cfg.get("pairs", 6)) if isinstance(cfg.get("pairs"), int) else 6))
        self._pool = self._load_pool(cfg)

        self.board = QWidget()
        grid = QGridLayout(self.board)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(12)
        self.cards: list[MemoryCard] = []
        for i in range(COLS * ROWS):
            c = MemoryCard()
            c.clicked.connect(lambda _=False, c=c: self._on_card(c))
            grid.addWidget(c, i // COLS, i % COLS)
            self.cards.append(c)

        side = QVBoxLayout()
        side.setSpacing(12)
        self.steps_lbl = label("", "h2")
        self.time_lbl = label("", "body")
        self.pairs_lbl = label("", "body")
        for w in (self.steps_lbl, self.time_lbl, self.pairs_lbl):
            side.addWidget(w)
        side.addWidget(label("照片和名字属于同一位科学家，就是一对。", "muted"))
        side.addStretch(1)
        restart = big_button("重新开始")
        restart.clicked.connect(self.new_game)
        back = big_button("换个游戏")
        back.clicked.connect(lambda: self.s.nav("games"))
        side.addWidget(restart)
        side.addWidget(back)
        side_w = QWidget()
        side_w.setFixedWidth(210)
        side_w.setLayout(side)

        body = QHBoxLayout()
        body.setContentsMargins(theme.MARGIN, 0, theme.MARGIN, 0)
        body.setSpacing(theme.GAP)
        body.addWidget(self.board, 1)
        body.addWidget(side_w)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, theme.MARGIN)
        root.setSpacing(8)
        root.addWidget(header(text(cfg.get("title"), "科学家猜猜乐"),
                              text(cfg.get("subtitle"), "翻开两张卡片，把照片和名字配成一对"), kicker="06-1 / MEMORY"))
        root.addLayout(body, 1)

        self.overlay = _ResultOverlay(self.board)
        self.overlay.again.connect(self.new_game)
        self.overlay.back.connect(lambda: self.s.nav("games"))

        self._first: MemoryCard | None = None
        self._pending: tuple[MemoryCard, MemoryCard] | None = None
        self._miss = QTimer(self)
        self._miss.setSingleShot(True)
        self._miss.timeout.connect(self._flip_back)
        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._update_stats)
        self._clock = QElapsedTimer()
        self.steps = 0
        self.matched = 0

    def _load_pool(self, cfg: dict) -> list[dict]:
        people = self.s.content.load("people")
        by_id = {}
        if isinstance(people, dict) and isinstance(people.get("people"), list):
            by_id = {p.get("id"): p for p in people["people"] if isinstance(p, dict)}
        pool = []
        for e in cfg.get("people", []) if isinstance(cfg.get("people"), list) else []:
            if not isinstance(e, dict) or e.get("id") not in by_id:
                continue
            p = by_id[e["id"]]
            path = self.s.content.asset(p.get("image"))
            if path is None:  # 没有照片的人物不进游戏
                continue
            pool.append({"id": e["id"], "name": text(p.get("name")), "field": text(p.get("field")),
                         "tag": text(e.get("tag"), text(p.get("field"))), "path": path})
        if len(pool) < 2:
            log.error("科学家猜猜乐：可用人物不足（%d 位），请检查 data/games.json", len(pool))
        return pool

    # ---- 一局 ----
    def new_game(self):
        self._miss.stop()
        self._tick.stop()
        self.overlay.hide()
        self._first = self._pending = None
        self.steps = self.matched = 0
        self._clock.invalidate()
        n = min(self._pairs, len(self._pool))
        chosen = random.sample(self._pool, n)
        for person in chosen:
            if "pix" not in person:
                person["pix"] = load_pixmap(person["path"], 480)
        deck = [("photo", p) for p in chosen] + [("name", p) for p in chosen]
        random.shuffle(deck)
        for i, c in enumerate(self.cards):
            if i < len(deck):
                c.setup(*deck[i])
                c.setVisible(True)
            else:
                c.setVisible(False)
        self._total = n
        self._update_stats()

    def _on_card(self, c: MemoryCard):
        if self._pending is not None or c.face_up or c.matched:
            return
        if not self._clock.isValid():
            self._clock.start()
            self._tick.start()
        c.flip(True)
        if self._first is None:
            self._first = c
            return
        a, self._first = self._first, None
        self.steps += 1
        if a.key == c.key:
            a.set_matched()
            c.set_matched()
            self.matched += 1
            if self.matched >= self._total:
                self._tick.stop()
                play_sfx(self.s, "win")
                self._update_stats()
                QTimer.singleShot(FLIP_MS + 300, self._show_win)
                return
            play_sfx(self.s, "match")
        else:
            play_sfx(self.s, "miss")
            self._pending = (a, c)
            self._miss.start(FLIP_MS + MISS_DELAY_MS)
        self._update_stats()

    def _flip_back(self):
        if self._pending:
            for c in self._pending:
                c.flip(False)
        self._pending = None

    def _seconds(self) -> int:
        return int(self._clock.elapsed() / 1000) if self._clock.isValid() else 0

    def _show_win(self):
        if self.matched >= self._total and self.isVisible():
            self.overlay.show_result(self.steps, self._seconds())

    def _update_stats(self):
        s = self._seconds()
        self.steps_lbl.setText(f"步数　{self.steps}")
        self.time_lbl.setText(f"用时　{s // 60}:{s % 60:02d}")
        self.pairs_lbl.setText(f"已配对　{self.matched} / {getattr(self, '_total', 0)}")

    # ---- 页面生命周期 ----
    def on_enter(self, **kwargs):
        self.new_game()

    def on_leave(self):
        self._miss.stop()
        self._tick.stop()

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        if self.overlay.isVisible():
            self.overlay.setGeometry(self.board.rect())
