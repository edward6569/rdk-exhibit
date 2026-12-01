"""趣味互动：三个小游戏的入口页。"""
from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

from .. import theme
from ..widgets import Page, PressableCard, header
from .common import section, text

DEFAULT_GAMES = [
    {"id": "game_memory", "title": "科学家猜猜乐", "subtitle": "翻开卡片，把照片和名字配成对"},
    {"id": "game_year", "title": "历史时刻猜猜猜", "subtitle": "猜猜是哪一年"},
    {"id": "game_puzzle", "title": "拼大国重器", "subtitle": "点两块交换位置"},
]
# 卡片背景图（淡淡地铺在卡片上）
IMAGES = {"game_memory": "images/people/p18.jpg", "game_year": "images/timeline/abomb.jpg",
          "game_puzzle": "images/timeline/dfh1.jpg"}


CODES = {"game_memory": "06-1 / MEMORY", "game_year": "06-2 / YEAR", "game_puzzle": "06-3 / PUZZLE"}


class GamesHubPage(Page):
    name = "games"

    def __init__(self, services, parent=None):
        super().__init__(services, parent)
        hub = section(services.content.load("games"), "hub")
        games = hub.get("games") if isinstance(hub.get("games"), list) else DEFAULT_GAMES
        games = [g for g in games if isinstance(g, dict) and g.get("id") in IMAGES] or DEFAULT_GAMES

        row = QHBoxLayout()
        row.setSpacing(theme.GAP)
        self.cards = {}
        for g in games:
            gid = g["id"]
            card = PressableCard(text(g.get("title")), text(g.get("subtitle")), services.content.asset(IMAGES[gid]),
                                 QSize(280, 300), title_px=theme.FONT_TITLE, code=CODES.get(gid, ""))
            card.clicked.connect(lambda _=False, gid=gid: self.s.nav(gid))
            row.addWidget(card)
            self.cards[gid] = card

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, theme.MARGIN)
        root.setSpacing(8)
        root.addWidget(header(text(hub.get("title"), "趣味互动"), text(hub.get("subtitle"), "边玩边认识两弹一星"), kicker="06 / GAMES"))
        body = QVBoxLayout()
        body.setContentsMargins(theme.MARGIN, 0, theme.MARGIN, 0)
        body.addLayout(row, 1)
        root.addLayout(body, 1)
