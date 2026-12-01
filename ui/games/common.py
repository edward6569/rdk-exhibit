"""小游戏公用：合成提示音、按钮样式、数据读取。"""
from __future__ import annotations

import logging
import math
import struct
import wave
from pathlib import Path

from PySide6.QtWidgets import QPushButton

from modules.paths import runtime_dir

from .. import theme

log = logging.getLogger(__name__)

RATE = 22050

# 音符序列：(频率 Hz, 时长 秒)。用正弦波 + 柔和包络合成，不依赖任何外部素材。
_SFX = {
    "match": [(659.25, 0.10), (880.0, 0.18)],                                   # 配对成功：上行两音
    "miss": [(392.0, 0.10), (311.13, 0.16)],                                    # 没配上 / 猜错：下行两音，音量更轻
    "win": [(523.25, 0.12), (659.25, 0.12), (783.99, 0.12), (1046.5, 0.36)],    # 过关：大三和弦琶音
}
_VOL = {"match": 0.45, "miss": 0.3, "win": 0.5}


def _synth(notes, vol: float) -> bytes:
    frames = bytearray()
    for freq, dur in notes:
        n = int(RATE * dur)
        attack = int(RATE * 0.01)
        for i in range(n):
            env = min(1.0, i / attack) if attack else 1.0
            env *= math.exp(-3.0 * i / n)  # 指数衰减，听起来像钟片
            v = math.sin(2 * math.pi * freq * i / RATE) + 0.25 * math.sin(4 * math.pi * freq * i / RATE)
            frames += struct.pack("<h", int(max(-1.0, min(1.0, v * env * vol / 1.25)) * 32767))
    frames += b"\x00\x00" * int(RATE * 0.05)  # 结尾留一点静音，避免爆音
    return bytes(frames)


def sfx_path(name: str) -> Path | None:
    """返回提示音 WAV 路径（首次调用时合成到临时目录）。失败返回 None，游戏照常进行。"""
    if name not in _SFX:
        return None
    path = runtime_dir() / "sfx" / f"{name}.wav"
    if path.is_file():
        return path
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with wave.open(str(tmp), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(_synth(_SFX[name], _VOL[name]))
        tmp.replace(path)
        return path
    except OSError as e:
        log.warning("提示音 %s 合成失败：%s", name, e)
        return None


def play_sfx(services, name: str):
    path = sfx_path(name)
    if path is not None:
        try:
            services.player.play(str(path))
        except Exception:  # noqa: BLE001  音效失败不影响游戏
            log.exception("播放提示音 %s 失败", name)


def big_button(text: str, primary: bool = False, px: int = theme.FONT_H2, height: int = 72) -> QPushButton:
    """大号触摸按钮；primary 为金底深红字。"""
    b = QPushButton(text)
    b.setMinimumHeight(height)
    if primary:
        b.setStyleSheet(f"""
            QPushButton {{ background: {theme.ACCENT}; color: {theme.PANEL}; border: none; border-radius: 14px;
                           font-size: {px}px; font-weight: bold; }}
            QPushButton:pressed {{ background: {theme.ACCENT_DARK}; }}
            QPushButton:disabled {{ background: {theme.PANEL}; color: {theme.MUTED}; }}""")
    else:
        b.setStyleSheet(f"QPushButton {{ font-size: {px}px; border-radius: 14px; }}")
    return b


def section(data, key: str) -> dict:
    """读取 data/games.json 的某一节；缺失或格式不对时返回空字典（页面使用内置默认值）。"""
    if isinstance(data, dict) and isinstance(data.get(key), dict):
        return data[key]
    return {}


def text(v, default: str = "") -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    return default
