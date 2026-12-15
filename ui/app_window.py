"""主窗口：页面栈 + 返回主页 / 音量悬浮按钮 + 无操作超时 + 管理员入口。

页面按名称懒加载（ui/<name>_page.py 中的类）；某个页面模块缺失或出错时显示“暂未开放”，不影响其它页面。
"""
from __future__ import annotations

import importlib
import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QApplication, QDialog, QStackedWidget, QVBoxLayout, QWidget

from modules.audio import AudioRouter, Player
from modules.content import Content
from modules.kiosk import HiddenHotspot, IdleWatcher

from . import theme
from .admin import PinDialog
from .hwcheck_page import HwCheckPage
from .volume import VolumeButton, VolumePanel
from .widgets import HomeButton, Page, Services, label

log = logging.getLogger(__name__)

EXIT_ADMIN = 10  # 管理员主动退出的退出码（systemd 用 RestartPreventExitStatus=10 不再重启）

PAGES = {
    "home": ("ui.home_page", "HomePage"),
    "timeline": ("ui.timeline_page", "TimelinePage"),
    "exhibits": ("ui.exhibits_page", "ExhibitsPage"),
    "people": ("ui.people_page", "PeoplePage"),
    "history": ("ui.history_page", "HistoryPage"),
    "ai": ("ui.ai_page", "AiPage"),
    # 小游戏（默认开启；config games.enabled 为 false 时首页不显示入口，也不允许进入）
    "games": ("ui.games.hub_page", "GamesHubPage"),
    "game_memory": ("ui.games.memory_page", "MemoryGamePage"),
    "game_year": ("ui.games.year_page", "YearGamePage"),
    "game_puzzle": ("ui.games.puzzle_page", "PuzzleGamePage"),
}
GAME_PAGES = {"games", "game_memory", "game_year", "game_puzzle"}


class ComingSoonPage(Page):
    def __init__(self, services, title: str, parent=None):
        super().__init__(services, parent)
        lay = QVBoxLayout(self)
        lay.addStretch(1)
        t = label(title, "title")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        m = label("暂未开放，敬请期待", "subtitle")
        m.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(t)
        lay.addWidget(m)
        lay.addStretch(1)


class AdminPage(Page):
    name = "admin"

    def __init__(self, services, parent=None):
        super().__init__(services, parent)
        self.hw = HwCheckPage(services.cfg, router=services.router, player=services.player, exit_text="退出程序")
        self.hw.exitRequested.connect(lambda: QApplication.instance().exit(EXIT_ADMIN))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.hw)

    def on_enter(self, **kwargs):
        self.hw.refresh()

    def on_leave(self):
        self.hw.shutdown()


