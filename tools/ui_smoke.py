"""界面冒烟测试（开发用，不打包）：逐页截图并检查关键约束。

在项目根目录运行：
  QT_QPA_PLATFORM=offscreen python tools/ui_smoke.py /tmp/shots
退出码 0 = 全部检查通过。

AI 对讲页只测界面加载与布局（未配置时的禁用状态 + 模拟供应商下的就绪状态）；
完整问答流程见 tools/ai_smoke.py。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# 隔离外部目录：不读板上 /opt/rdk-exhibit 的 ai.json（含密钥）和每日计数，AI 页先按“未配置”进入
os.environ["EXHIBIT_HOME"] = tempfile.mkdtemp(prefix="uitest-home-")
os.environ.pop("EXHIBIT_AI_MOCK", None)

from PySide6.QtCore import QElapsedTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from modules.appconfig import load_app_config  # noqa: E402
from modules.fonts import load_fonts  # noqa: E402
from modules.log import setup_logging  # noqa: E402

failures: list[str] = []


def check(cond: bool, msg: str):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


def pump(app, seconds: float):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def overflow(win: QWidget) -> list[str]:
    """找出超出窗口范围的可见子控件（布局溢出/被裁剪）。"""
    bad = []
    wr = win.rect()
    for w in win.findChildren(QWidget):
        if not w.isVisible() or w.window() is not win:
            continue
        tl = w.mapTo(win, w.rect().topLeft())
        br = w.mapTo(win, w.rect().bottomRight())
        # 滚动区域内的内容允许超出（可滚动），只检查不在 QScrollArea 视口内的控件
        p, inside_scroll = w.parentWidget(), False
        while p is not None and p is not win:
            if p.objectName() == "qt_scrollarea_viewport":
                inside_scroll = True
                break
            p = p.parentWidget()
        if inside_scroll:
            continue
        if tl.x() < -1 or tl.y() < -1 or br.x() > wr.right() + 1 or br.y() > wr.bottom() + 1:
            bad.append(f"{type(w).__name__}({w.objectName()}) {tl.x()},{tl.y()}→{br.x()},{br.y()}")
    return bad


def main(out_dir: str) -> int:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    setup_logging("WARNING")
    cfg = load_app_config()
    app = QApplication(sys.argv)
    load_fonts(app)
    from ui.app_window import AppWindow, ComingSoonPage

    win = AppWindow(cfg)
    win.setFixedSize(1024, 600)
    win.show()
    pump(app, 0.3)

    def shot(name):
        pump(app, 0.25)
        win.grab().save(str(out / f"{name}.png"))
        bad = overflow(win)
        check(not bad, f"{name}: 无溢出控件 {bad[:3] if bad else ''}")

    shot("01_home")
    check(win.home_btn.isHidden(), "首页不显示返回按钮")

    # 音量：按钮不与管理员热区重叠；面板 − / + / 静音；不写回配置
    player = win.s.player
    vb, hs = win.vol_btn, win.hotspot
    check(vb.isVisible() and vb.width() >= 64, "首页音量按钮可见且 ≥64×64")
    check(not vb.geometry().intersects(hs.geometry()), "首页音量按钮不与管理员热区重叠")
    check(abs(player.volume() - float(cfg["audio"]["volume"])) < 1e-6, "初始音量取自配置默认值")
    vb.click()
    pump(app, 0.1)
    check(win.vol_panel.isVisible(), "点击音量按钮弹出面板")
    ctl = win.vol_panel.control
    ctl.plus.click()
    ctl.plus.click()
    ctl.plus.click()
    check(abs(player.volume() - 1.0) < 1e-6 and not ctl.plus.isEnabled(), "+ 到 100% 后不能再加")
    ctl.minus.click()
    check(ctl.value.text() == "90%", f"− 后显示 90%（实际 {ctl.value.text()}）")
    ctl.mute.click()
    check(player.is_muted() and player.effective_volume() == 0 and ctl.value.text() == "静音", "静音生效")
    shot("01b_volume_muted")
    ctl.plus.click()
    check(not player.is_muted() and abs(player.volume() - 0.9) < 1e-6, "静音时按 + 先取消静音")
    shot("01a_volume_panel")
    win.vol_panel.scrim.pressed.emit()
    check(not win.vol_panel.isVisible() and not vb.isChecked(), "点面板外关闭面板")
    vb.click()
    win.go("timeline")
    check(not win.vol_panel.isVisible(), "切换页面时面板自动收起")
    check(vb.isVisible() and vb.x() + vb.width() <= win.width() - 8, "内页音量按钮在右上角")
    hdr_title = [w for w in win.pages["timeline"].findChildren(QWidget) if w.objectName() == "title"]
    check(all(not w.geometry().translated(w.mapTo(win, w.rect().topLeft()) - w.geometry().topLeft()).intersects(vb.geometry())
              for w in hdr_title if w.isVisible()), "内页标题不被音量按钮遮挡")
    player.set_volume(0.8)
    check(load_app_config()["audio"]["volume"] == cfg["audio"]["volume"], "音量不写回配置")
    win.go_home()
    for name, kw, label in [("timeline", {}, "02_timeline"), ("timeline", {"index": 1}, "03_timeline_detail"),
                            ("exhibits", {}, "04_exhibits"), ("exhibits", {"index": 0}, "05_exhibit_detail"),
                            ("people", {}, "06_people"), ("people", {"index": 16}, "07_person_detail"),
                            ("history", {}, "08_history")]:
        win.go(name, **kw)
        check(not isinstance(win.pages[name], ComingSoonPage), f"{name}: 页面加载成功（非占位页）")
        check(win.home_btn.isVisible(), f"{label}: 返回主页按钮可见")
        check(win.home_btn.width() >= 64 and win.home_btn.height() >= 64, f"{label}: 返回按钮 ≥64×64")
        shot(label)

    # 历史回顾动画：时长、粒子上限、结束后停止定时器
    hp = win.pages["history"]
    clock = QElapsedTimer()
    clock.start()
    hp.btn.click()
    pump(app, 1.6)
    win.grab().save(str(out / "09_history_anim.png"))
    while hp.map._running and clock.elapsed() < 8000:  # noqa: SLF001
        app.processEvents()
        time.sleep(0.005)
    dur = clock.elapsed() / 1000
    check(3.0 <= dur <= 5.5, f"历史回顾动画时长 {dur:.2f}s 在 3–5 秒")
    check(hp.peak_particles <= 150, f"活跃粒子峰值 {hp.peak_particles} ≤ 150")
    check(not hp.map._timer.isActive(), "动画结束后定时器已停止")  # noqa: SLF001
    shot("10_history_done")
    check(hp.btn.isEnabled(), "动画结束后按钮恢复可用")

    # 动画中途离开页面：立即停止
    hp.btn.click()
    pump(app, 0.5)
    win.go_home()
    check(not hp.map._timer.isActive(), "动画中途返回首页，定时器立即停止")  # noqa: SLF001
    win.go("history")
    check(hp.btn.isEnabled(), "再次进入历史回顾，按钮可用")

    # AI 对讲页：未配置 → 禁用提示；模拟供应商 → 就绪
    from ui.ai_page import DISABLED, MSG, READY, AiPage

    win.go("ai")
    ap = win.pages["ai"]
    check(isinstance(ap, AiPage), "ai: 页面加载成功（非占位页）")
    check(ap.state == DISABLED and ap.status.text() == MSG["disabled"], "ai: 未配置时显示“暂未开放”")
    check(not ap.btn.isEnabled(), "ai: 未配置时按钮不可用")
    check(win.home_btn.isVisible(), "11_ai_disabled: 返回主页按钮可见")
    shot("11_ai_disabled")
    win.go_home()

    os.environ["EXHIBIT_AI_MOCK"] = "1"
    win.go("ai")
    check(ap.state == READY and ap.status.text() == MSG["ready"], "ai: 模拟供应商下进入就绪状态")
    check(ap.btn.isEnabled(), "ai: 就绪时按钮可用")
    check(ap.tick.isActive(), "ai: 计时器运行")
    check(win.home_btn.isVisible(), "12_ai_ready: 返回主页按钮可见")
    check(win.home_btn.width() >= 64 and win.home_btn.height() >= 64, "12_ai_ready: 返回按钮 ≥64×64")
    shot("12_ai_ready")
    win.go_home()
    check(not ap.tick.isActive() and ap.state == DISABLED, "ai: 返回首页后计时器停止")

    # 管理页：隐藏悬浮音量按钮（右上角是退出），页内有音量条且与面板同步
    win.go("admin")
    adm = win.pages["admin"]
    check(win.vol_btn.isHidden(), "管理页不显示悬浮音量按钮")
    adm.hw.volume.minus.click()
    check(abs(win.s.player.volume() - 0.7) < 1e-6 and adm.hw.volume.value.text() == "70%", "管理页音量 − 生效")
    check(win.vol_panel.control.value.text() == "70%", "管理页与观众面板音量同步")
    shot("13_admin_volume")
    win.go_home()
    check(win.current == "home", "返回首页")
    win.shutdown()
    print(f"\n截图目录：{out}")
    print("全部通过" if not failures else f"{len(failures)} 项失败")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/ui_shots"))
