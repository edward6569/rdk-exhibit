"""小游戏冒烟测试（开发用，不打包）：开关、三个游戏的完整通关流程与截图。

在项目根目录运行：
  QT_QPA_PLATFORM=offscreen python tools/games_smoke.py /tmp/game_shots
退出码 0 = 全部检查通过。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["EXHIBIT_HOME"] = tempfile.mkdtemp(prefix="gametest-home-")

from PySide6.QtWidgets import QApplication  # noqa: E402

from modules.appconfig import load_app_config  # noqa: E402
from modules.fonts import load_fonts  # noqa: E402
from modules.log import setup_logging  # noqa: E402
from ui_smoke import check, failures, overflow, pump  # noqa: E402


def main(out_dir: str) -> int:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    setup_logging("WARNING")
    cfg = load_app_config()
    app = QApplication(sys.argv)
    # 开发机没有内置字体时，借用系统的文泉驿正黑（仅测试截图用）
    wqy = Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc")
    fonts = Path(os.environ["EXHIBIT_HOME"]) / "assets/fonts"
    if wqy.is_file() and not any(Path("assets/fonts").glob("*.tt*")):
        fonts.mkdir(parents=True, exist_ok=True)
        (fonts / wqy.name).unlink(missing_ok=True)
        (fonts / wqy.name).symlink_to(wqy)
    load_fonts(app)
    from ui.app_window import AppWindow

    check(cfg["games"]["enabled"] is True, "games.enabled 默认开启")

    # ---- 开关关闭：首页无入口，也进不去 ----
    cfg["games"]["enabled"] = False
    win = AppWindow(cfg)
    win.setFixedSize(1024, 600)
    win.show()
    pump(app, 0.3)
    check("games" not in win.pages["home"].cards, "开关关闭：首页没有“趣味互动”入口")
    win.go("game_memory")
    check(win.current == "home" and "game_memory" not in win.pages, "开关关闭：无法进入游戏页")
    win.shutdown()
    win.close()

    # ---- 开关打开 ----
    cfg["games"]["enabled"] = True
    win = AppWindow(cfg)
    win.setFixedSize(1024, 600)
    win.show()
    pump(app, 0.3)

    def shot(name):
        pump(app, 0.35)
        win.grab().save(str(out / f"{name}.png"))
        bad = overflow(win)
        check(not bad, f"{name}: 无溢出控件 {bad[:3] if bad else ''}")

    check("games" in win.pages["home"].cards, "开关打开：首页出现“趣味互动”入口")
    shot("g01_home")
    win.pages["home"].cards["games"].click()
    check(win.current == "games", "点击入口进入游戏选择页")
    shot("g02_hub")

    # ---- 游戏 1：翻牌 ----
    win.pages["games"].cards["game_memory"].click()
    mp = win.pages["game_memory"]
    check(win.current == "game_memory", "进入科学家猜猜乐")
    cards = [c for c in mp.cards if c.isVisible()]
    check(len(cards) == 12, f"12 张卡（实际 {len(cards)}）")
    shot("g03_memory_start")
    # 先故意翻错一对
    a = cards[0]
    wrong = next(c for c in cards[1:] if c.key != a.key)
    a.click()
    wrong.click()
    pump(app, 0.15)
    check(a.face_up and wrong.face_up, "翻错时两张先保持翻开")
    shot("g04_memory_miss")
    pump(app, 1.2)
    check(not a.face_up and not wrong.face_up, "翻错 800ms 后翻回")
    # 配对前三对
    keys = []
    for c in cards:
        if c.key not in keys:
            keys.append(c.key)
    for k in keys[:3]:
        pair = [c for c in cards if c.key == k]
        pair[0].click()
        pair[1].click()
        pump(app, 0.3)
    check(mp.matched == 3, "配对 3 对")
    shot("g05_memory_half")
    for k in keys[3:]:
        pair = [c for c in cards if c.key == k]
        pair[0].click()
        pair[1].click()
        pump(app, 0.3)
    pump(app, 0.6)
    check(mp.matched == 6 and mp.overlay.isVisible(), "全部配对后显示结算")
    check(mp.steps == 7, f"步数 7（实际 {mp.steps}）")
    shot("g06_memory_win")
    mp.overlay.back.emit()
    check(win.current == "games", "结算“换个游戏”回到选择页")

    # ---- 游戏 2：猜年份 ----
    win.go("game_year")
    yp = win.pages["game_year"]
    check(len(yp.events) == 5, f"5 个关键年份（实际 {len(yp.events)}）")
    shot("g07_year_start")
    ans = yp.answer["year"]
    # 用按钮调到比答案早的年份并提交
    while yp.value >= ans and yp.value > yp.lo:
        yp.step_btns[1].click()
    if yp.value < ans:
        yp.submit.click()
        check(yp.lo == yp.guesses[-1][0] + 1 and "早了" in yp.feedback.text(), "提交偏早：提示“早了”并缩小范围")
    shot("g08_year_hint")
    guard = 0
    while yp.stack.currentIndex() == 0 and guard < 40:
        guard += 1
        while yp.value < ans:
            yp.step_btns[2].click()
        while yp.value > ans:
            yp.step_btns[1].click()
        yp.submit.click()
    check(yp.stack.currentIndex() == 1, "猜中后显示事件")
    check(str(ans) in yp.ev_head.text(), "事件面板显示正确年份")
    shot("g09_year_done")
    yp.again.click()
    check(yp.stack.currentIndex() == 0 and not yp.guesses, "再来一局重置")

    # ---- 游戏 3：拼图 ----
    win.go("game_puzzle")
    pp = win.pages["game_puzzle"]
    b = pp.board
    check(not b.is_solved(), "开局已打乱")
    shot("g10_puzzle_start")
    br = b.board_rect()

    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    def tap_pos(pos):
        cell = b._cell(br, pos)  # noqa: SLF001
        QTest.mouseClick(b, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(int(cell.center().x()), int(cell.center().y())))

    tap_pos(0)
    check(b.selected == 0, "点一块后选中")
    shot("g11_puzzle_selected")
    tap_pos(0)
    check(b.selected is None, "再点同一块取消选中")
    for pos in range(9):
        if b.order[pos] != pos:
            src = b.order.index(pos)
            tap_pos(pos)
            tap_pos(src)
    check(b.is_solved() and b.done, "复原后判定完成")
    check(pp.name_lbl.isVisible() and "东方红" in pp.name_lbl.text(), "完成后显示重器名称与年份")
    shot("g12_puzzle_done")

    # 游戏中离开页面：计时器停止
    win.go("game_memory")
    mp.cards[0].click()
    win.go_home()
    check(not mp._tick.isActive() and not mp._miss.isActive(), "离开翻牌页后计时器停止")  # noqa: SLF001
    win.shutdown()
    print(f"\n截图目录：{out}")
    print("全部通过" if not failures else f"{len(failures)} 项失败")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/game_shots"))