class AppWindow(QWidget):
    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("root")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(theme.base_stylesheet())
        router = AudioRouter(cfg, self)
        self.s = Services(cfg=cfg, content=Content(), router=router, player=Player(router, cfg, self), nav=self.go)

        self.stack = QStackedWidget(self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.stack)
        self.pages: dict[str, Page] = {}
        self.current = ""

        k = cfg["kiosk"]
        self.home_btn = HomeButton(self)
        self.home_btn.move(8, 8)
        self.home_btn.clicked.connect(self.go_home)
        self.hotspot = HiddenHotspot(self, int(k.get("admin_taps", 5)), float(k.get("admin_tap_window_seconds", 3)))
        self.hotspot.triggered.connect(self._admin)
        self.vol_btn = VolumeButton(self.s.player, self)
        self.vol_btn.clicked.connect(self._toggle_volume)
        self.vol_panel = VolumePanel(self.s.player, self)
        self.vol_panel.closed.connect(lambda: self.vol_btn.setChecked(False))
        self.idle = IdleWatcher(int(k.get("idle_timeout_seconds", 90)), self)
        self.idle.timeout.connect(self._on_idle)
        self.s.idle = self.idle
        self.go("home")

    # ---- 导航 ----
    def _page(self, name: str) -> Page:
        if name in self.pages:
            return self.pages[name]
        if name == "admin":
            page = AdminPage(self.s)
        else:
            mod, cls = PAGES.get(name, ("", ""))
            try:
                page = getattr(importlib.import_module(mod), cls)(self.s)
            except Exception as e:  # noqa: BLE001  页面出错不影响其它页面
                if isinstance(e, ModuleNotFoundError) and e.name == mod:
                    log.info("页面 %s 尚未实现，显示占位页", name)
                else:
                    log.exception("页面 %s 加载失败，显示占位页", name)
                titles = {"timeline": "时间线", "exhibits": "展品", "people": "人物", "history": "历史回顾", "ai": "AI 对讲",
                          "games": "趣味互动", "game_memory": "科学家猜猜乐", "game_year": "历史时刻猜猜猜",
                          "game_puzzle": "拼大国重器"}
                page = ComingSoonPage(self.s, titles.get(name, name))
        page.name = name
        self.pages[name] = page
        self.stack.addWidget(page)
        return page

    def go(self, name: str, **kwargs):
        if name in GAME_PAGES and not self.s.cfg.get("games", {}).get("enabled", True):
            log.warning("小游戏未开启（games.enabled=false），忽略进入 %s", name)
            return
        old = self.pages.get(self.current)
        if old is not None:
            try:
                old.on_leave()
            except Exception:  # noqa: BLE001
                log.exception("页面 %s on_leave 出错", self.current)
        self.vol_panel.close_panel()
        self.s.player.stop()
        page = self._page(name)
        self.stack.setCurrentWidget(page)
        self.current = name
        try:
            page.on_enter(**kwargs)
        except Exception:  # noqa: BLE001
            log.exception("页面 %s on_enter 出错", name)
        is_home = name == "home"
        self.home_btn.setVisible(not is_home)
        self.hotspot.setVisible(is_home)
        self.vol_btn.setVisible(name != "admin")  # 管理页右上角是“退出程序”，音量在页面内调
        self._place_overlays()
        if is_home:
            self.idle.stop()
        else:
            self.idle.start()
        log.info("切换到页面 %s", name)

    def go_home(self):
        self.go("home")

    def _on_idle(self):
        self.vol_panel.close_panel()
        if self.current != "home":  # 管理页也超时返回，避免观众接触到退出/自检功能
            log.info("无操作超时，返回首页")
            self.go_home()

    # ---- 音量 ----
    def _place_overlays(self):
        w = self.width()
        # 首页右上角是隐藏的管理员热区，音量按钮放在它左边；其它页面贴右上角（与左上角返回按钮对称）
        x = w - self.hotspot.width() - 8 - self.vol_btn.width() if self.current == "home" else w - 8 - self.vol_btn.width()
        self.vol_btn.move(x, 8)
        self.home_btn.raise_()
        self.hotspot.raise_()
        self.vol_btn.raise_()
        if self.vol_panel.isVisible():
            self.vol_panel.scrim.setGeometry(self.rect())
            self.vol_panel.scrim.raise_()
            self.vol_panel.raise_()

    def _toggle_volume(self):
        if self.vol_panel.isVisible():
            self.vol_panel.close_panel()
            return
        self.vol_btn.setChecked(True)
        self.vol_panel.open_at(self.vol_btn.x() + self.vol_btn.width(), self.vol_btn.y() + self.vol_btn.height() + 8)
        self.vol_btn.raise_()  # 面板打开时再点一次按钮可收起

    def _admin(self):
        dlg = PinDialog(self.s.cfg, self)
        dlg.move(self.mapToGlobal(self.rect().center()) - dlg.rect().center())
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.go("admin")

    def paintEvent(self, _):  # noqa: N802
        # 整屏星河背景：缓存好的整张贴图，页面本身透明
        p = QPainter(self)
        p.drawPixmap(0, 0, theme.backdrop(self.width(), self.height()))
        p.end()

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self.hotspot.move(self.width() - self.hotspot.width(), 0)
        self._place_overlays()

    def shutdown(self):
        page = self.pages.get(self.current)
        if page is not None:
            try:
                page.on_leave()
            except Exception:  # noqa: BLE001
                log.exception("退出时 on_leave 出错")
        self.s.player.stop()
