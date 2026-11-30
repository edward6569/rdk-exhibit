"""RDK X5“两弹一星”触摸展览应用入口。

用法：
  rdk-exhibit                 全屏 kiosk 运行（目前展览页面尚未完成，先进入硬件自检页）
  rdk-exhibit --windowed      开发模式：1024×600 窗口（Ctrl+Shift+Q 退出）
  rdk-exhibit --hwcheck       硬件自检页
  rdk-exhibit --report        只在终端打印屏幕/触摸/音频设备报告（无需显示器，可通过 SSH 运行）
  rdk-exhibit --audio-test    命令行音频自检：播放测试音并录音 3 秒
  rdk-exhibit --ai-test       AI 对讲链路自检：用真实接口跑一轮（不需要麦克风）
  rdk-exhibit --mock-ai       AI 对讲使用模拟供应商（不联网）
  rdk-exhibit --screenshot F  启动 3 秒后把窗口截图保存到 F 并退出（远程查看界面用）
"""
from __future__ import annotations

import argparse
import logging
import os
import sys

from modules.appconfig import load_app_config
from modules.log import setup_logging

log = logging.getLogger("main")


def parse_args():
    p = argparse.ArgumentParser(prog="rdk-exhibit")
    p.add_argument("--windowed", action="store_true")
    p.add_argument("--hwcheck", action="store_true")
    p.add_argument("--report", action="store_true")
    p.add_argument("--audio-test", action="store_true")
    p.add_argument("--screenshot", metavar="PATH")
    p.add_argument("--page", metavar="NAME", help="启动后直接进入某页（调试/截图用）")
    p.add_argument("--mock-ai", action="store_true", help="AI 对讲使用模拟供应商（不联网，开发调试用）")
    p.add_argument("--ai-test", action="store_true", help="AI 对讲链路自检（真实接口，不需要麦克风）")
    p.add_argument("--screenshot-delay", type=float, default=3.0, metavar="SEC")
    return p.parse_args()


def run_report(cfg) -> int:
    # 有显示环境时用真实平台插件，屏幕/触摸信息才准确；SSH 无显示时退到 offscreen
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") or sys.platform.startswith("win")):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication

    from modules.hwreport import full_report

    _app = QGuiApplication(sys.argv)
    print(full_report(cfg))
    return 0


def run_audio_test(cfg) -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QGuiApplication

    from modules.audio import AudioRouter, Player, Recorder
    from modules.audio.wavutil import make_tone
    from modules.paths import runtime_dir

    app = QGuiApplication(sys.argv)
    router = AudioRouter(cfg)
    player, rec = Player(router, cfg), Recorder(router, cfg)
    result = {"code": 1}
    peak = [0.0]

    def fail(msg):
        print("FAIL:", msg)
        app.exit(1)

    def on_rec_done(path, seconds):
        print(f"录音完成：{seconds:.2f} 秒，峰值电平 {peak[0]:.2f} → {path}")
        if peak[0] < 0.01:
            print("WARN: 录到的是静音（麦克风未接、被静音或选错设备）")
            result["code"] = 2
        else:
            result["code"] = 0
        app.exit(result["code"])

    def start_rec():
        print(f"录音 3 秒（输入：{router.route('input').summary()}）…")
        rec.start(max_seconds=3)

    rec.level.connect(lambda v: peak.__setitem__(0, max(peak[0], v)))
    rec.finished.connect(on_rec_done)
    rec.failed.connect(fail)
    player.failed.connect(fail)
    player.finished.connect(start_rec)
    print(f"播放测试音（输出：{router.route('output').summary()}）…")
    if not player.play(make_tone(str(runtime_dir() / "tone.wav"))):
        return 1
    QTimer.singleShot(15000, lambda: fail("超时"))
    app.exec()
    return result["code"]


def main() -> int:
    args = parse_args()
    if args.mock_ai:
        os.environ["EXHIBIT_AI_MOCK"] = "1"
    setup_logging("INFO")  # 先配置日志，配置文件读取错误也能输出
    cfg = load_app_config()
    setup_logging(cfg["logging"]["level"])

    if args.report:
        return run_report(cfg)
    if args.ai_test:
        from modules.ai import selftest

        return selftest.run()
    if args.audio_test:
        return run_audio_test(cfg)

    from modules.display import configure_scaling
    from modules.kiosk import apply_kiosk, is_kiosk_mode

    configure_scaling(cfg, is_kiosk_mode(cfg, args.windowed))

    from pathlib import Path

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from modules.fonts import load_fonts
    from ui.hwcheck_page import HwCheckPage

    app = QApplication(sys.argv)
    load_fonts(app)
    if args.hwcheck:
        win = HwCheckPage(cfg)
        win.exitRequested.connect(app.quit)
    else:
        from ui.app_window import AppWindow

        win = AppWindow(cfg)
        if args.page:
            win.go(args.page)
    app.aboutToQuit.connect(win.shutdown)
    apply_kiosk(app, win, cfg, args.windowed)

    if args.screenshot:
        out = Path(args.screenshot).expanduser().resolve()

        def grab():
            try:
                out.parent.mkdir(parents=True, exist_ok=True)
                ok = win.grab().save(str(out))
            except OSError as e:
                log.error("截图失败：%s", e)
                ok = False
            print(("截图已保存：" if ok else "截图失败：") + str(out))
            app.exit(0 if ok else 1)
        QTimer.singleShot(int(args.screenshot_delay * 1000), grab)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
