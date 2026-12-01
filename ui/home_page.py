"""首页：左侧 2×2 四个展览入口，右侧竖长 AI 对讲入口。文字来自 data/home.json。

顶部 72 px 标题栏 + 8 px 间距，卡片从 y=80 开始，不与右上角 72×72 的隐藏管理员热区及其左侧的音量按钮重叠。
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from modules.ai.config import load_ai_config, missing_keys
from modules.ai.usage import DailyUsage

from . import theme
from .widgets import Page, PressableCard, label

DEFAULT = {
    "title": "两弹一星",
    "subtitle": "",
    "entries": [
        {"id": "timeline", "title": "时间线", "subtitle": ""},
        {"id": "exhibits", "title": "展品", "subtitle": ""},
        {"id": "people", "title": "人物", "subtitle": ""},
        {"id": "history", "title": "历史回顾", "subtitle": ""},
    ],
    "ai": {"title": "AI 对讲", "subtitle": "问一问，两弹一星的故事"},
    "games": {"title": "趣味互动", "subtitle": "三个小游戏"},
}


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
        head.setContentsMargins(0, 0, theme.SAFE * 2, 0)  # 右侧留给音量按钮 + 隐藏管理员热区
        head.setSpacing(12)
        head.addWidget(label(_s(data.get("title"), DEFAULT["title"]), "title", wrap=False), 0, Qt.AlignmentFlag.AlignVCenter)
        sub = _s(data.get("subtitle"))
        if sub:
            sl = label(sub, "subtitle", wrap=False)
            sl.setMinimumWidth(0)
            head.addWidget(sl, 1, Qt.AlignmentFlag.AlignVCenter)
        head.addStretch(0 if sub else 1)
        head_w.setFixedHeight(theme.SAFE - 8)

        grid = QGridLayout()
        grid.setSpacing(theme.GAP)
        self.cards = {}
        for i, e in enumerate(entries):
            pid = _s(e.get("id"))
            card = PressableCard(_s(e.get("title")), _s(e.get("subtitle")), services.content.asset(e.get("image")),
                                 QSize(300, 220))
            card.clicked.connect(lambda _=False, pid=pid: self.s.nav(pid))
            grid.addWidget(card, i // 2, i % 2)
            self.cards[pid] = card
        self._ai_sub = _s(ai.get("subtitle"), DEFAULT["ai"]["subtitle"])
        self.ai_card = PressableCard(_s(ai.get("title"), "AI 对讲"), self._ai_sub, services.content.asset(ai.get("image")),
                                     QSize(280, 456), title_px=theme.FONT_TITLE + 6)
        self.ai_card.clicked.connect(lambda: self.s.nav("ai"))
        self.cards["ai"] = self.ai_card
        games = data.get("games") if isinstance(data.get("games"), dict) else DEFAULT["games"]
        if services.cfg.get("games", {}).get("enabled", False):
            # 小游戏开启：右栏上下分成 AI 对讲 + 趣味互动两块
            self.ai_card.setMinimumSize(QSize(280, 220))
            grid.addWidget(self.ai_card, 0, 2)
            gc = PressableCard(_s(games.get("title"), "趣味互动"), _s(games.get("subtitle")),
                               services.content.asset(games.get("image")), QSize(280, 220))
            gc.clicked.connect(lambda: self.s.nav("games"))
            grid.addWidget(gc, 1, 2)
            self.cards["games"] = gc
        else:
            grid.addWidget(self.ai_card, 0, 2, 2, 1)
        grid.setColumnStretch(0, 33)
        grid.setColumnStretch(1, 33)
        grid.setColumnStretch(2, 30)

        root = QVBoxLayout(self)
        root.setContentsMargins(theme.MARGIN, 0, theme.MARGIN, theme.MARGIN)
        root.setSpacing(8)
        root.addWidget(head_w)
        root.addLayout(grid, 1)

    def on_enter(self, **kwargs):
        self._refresh_ai_status()

    def _refresh_ai_status(self):
        # AI 配置（含密钥）只从外部目录读取；未配置时卡片提示“暂未开放”（仍可点击进入看到说明）
        cfg = load_ai_config()
        if cfg is None or missing_keys(cfg):
            self.ai_card.set_subtitle("暂未开放")
        elif DailyUsage(int(cfg["limits"].get("daily_max_rounds", 0))).exhausted():
            self.ai_card.set_subtitle("今天的小助手休息啦")
        else:
            self.ai_card.set_subtitle(self._ai_sub)
