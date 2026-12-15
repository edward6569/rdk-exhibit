"""首页：左侧 2×2 四个展览入口（配图），右侧竖长 AI 对讲入口，底部一行轮换语录。文字来自 data/home.json。

顶部 72 px 标题栏（英文小标题 + 主标题，右侧年份）+ 8 px 间距，卡片从 y=80 开始，
不与右上角 72×72 的隐藏管理员热区及其左侧的音量按钮重叠。
语录每 QUOTE_SECONDS 秒直接换下一条（不做淡入淡出），只在首页显示时计时。
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from modules.ai.config import load_ai_config, missing_keys
from modules.ai.usage import DailyUsage

from . import theme
from .widgets import Page, PressableCard, label

QUOTE_SECONDS = 15

DEFAULT = {
    "title": "两弹一星",
    "kicker": "TWO BOMBS · ONE SATELLITE",
    "stat": {"value": "1964 → 1970", "caption": "原子弹 · 氢弹 · 东方红一号"},
    "entries": [
        {"id": "timeline", "title": "时间线", "subtitle": "", "code": "01 / TIMELINE"},
        {"id": "exhibits", "title": "展品", "subtitle": "", "code": "02 / EXHIBITS"},
        {"id": "people", "title": "人物", "subtitle": "", "code": "03 / PEOPLE"},
        {"id": "history", "title": "历史回顾", "subtitle": "", "code": "04 / HISTORY"},
    ],
    "ai": {"title": "AI 对讲", "subtitle": "问一问，两弹一星的故事", "code": "05 / AI TALK"},
    "games": {"title": "趣味互动", "subtitle": "三个小游戏", "code": "06 / GAMES"},
    "quotes": [],
}


# 外部 data/home.json 是旧版（没有 code 字段）时按 id 补上编号
DEFAULT_CODES = {e["id"]: e["code"] for e in DEFAULT["entries"]} | {"ai": DEFAULT["ai"]["code"],
                                                                    "games": DEFAULT["games"]["code"]}


class AiCard(PressableCard):
    """AI 对讲入口：卡片上部画静态的麦克风同心圆（卡片较矮时不画）。"""

    def paint_decor(self, p: QPainter, r: QRectF):
        if r.height() < 340:
            return
        c = QPointF(r.center().x(), r.top() + r.height() * 0.36)
        p.setPen(Qt.PenStyle.NoPen)
        for rad, a in ((92, 14), (76, 22)):
            p.setBrush(QColor(*theme.rgba(theme.ACCENT, a)))
            p.drawEllipse(c, rad, rad)
        p.setBrush(QColor(*theme.rgba(theme.BG_EDGE, 170)))
        p.setPen(QPen(QColor(*theme.rgba(theme.ACCENT, 170)), 1.5))
        p.drawEllipse(c, 58, 58)
        # 麦克风图标
        p.setPen(QPen(QColor(theme.ACCENT), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(c.x() - 10, c.y() - 30, 20, 36), 10, 10)
        p.drawArc(QRectF(c.x() - 20, c.y() - 18, 40, 32), 200 * 16, 140 * 16)
        p.drawLine(QPointF(c.x(), c.y() + 14), QPointF(c.x(), c.y() + 24))
        p.drawLine(QPointF(c.x() - 10, c.y() + 24), QPointF(c.x() + 10, c.y() + 24))


def _quotes(data: dict) -> list[str]:
    out = []
    for q in data.get("quotes") or []:
        if isinstance(q, dict) and _s(q.get("text")):
            who = _s(q.get("author"))
            out.append(f"“{_s(q.get('text'))}”" + (f"　—— {who}" if who else ""))
        elif isinstance(q, str) and q:
            out.append(q)
    return out


def _s(v, default: str = "") -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    return default


class HomePage(Page):
    name = "home"

    def __init__(self, services, parent=None):
        super().__init__(services, parent)
        raw = services.content.load("home")
        data = raw if isinstance(raw, dict) else DEFAULT
        ents = data.get("entries")
        entries = [e for e in ents if isinstance(e, dict) and _s(e.get("id"))][:4] if isinstance(ents, list) else []
        entries = entries or DEFAULT["entries"]
        ai = data.get("ai") if isinstance(data.get("ai"), dict) else DEFAULT["ai"]

        head_w = QWidget()
        head = QHBoxLayout(head_w)
        head.setContentsMargins(8, 0, theme.SAFE * 2, 0)  # 右侧留给音量按钮 + 隐藏管理员热区
        head.setSpacing(12)
        tcol = QVBoxLayout()
        tcol.setContentsMargins(0, 8, 0, 0)
        tcol.setSpacing(0)
        kicker = _s(data.get("kicker"), DEFAULT["kicker"])
        if kicker:
            k = QLabel(kicker)
            k.setObjectName("kicker")
            tcol.addWidget(k)
        t = label(_s(data.get("title"), DEFAULT["title"]), "title", wrap=False)
        t.setStyleSheet(f"font-size: {theme.FONT_TITLE + 4}px; letter-spacing: 6px;")
        tcol.addWidget(t)
        head.addLayout(tcol)
        head.addStretch(1)
        stat = data.get("stat") if isinstance(data.get("stat"), dict) else DEFAULT["stat"]
        if _s(stat.get("value")):
            scol = QVBoxLayout()
            scol.setContentsMargins(0, 10, 0, 0)
            scol.setSpacing(0)
            v = QLabel(_s(stat.get("value")))
            v.setStyleSheet(f"{theme.num_css(30)} color: {theme.ACCENT};")
            v.setAlignment(Qt.AlignmentFlag.AlignRight)
            scol.addWidget(v)
            if _s(stat.get("caption")):
                c = QLabel(_s(stat.get("caption")))
                c.setStyleSheet(f"font-size: 11px; color: {theme.SUBTEXT}; letter-spacing: 1px;")
                c.setAlignment(Qt.AlignmentFlag.AlignRight)
                scol.addWidget(c)
            head.addLayout(scol)
        head_w.setFixedHeight(theme.SAFE - 8)

        grid = QGridLayout()
        grid.setSpacing(theme.GAP)
        self.cards = {}
        for i, e in enumerate(entries):
            pid = _s(e.get("id"))
            card = PressableCard(_s(e.get("title")), _s(e.get("subtitle")), services.content.asset(e.get("image")),
                                 QSize(300, 200), code=_s(e.get("code")) or DEFAULT_CODES.get(pid, ""))
            card.clicked.connect(lambda _=False, pid=pid: self.s.nav(pid))
            grid.addWidget(card, i // 2, i % 2)
            self.cards[pid] = card
        self._ai_sub = _s(ai.get("subtitle"), DEFAULT["ai"]["subtitle"])
        self.ai_card = AiCard(_s(ai.get("title"), "AI 对讲"), self._ai_sub, services.content.asset(ai.get("image")),
                              QSize(280, 416), title_px=theme.FONT_TITLE + 6, code=_s(ai.get("code")) or DEFAULT_CODES["ai"])
        self.ai_card.clicked.connect(lambda: self.s.nav("ai"))
        self.cards["ai"] = self.ai_card
        games = data.get("games") if isinstance(data.get("games"), dict) else DEFAULT["games"]
        if services.cfg.get("games", {}).get("enabled", False):
            # 小游戏开启：右栏上下分成 AI 对讲 + 趣味互动两块
            self.ai_card.setMinimumSize(QSize(280, 200))
            grid.addWidget(self.ai_card, 0, 2)
            gc = PressableCard(_s(games.get("title"), "趣味互动"), _s(games.get("subtitle")),
                               services.content.asset(games.get("image")), QSize(280, 200),
                               code=_s(games.get("code")) or DEFAULT_CODES["games"])
            gc.clicked.connect(lambda: self.s.nav("games"))
            grid.addWidget(gc, 1, 2)
            self.cards["games"] = gc
        else:
            grid.addWidget(self.ai_card, 0, 2, 2, 1)
        grid.setColumnStretch(0, 33)
        grid.setColumnStretch(1, 33)
        grid.setColumnStretch(2, 30)

        # 底部语录（data/home.json quotes，每 QUOTE_SECONDS 秒换一条）
        self._quotes = _quotes(data)
        self._qi = 0
        self.quote = QLabel(self._quotes[0] if self._quotes else "")
        self.quote.setStyleSheet(f"font-size: {theme.FONT_SMALL}px; color: {theme.SUBTEXT}; letter-spacing: 1px;")
        self.quote.setFixedHeight(24)
        self.quote.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)  # 过长时裁切，不撑宽页面
        self.quote.setVisible(bool(self._quotes))
        self.quote_timer = QTimer(self)
        self.quote_timer.setInterval(QUOTE_SECONDS * 1000)
        self.quote_timer.timeout.connect(self._next_quote)

        root = QVBoxLayout(self)
        root.setContentsMargins(theme.MARGIN, 0, theme.MARGIN, 8 if self._quotes else theme.MARGIN)
        root.setSpacing(8)
        root.addWidget(head_w)
        root.addLayout(grid, 1)
        root.addWidget(self.quote)

    def on_enter(self, **kwargs):
        self._refresh_ai_status()
        if len(self._quotes) > 1:
            self.quote_timer.start()

    def on_leave(self):
        self.quote_timer.stop()

    def _next_quote(self):
        self._qi = (self._qi + 1) % len(self._quotes)
        self.quote.setText(self._quotes[self._qi])

    def _refresh_ai_status(self):
        # AI 配置（含密钥）只从外部目录读取；未配置时卡片提示“暂未开放”（仍可点击进入看到说明）
        cfg = load_ai_config()
        if cfg is None or missing_keys(cfg):
            self.ai_card.set_subtitle("暂未开放")
        elif DailyUsage(int(cfg["limits"].get("daily_max_rounds", 0))).exhausted():
            self.ai_card.set_subtitle("今天的小助手休息啦")
        else:
            self.ai_card.set_subtitle(self._ai_sub)
