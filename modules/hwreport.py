"""硬件信息汇总（自检页和 --report 命令行共用）。"""
from __future__ import annotations

import platform

from PySide6 import __version__ as pyside_version
from PySide6.QtGui import QGuiApplication

from .audio.devices import device_report
from .display import detect_screen_size
from .paths import find_resource
from .touch import evdev_touch_devices, qt_touch_devices


def screen_report() -> str:
    lines = ["== 屏幕 =="]
    size = detect_screen_size()
    lines.append(f"  检测到物理分辨率：{f'{size[0]}x{size[1]}' if size else '未知'}")
    lines.append(f"  Qt 平台插件：{QGuiApplication.platformName()}")
    for s in QGuiApplication.screens():
        g = s.geometry()
        lines.append(f"  {s.name()}: 逻辑 {g.width()}x{g.height()}  DPR {s.devicePixelRatio():.3f}")
    return "\n".join(lines)


def touch_report() -> str:
    lines = ["== 触摸设备 =="]
    devs = qt_touch_devices() + evdev_touch_devices()
    lines += [f"  - [{d.source}] {d.name} {d.detail}" for d in devs] or ["  (未检测到触摸屏)"]
    return "\n".join(lines)


def app_version() -> str:
    p = find_resource("config/VERSION")
    try:
        return p.read_text(encoding="utf-8").strip() if p else "开发版"
    except OSError:
        return "未知"


def full_report(cfg: dict) -> str:
    head = (f"== 系统 ==\n  程序版本 {app_version()}\n"
            f"  {platform.platform()}  Python {platform.python_version()}  PySide6 {pyside_version}")
    return "\n".join([head, screen_report(), touch_report(), device_report(cfg)])
