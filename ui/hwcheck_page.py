"""硬件自检页：屏幕/触摸/音频设备信息，测试音、录音回放、触摸坐标测试。
到货后接上触摸屏和 USB 音箱，运行 `rdk-exhibit --hwcheck` 即可逐项确认。之后也作为管理员页的一部分。
"""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QPushButton, QVBoxLayout,
                               QWidget)

from modules.audio import AudioRouter, Player, Recorder
from modules.audio.wavutil import make_tone
from modules.hwreport import full_report
from modules.paths import runtime_dir
from modules.touch import TouchTestCanvas, enable_kinetic_scroll

from . import theme
from .volume import VolumeControl

log = logging.getLogger(__name__)

STYLE = f"""
QWidget#hwcheck {{ background: {theme.BG}; color: {theme.TEXT}; }}
QLabel {{ color: {theme.TEXT}; }}
QPlainTextEdit {{ background: {theme.PANEL}; color: {theme.SUBTEXT}; border: none; font-size: 11pt; }}
QPushButton {{ background: {theme.CARD}; color: white; border: none; border-radius: 10px; font-size: 14pt; padding: 6px; }}
QPushButton:pressed {{ background: {theme.ACCENT}; color: {theme.BG}; }}
QPushButton:disabled {{ background: {theme.PANEL}; color: {theme.MUTED}; }}
QProgressBar {{ background: {theme.PANEL}; border: none; border-radius: 6px; height: 14px; }}
QProgressBar::chunk {{ background: {theme.OK}; border-radius: 6px; }}
"""


def _btn(text: str) -> QPushButton:
    b = QPushButton(text)
    b.setMinimumSize(96, 64)
    return b


class HwCheckPage(QWidget):
    exitRequested = Signal()

    def __init__(self, cfg: dict, parent=None, router: AudioRouter | None = None, player: Player | None = None,
                 exit_text: str = "退出"):
        super().__init__(parent)
        self.setObjectName("hwcheck")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(STYLE)
        self._cfg = cfg
        self._router = router or AudioRouter(cfg, self)
        self._rec = Recorder(self._router, cfg, self)
        self._player = player or Player(self._router, cfg, self)
        self._last_wav = ""

        title = QLabel("硬件自检")
        title.setStyleSheet("font-size: 20pt; font-weight: bold;")
        self.btn_exit = _btn(exit_text)
        top = QHBoxLayout()
        top.addSpacing(70)  # 左上角留给“返回主页”按钮的安全区
        top.addWidget(title)
        top.addStretch()
        vol_lb = QLabel("音量")
        vol_lb.setStyleSheet(f"font-size: 14pt; color: {theme.SUBTEXT};")
        self.volume = VolumeControl(self._player, compact=True)
        top.addWidget(vol_lb)
        top.addWidget(self.volume)
        top.addSpacing(16)
        top.addWidget(self.btn_exit)

        self.info = QPlainTextEdit(readOnly=True)
        self.info.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        enable_kinetic_scroll(self.info)
        self.status = QLabel("就绪")
        self.status.setWordWrap(True)
        self.meter = QProgressBar(maximum=100, textVisible=False)

        self.btn_refresh, self.btn_tone = _btn("刷新"), _btn("测试音")
        self.btn_rec, self.btn_play = _btn("录 3 秒"), _btn("回放")
        self.btn_play.setEnabled(False)
        row = QHBoxLayout()
        for b in (self.btn_refresh, self.btn_tone, self.btn_rec, self.btn_play):
            row.addWidget(b)

        left = QVBoxLayout()
        left.addWidget(self.info, 1)
        left.addLayout(row)
        left.addWidget(self.meter)
        left.addWidget(self.status)

        self.canvas = TouchTestCanvas()
        self.canvas.BG, self.canvas.FG = theme.PANEL, theme.SUBTEXT
        self.btn_reset_touch = _btn("重置触摸测试")
        right = QVBoxLayout()
        right.addWidget(self.canvas, 1)
        right.addWidget(self.btn_reset_touch)

        body = QHBoxLayout()
        body.addLayout(left, 5)
        body.addLayout(right, 4)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 12)
        root.addLayout(top)
        root.addLayout(body, 1)

        self.btn_exit.clicked.connect(self.exitRequested)
        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_tone.clicked.connect(self._play_tone)
        self.btn_rec.clicked.connect(self._record)
        self.btn_play.clicked.connect(self._playback)
        self.btn_reset_touch.clicked.connect(self.canvas.reset)
        self._router.devicesChanged.connect(self.refresh)
        self._rec.level.connect(lambda v: self.meter.setValue(int(v * 100)))
        self._rec.finished.connect(self._on_rec_done)
        self._rec.failed.connect(lambda m: self._set_status(f"录音失败：{m}", rec_done=True))
        self._player.started.connect(lambda: self._set_status("正在播放…"))
        self._player.finished.connect(lambda: self._set_status("播放完成"))
        self._player.failed.connect(lambda m: self._set_status(f"播放失败：{m}"))
        self.refresh()

    def refresh(self):
        self.info.setPlainText(full_report(self._cfg))

    def _set_status(self, text: str, rec_done: bool = False):
        log.info(text)
        self.status.setText(text)
        if rec_done:
            self.btn_rec.setEnabled(True)
            self.meter.setValue(0)

    def _play_tone(self):
        path = make_tone(str(runtime_dir() / "tone.wav"))
        self._player.play(path)

    def _record(self):
        self._player.stop()
        if self._rec.start(max_seconds=3):
            self.btn_rec.setEnabled(False)
            self._set_status(f"正在录音 3 秒…（{self._router.route('input').description}）")

    def _on_rec_done(self, path: str, seconds: float):
        self._last_wav = path
        self.btn_play.setEnabled(True)
        self._set_status(f"录音完成 {seconds:.1f} 秒 → {path}", rec_done=True)

    def _playback(self):
        if self._last_wav:
            self._player.play(self._last_wav)

    def shutdown(self):
        """离开页面时调用：立即停止所有音频。"""
        self._rec.cancel()
        self._player.stop()
