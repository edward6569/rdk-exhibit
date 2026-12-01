"""播放：本地解说与 TTS 回复统一入口。

Qt 后端：QMediaPlayer + QAudioOutput（输出设备取自 AudioRouter）。支持 wav/mp3 等。
ALSA 后端：aplay 子进程，仅支持 WAV（AI 的 TTS 应请求 WAV 格式以兼容此回退）。
"""
from __future__ import annotations

import audioop
import logging
import subprocess
import wave

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from ..paths import runtime_dir
from .devices import AudioRouter

log = logging.getLogger(__name__)


class Player(QObject):
    started = Signal()
    finished = Signal()
    failed = Signal(str)
    volumeChanged = Signal(float, bool)  # (音量 0–1, 是否静音)

    def __init__(self, router: AudioRouter, cfg: dict, parent=None):
        super().__init__(parent)
        self._router = router
        # 音量只在内存里调整，不写回配置：重启后恢复 config 中的默认值
        self._volume = max(0.0, min(1.0, float(cfg["audio"].get("volume", 0.8))))
        self._muted = False
        self._mp = QMediaPlayer(self)
        self._mp.mediaStatusChanged.connect(self._on_status)
        self._mp.errorOccurred.connect(self._on_error)
        self._out: QAudioOutput | None = None
        self._proc: subprocess.Popen | None = None
        self._poll = QTimer(self)
        self._poll.setInterval(100)
        self._poll.timeout.connect(self._check_proc)
        self._active = False

    def is_playing(self) -> bool:
        return self._active

    def volume(self) -> float:
        return self._volume

    def is_muted(self) -> bool:
        return self._muted

    def effective_volume(self) -> float:
        return 0.0 if self._muted else self._volume

    def set_volume(self, v: float):
        v = round(max(0.0, min(1.0, v)), 2)
        if v == self._volume:
            return
        self._volume = v
        self._apply()

    def set_muted(self, muted: bool):
        if muted == self._muted:
            return
        self._muted = muted
        self._apply()

    def _apply(self):
        # Qt 后端正在播放时立即生效；ALSA 回退在下一次播放时生效
        if self._out is not None:
            self._out.setVolume(self.effective_volume())
        self.volumeChanged.emit(self._volume, self._muted)

    def play(self, path: str) -> bool:
        self.stop()
        route = self._router.route("output")
        if route.backend == "qt":
            if self._out is not None:
                self._out.deleteLater()
            self._out = QAudioOutput(route.qt_device, self)
            self._out.setVolume(self.effective_volume())
            self._mp.setAudioOutput(self._out)
            self._mp.setSource(QUrl.fromLocalFile(path))
            self._active = True
            self._mp.play()
            self.started.emit()
            return True
        if route.backend == "alsa":
            if not path.lower().endswith(".wav"):
                self.failed.emit("ALSA 回退播放只支持 WAV")
                return False
            try:
                src = self._scaled_wav(path) if self.effective_volume() < 0.999 else path
                self._proc = subprocess.Popen(["aplay", "-q", "-D", route.alsa_plug, src],
                                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            except (OSError, wave.Error, EOFError) as e:
                log.exception("aplay 启动失败")
                self._proc = None
                self.failed.emit(f"aplay 启动失败：{e}")
                return False
            self._active = True
            self._poll.start()
            self.started.emit()
            return True
        self.failed.emit("未找到播放设备")
        return False

    def _scaled_wav(self, path: str) -> str:
        """ALSA 回退没有软件音量，按配置音量缩放后写临时 WAV。"""
        with wave.open(path, "rb") as r:
            params, frames = r.getparams(), r.readframes(r.getnframes())
        out = str(runtime_dir() / "play-scaled.wav")
        with wave.open(out, "wb") as w:
            w.setparams(params)
            w.writeframes(audioop.mul(frames, params.sampwidth, self.effective_volume()))
        return out

    def stop(self):
        """立即停止，不发 finished。"""
        self._active = False
        self._poll.stop()
        if self._mp.playbackState() != QMediaPlayer.PlaybackState.StoppedState:
            self._mp.stop()
        self._mp.setSource(QUrl())
        if self._proc is not None:
            if self._proc.poll() is None:
                self._proc.kill()
                try:
                    self._proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
            if self._proc.stderr and not self._proc.stderr.closed:
                self._proc.stderr.close()
        self._proc = None

    def _on_status(self, status):
        if self._active and status == QMediaPlayer.MediaStatus.EndOfMedia:
            self._active = False
            self.finished.emit()
        elif self._active and status == QMediaPlayer.MediaStatus.InvalidMedia:
            self._active = False
            self.failed.emit("无法播放该音频文件")

    def _on_error(self, error, text):
        if error != QMediaPlayer.Error.NoError and self._active:
            self._active = False
            log.error("播放错误：%s", text)
            self.failed.emit(text or "播放失败")

    def _check_proc(self):
        if self._proc is None:
            return
        code = self._proc.poll()
        if code is None:
            return
        self._poll.stop()
        err = self._proc.stderr.read().decode(errors="ignore").strip()
        self._proc.stderr.close()
        self._proc = None
        if not self._active:
            return
        self._active = False
        if code == 0:
            self.finished.emit()
        else:
            self.failed.emit(f"aplay 失败：{err}")
