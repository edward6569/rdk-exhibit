"""音频设备选择。

主方案：Qt QMediaDevices 枚举（Linux 上通常经由 PulseAudio/PipeWire），按配置关键字匹配 USB 设备。
回退：Qt 找不到 USB 设备、但 ALSA 里有 USB 声卡时，用 arecord/aplay + `plughw:CARD=<卡名>,DEV=0`
（按卡名而非序号，避免 card 序号漂移）。再不行且允许时，用系统默认设备。
"""
from __future__ import annotations

import logging
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtMultimedia import QAudioDevice, QMediaDevices

log = logging.getLogger(__name__)


@dataclass
class AlsaCard:
    index: int
    id: str
    name: str
    usb: bool
    capture_devs: list[int] = field(default_factory=list)
    playback_devs: list[int] = field(default_factory=list)

    def devs(self, kind: str) -> list[int]:
        return self.capture_devs if kind == "input" else self.playback_devs

    def plug(self, dev: int) -> str:
        return f"plughw:CARD={self.id},DEV={dev}"


def _pcm_devs(idx: int, suffix: str) -> list[int]:
    out = []
    for p in Path(f"/proc/asound/card{idx}").glob(f"pcm*{suffix}"):
        m = re.fullmatch(rf"pcm(\d+){suffix}", p.name)
        if m:
            out.append(int(m.group(1)))
    return sorted(out)


def list_alsa_cards() -> list[AlsaCard]:
    path = Path("/proc/asound/cards")
    if not sys.platform.startswith("linux") or not path.exists():
        return []
    cards = []
    for line in path.read_text(errors="ignore").splitlines():
        m = re.match(r"^\s*(\d+)\s+\[(\S+)\s*\]:\s*(.*)$", line)
        if m:
            idx = int(m.group(1))
            usb = Path(f"/proc/asound/card{idx}/usbid").exists() or "usb" in m.group(3).lower()
            cards.append(AlsaCard(idx, m.group(2), m.group(3).strip(), usb,
                                  _pcm_devs(idx, "c"), _pcm_devs(idx, "p")))
    return cards


@dataclass
class AudioRoute:
    kind: str  # "input" / "output"
    backend: str  # "qt" / "alsa" / "none"
    qt_device: QAudioDevice | None = None
    alsa: AlsaCard | None = None
    alsa_dev: int = 0
    matched_usb: bool = False

    @property
    def alsa_plug(self) -> str:
        return self.alsa.plug(self.alsa_dev) if self.alsa else ""

    @property
    def description(self) -> str:
        if self.backend == "qt" and self.qt_device is not None:
            return self.qt_device.description()
        if self.backend == "alsa" and self.alsa is not None:
            return f"ALSA {self.alsa_plug} ({self.alsa.name})"
        return "无可用设备"

    def summary(self) -> str:
        tag = "USB" if self.matched_usb else ("默认设备" if self.backend != "none" else "缺失")
        return f"[{self.backend}/{tag}] {self.description}"


def _text_of(dev: QAudioDevice) -> str:
    return f"{dev.description()} {bytes(dev.id()).decode(errors='ignore')}".lower()


def _match(text: str, include: list[str], exclude: list[str]) -> bool:
    if any(k.lower() in text for k in exclude):
        return False
    return any(k.lower() in text for k in include)


def qt_devices(kind: str) -> list[QAudioDevice]:
    return list(QMediaDevices.audioInputs() if kind == "input" else QMediaDevices.audioOutputs())


def pick_route(kind: str, cfg: dict) -> AudioRoute:
    a = cfg["audio"]
    include, exclude = a[f"{kind}_include"], a[f"{kind}_exclude"]
    for dev in qt_devices(kind):
        if _match(_text_of(dev), include, exclude):
            return AudioRoute(kind, "qt", qt_device=dev, matched_usb=True)
    tool = "arecord" if kind == "input" else "aplay"
    if shutil.which(tool):
        candidates = []
        for card in list_alsa_cards():
            text = f"{card.id} {card.name}".lower()
            if not card.usb or not card.devs(kind) or any(k.lower() in text for k in exclude):
                continue
            # 名称命中 include 关键字的排在前面
            candidates.append((0 if any(k.lower() in text for k in include) else 1, card.index, card))
        if candidates:
            card = min(candidates)[2]
            return AudioRoute(kind, "alsa", alsa=card, alsa_dev=card.devs(kind)[0], matched_usb=True)
    if a.get("fallback_to_default", True):
        dev = QMediaDevices.defaultAudioInput() if kind == "input" else QMediaDevices.defaultAudioOutput()
        if not dev.isNull():
            return AudioRoute(kind, "qt", qt_device=dev)
    return AudioRoute(kind, "none")


class AudioRouter(QObject):
    """每次录音/播放前调用 route() 取当前设备；设备插拔时发出 devicesChanged 并写日志。"""

    devicesChanged = Signal()

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self._cfg = cfg
        self._md = QMediaDevices(self)
        self._md.audioInputsChanged.connect(self._on_changed)
        self._md.audioOutputsChanged.connect(self._on_changed)
        self._last: dict[str, str] = {}
        self.route("input")
        self.route("output")

    def route(self, kind: str) -> AudioRoute:
        r = pick_route(kind, self._cfg)
        s = r.summary()
        if self._last.get(kind) != s:
            (log.info if r.matched_usb else log.warning)("音频%s设备：%s", "输入" if kind == "input" else "输出", s)
            self._last[kind] = s
        return r

    def _on_changed(self):
        self.route("input")
        self.route("output")
        self.devicesChanged.emit()


def device_report(cfg: dict) -> str:
    lines = ["== Qt 音频输入 =="]
    lines += [f"  - {d.description()}  id={bytes(d.id()).decode(errors='ignore')}" for d in qt_devices("input")] or ["  (无)"]
    lines.append("== Qt 音频输出 ==")
    lines += [f"  - {d.description()}  id={bytes(d.id()).decode(errors='ignore')}" for d in qt_devices("output")] or ["  (无)"]
    lines.append("== ALSA 声卡 ==")
    lines += [f"  - card{c.index} [{c.id}] {c.name}{'  (USB)' if c.usb else ''}  录音设备{c.capture_devs} 播放设备{c.playback_devs}"
              for c in list_alsa_cards()] or ["  (无或非 Linux)"]
    lines.append("== 选用设备 ==")
    lines.append(f"  输入：{pick_route('input', cfg).summary()}")
    lines.append(f"  输出：{pick_route('output', cfg).summary()}")
    return "\n".join(lines)
