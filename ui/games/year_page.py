"""游戏 2：历史时刻猜猜猜（数字炸弹猜年份）。

答案从时间线（data/timeline.json）的关键年份里随机选一个。玩家用 −5/−1/+1/+5 大按钮调整年份后提交，
系统提示“早了 / 晚了”并缩小范围；猜中后显示该年份的事件。不使用系统键盘和文本输入框。
"""
from __future__ import annotations

import logging
import random

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QStackedWidget, QVBoxLayout, QWidget

from modules.touch import enable_kinetic_scroll

from .. import theme
from ..widgets import ImageBox, Page, header, label
from .common import big_button, play_sfx, section, text

log = logging.getLogger(__name__)


def _year(v) -> int | None:
    try:
        return int(str(v).strip()[:4])
    except (TypeError, ValueError):
        return None


class YearGamePage(Page):
    name = "game_year"

    def __init__(self, services, parent=None):
        super().__init__(services, parent)
        cfg = section(services.content.load("games"), "year")
        self.events = self._load_events(cfg)
        years = [e["year"] for e in self.events] or [1964]
        lo = cfg.get("min") if isinstance(cfg.get("min"), int) else 1955
        hi = cfg.get("max") if isinstance(cfg.get("max"), int) else 1975
        self.min_year, self.max_year = min(lo, min(years)), max(hi, max(years))

        # ---- 猜年份面板 ----
        play = QWidget()
        pl = QVBoxLayout(play)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(12)
        self.range_lbl = label("", "h2")
        self.range_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.year_lbl = label("", "title")
        self.year_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.year_lbl.setFixedHeight(130)
        self.year_lbl.setStyleSheet(f"{theme.num_css(112, 4)} color: {theme.ACCENT};"
                                    f" background: {theme.CARD_CSS}; border: 1px solid {theme.CARD_BORDER_CSS};"
                                    f" border-radius: 20px;")
        steps = QHBoxLayout()
        steps.setSpacing(theme.GAP)
        self.step_btns = []
        for d in (-5, -1, 1, 5):
            b = big_button(f"{d:+d}".replace("-", "−"), px=30, height=80)
            b.clicked.connect(lambda _=False, d=d: self._adjust(d))
            steps.addWidget(b)
            self.step_btns.append(b)
        self.submit = big_button("提　交", primary=True, px=28, height=80)
        self.submit.clicked.connect(self._guess)
        self.feedback = label("", "h2")
        self.feedback.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.feedback.setFixedHeight(36)
        pl.addWidget(self.range_lbl)
        pl.addWidget(self.year_lbl)
        pl.addLayout(steps)
        pl.addWidget(self.submit)
        pl.addWidget(self.feedback)
        pl.addStretch(1)

        # ---- 猜中后的事件面板 ----
        done = QFrame()
        done.setObjectName("doneBox")
        done.setStyleSheet(f"QFrame#doneBox {{ background: {theme.PANEL}; border: 3px solid {theme.ACCENT};"
                           f" border-radius: 20px; }} QLabel {{ background: transparent; }}")
        dl = QHBoxLayout(done)
        dl.setContentsMargins(16, 16, 16, 16)
        dl.setSpacing(theme.GAP)
        self.ev_img = ImageBox()
        self.ev_img.setFixedWidth(260)
        col = QVBoxLayout()
        col.setSpacing(8)
        self.ev_head = label("", "h2")
        self.ev_head.setStyleSheet(f"color: {theme.ACCENT}; font-size: 30px; font-weight: bold;")
        self.ev_title = label("", "h2")
        self.ev_title.setStyleSheet(f"color: {theme.TEXT}; font-size: {theme.FONT_H2}px; font-weight: bold;")
        self.ev_text = label("", "body")
        self.ev_text.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self.ev_text)
        enable_kinetic_scroll(scroll)
        col.addWidget(self.ev_head)
        col.addWidget(self.ev_title)
        col.addWidget(scroll, 1)
        dl.addWidget(self.ev_img)
        dl.addLayout(col, 1)

        self.stack = QStackedWidget()
        self.stack.addWidget(play)
        self.stack.addWidget(done)

        # ---- 右侧：猜测记录 ----
        side = QVBoxLayout()
        side.setSpacing(10)
        self.count_lbl = label("", "h2")
        side.addWidget(self.count_lbl)
        self.history_lbl = label("", "body")
        self.history_lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        side.addWidget(self.history_lbl, 1)
        self.again = big_button("再来一局")
        self.again.clicked.connect(self.new_game)
        back = big_button("换个游戏")
        back.clicked.connect(lambda: self.s.nav("games"))
        side.addWidget(self.again)
        side.addWidget(back)
        side_w = QWidget()
        side_w.setFixedWidth(210)
        side_w.setLayout(side)

        body = QHBoxLayout()
        body.setContentsMargins(theme.MARGIN, 0, theme.MARGIN, 0)
        body.setSpacing(theme.GAP)
        body.addWidget(self.stack, 1)
        body.addWidget(side_w)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, theme.MARGIN)
        root.setSpacing(8)
        root.addWidget(header(text(cfg.get("title"), "历史时刻猜猜猜"),
                              text(cfg.get("subtitle"), "调整年份后点“提交”，猜猜是哪一年"), kicker="06-2 / YEAR"))
        root.addLayout(body, 1)

        self.answer: dict | None = None
        self.lo = self.hi = self.value = 0
        self.guesses: list[tuple[int, str]] = []

    def _load_events(self, cfg: dict) -> list[dict]:
        tl = self.s.content.load("timeline")
        nodes = tl.get("nodes") if isinstance(tl, dict) and isinstance(tl.get("nodes"), list) else []
        wanted = cfg.get("nodes") if isinstance(cfg.get("nodes"), list) else None
        out, seen = [], set()
        for n in nodes:
            if not isinstance(n, dict) or (wanted is not None and n.get("id") not in wanted):
                continue
            y = _year(n.get("year"))
            if y is None or y in seen:  # 同一年两个事件会让答案有歧义，只取第一个
                continue
            seen.add(y)
            out.append({"year": y, "date": text(n.get("date"), str(y)), "title": text(n.get("title")),
                        "text": text(n.get("summary")) + ("\n\n" + text(n.get("text")) if n.get("text") else ""),
                        "image": self.s.content.asset(n.get("image"))})
        if not out:
            log.error("历史时刻猜猜猜：时间线里没有可用年份")
        return out

    # ---- 一局 ----
    def new_game(self):
        if not self.events:
            self.range_lbl.setText("暂无可用的年份数据")
            return
        choices = [e for e in self.events if e is not self.answer] or self.events
        self.answer = random.choice(choices)
        self.lo, self.hi = self.min_year, self.max_year
        self.value = (self.lo + self.hi) // 2
        self.guesses = []
        self.feedback.setText("")
        self.stack.setCurrentIndex(0)
        self._refresh()

    def _adjust(self, d: int):
        self.value = max(self.lo, min(self.hi, self.value + d))
        self.feedback.setText("")
        self._refresh()

    def _guess(self):
        if self.answer is None:
            return
        g, ans = self.value, self.answer["year"]
        if g == ans:
            self.guesses.append((g, "猜中"))
            play_sfx(self.s, "win")
            self._show_event()
            self._refresh()
            return
        play_sfx(self.s, "miss")
        if g < ans:
            self.lo = g + 1
            self.guesses.append((g, "早了"))
            self.feedback.setText(f"{g} 年早了，再往后猜")
        else:
            self.hi = g - 1
            self.guesses.append((g, "晚了"))
            self.feedback.setText(f"{g} 年晚了，再往前猜")
        self.value = (self.lo + self.hi) // 2  # 自动跳到新范围的中间，减少按键次数
        self._refresh()

    def _show_event(self):
        a = self.answer
        self.ev_img.set_image(a["image"], a["title"])
        self.ev_head.setText(f"猜中了！就是 {a['year']} 年")
        self.ev_title.setText(f"{a['date']}　{a['title']}")
        self.ev_text.setText(a["text"])
        self.stack.setCurrentIndex(1)

    def _refresh(self):
        self.range_lbl.setText(f"答案在 {self.lo} — {self.hi} 年之间")
        self.year_lbl.setText(str(self.value))
        for b, d in zip(self.step_btns, (-5, -1, 1, 5)):
            b.setEnabled(self.lo <= self.value + d <= self.hi if abs(d) == 1 else
                         (self.value > self.lo if d < 0 else self.value < self.hi))
        n = len(self.guesses)
        self.count_lbl.setText(f"已猜 {n} 次")
        marks = {"早了": "↑ 早了", "晚了": "↓ 晚了", "猜中": "★ 猜中"}
        self.history_lbl.setText("\n".join(f"{y} 年　{marks[r]}" for y, r in self.guesses[-8:]))

    # ---- 页面生命周期 ----
    def on_enter(self, **kwargs):
        self.new_game()
