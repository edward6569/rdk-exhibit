"""屏幕分辨率检测与缩放。

界面按 1024×600 设计（逻辑像素）。接到其他分辨率的屏幕（例如开发期的 1920×1080 显示器）时，
在创建 QApplication 之前设置 QT_SCALE_FACTOR，让同一套布局铺满屏幕；在 1024×600 屏上缩放为 1.0。
必须在 QApplication 创建前调用 configure_scaling()。
"""
from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)


def _size_from_xrandr() -> tuple[int, int] | None:
    if not os.environ.get("DISPLAY"):
        return None
    try:
        out = subprocess.run(["xrandr", "--current"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    # 按输出口解析（Screen 行的 current 是整个虚拟桌面，多屏时不对）；优先 primary
    outs = re.findall(r"^(\S+) connected (primary )?(\d+)x(\d+)\+\d+\+\d+", out, re.M)
    if outs:
        name, _prim, w, h = next((o for o in outs if o[1]), outs[0])
        log.debug("xrandr 输出口 %s %sx%s", name, w, h)
        return int(w), int(h)
    m = re.search(r"current (\d+) x (\d+)", out)
    return (int(m.group(1)), int(m.group(2))) if m else None


def _size_from_drm() -> tuple[int, int] | None:
    for status in sorted(Path("/sys/class/drm").glob("card*-*/status")):
        try:
            if status.read_text().strip() != "connected":
                continue
            first = (status.parent / "modes").read_text().splitlines()[0]
        except (OSError, IndexError):
            continue
        m = re.match(r"(\d+)x(\d+)", first)
        if m:
            return int(m.group(1)), int(m.group(2))
    return None


def _size_from_windows() -> tuple[int, int] | None:
    """读取物理分辨率，但不改变进程级 DPI 感知（否则会与 Qt 自己的设置冲突）。"""
    try:
        import ctypes

        user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
        user32.GetDC.restype = ctypes.c_void_p
        user32.GetDC.argtypes = [ctypes.c_void_p]
        user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        gdi32.GetDeviceCaps.argtypes = [ctypes.c_void_p, ctypes.c_int]
        hdc = user32.GetDC(None)
        try:
            return gdi32.GetDeviceCaps(hdc, 118), gdi32.GetDeviceCaps(hdc, 117)  # DESKTOPHORZRES/VERTRES
        finally:
            user32.ReleaseDC(None, hdc)
    except Exception:  # noqa: BLE001
        return None


def detect_screen_size() -> tuple[int, int] | None:
    """返回物理像素分辨率；检测不到返回 None。"""
    if sys.platform.startswith("win"):
        return _size_from_windows()
    return _size_from_xrandr() or _size_from_drm()


def _parse_factor(raw) -> float | None:
    """数字 → 该值；"auto"/空/非法 → None（表示自动）。"""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw) if raw > 0 else None
    if isinstance(raw, str) and raw.strip().lower() not in ("", "auto"):
        try:
            v = float(raw)
            return v if v > 0 else None
        except ValueError:
            log.error("display.scale_factor=%r 无法识别，按自动处理", raw)
    return None


def configure_scaling(cfg: dict, kiosk: bool) -> float:
    """设置 Qt 缩放相关环境变量，返回采用的缩放系数。kiosk=False 时为开发窗口模式。"""
    if not kiosk:
        # 开发窗口模式：固定 1024×600 窗口，交给操作系统自身的 DPI 缩放
        return 1.0
    # 关闭平台 DPI 自动缩放，只让我们算出的 QT_SCALE_FACTOR 生效（避免两者相乘）
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
    if "QT_SCALE_FACTOR" in os.environ:  # 手动指定时尊重手动值
        try:
            return float(os.environ["QT_SCALE_FACTOR"])
        except ValueError:
            del os.environ["QT_SCALE_FACTOR"]
    d = cfg["display"]
    factor = _parse_factor(d.get("scale_factor", "auto"))
    if factor is None:
        size = detect_screen_size()
        dw, dh = d.get("design_width") or 0, d.get("design_height") or 0
        if size and dw > 0 and dh > 0:
            factor = min(size[0] / dw, size[1] / dh)
            log.info("检测到屏幕 %dx%d，自动缩放 %.3f", size[0], size[1], factor)
        else:
            factor = 1.0
            log.warning("未检测到屏幕分辨率，缩放按 1.0")
    factor = max(0.5, factor)
    os.environ["QT_SCALE_FACTOR"] = f"{factor:.4f}"
    return factor
