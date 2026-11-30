"""录音：输出 16 kHz / 单声道 / 16-bit PCM WAV。

Qt 后端：优先直接请求 16k/单声道/Int16；设备不支持时按设备首选格式录制，再转换重采样。
ALSA 后端：arecord 子进程，plughw 负责格式转换；停止时发送 SIGINT 让 arecord 写好 WAV 头。
设备中途出错（拔出、音频服务故障）或录音过短时发出 failed，而不是把空文件当成功交出去。
"""
from __future__ import annotations

import logging
import os
import signal
import subprocess
import uuid

from PySide6.QtCore import QElapsedTimer, QObject, Qt, QTimer, Signal
from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSource

from ..paths import runtime_dir
from . import wavutil
from .devices import AudioRouter

log = logging.getLogger(__name__)

_FMT_NAMES = {
    QAudioFormat.SampleFormat.UInt8: "uint8",
    QAudioFormat.SampleFormat.Int16: "int16",
    QAudioFormat.SampleFormat.Int32: "int32",
    QAudioFormat.SampleFormat.Float: "float32",
}
_WAV_HEADER = 44


class Recorder(QObject):
    finished = Signal(str, float)  # WAV 路径, 时长（秒）
    failed = Signal(str)
    level = Signal(float)  # 0.0–1.0，仅 Qt 后端提供

    def __init__(self, router: AudioRouter, cfg: dict, parent=None):
        super().__init__(parent)
        self._router = router
        a = cfg["audio"]
        self._max_s = float(a.get("record_max_seconds", 8))
        self._min_s = float(a.get("record_min_seconds", 0.5))
        self._rate = int(a.get("sample_rate", 16000))
        self._limit = QTimer(self)
        self._limit.setSingleShot(True)
        self._limit.timeout.connect(self.stop)
        self._clock = QElapsedTimer()
        self._backend = None
        self._source: QAudioSource | None = None
        self._io = None
        self._buf = bytearray()
        self._fmt: QAudioFormat | None = None
        self._proc: subprocess.Popen | None = None
        self._path = ""
        self._cur_max = self._max_s

    def is_recording(self) -> bool:
        return self._backend is not None

    def start(self, max_seconds: float | None = None) -> bool:
        if self.is_recording():
            self.cancel()
        self._cur_max = float(max_seconds or self._max_s)
        route = self._router.route("input")
        self._path = str(runtime_dir() / f"rec-{uuid.uuid4().hex[:8]}.wav")
        try:
            if route.backend == "qt":
                self._start_qt(route.qt_device)
            elif route.backend == "alsa":
                self._start_alsa(route.alsa_plug)
            else:
                self.failed.emit("未找到录音设备")
                return False
        except Exception as e:  # noqa: BLE001
            log.exception("录音启动失败")
            self._discard()
            self.failed.emit(f"录音启动失败：{e}")
            return False
        self._clock.start()
        self._limit.start(int(self._cur_max * 1000))
        return True

    # ---- Qt ----
    def _start_qt(self, device):
        fmt = QAudioFormat()
        fmt.setSampleRate(self._rate)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not device.isFormatSupported(fmt):
            fmt = device.preferredFormat()
            log.info("设备不支持 16k 单声道，改用 %d Hz / %d 声道 / %s 录制后转换",
                     fmt.sampleRate(), fmt.channelCount(), _FMT_NAMES.get(fmt.sampleFormat()))
        if fmt.sampleFormat() not in _FMT_NAMES:
            raise RuntimeError(f"不支持的采样格式 {fmt.sampleFormat()}")
        self._fmt = fmt
        self._buf = bytearray()
        self._source = QAudioSource(device, fmt, self)
        # 排队连接：_finish_qt 自己调用 stop() 时不会重入
        self._source.stateChanged.connect(self._on_qt_state, Qt.ConnectionType.QueuedConnection)
        self._backend = "qt"
        self._io = self._source.start()
        if self._io is None or self._source.error() != QAudio.Error.NoError:
            raise RuntimeError(f"QAudioSource 错误 {self._source.error()}")
        self._io.readyRead.connect(self._drain)

    def _on_qt_state(self, state):
        if self._backend != "qt" or self._source is None:
            return
        if state == QAudio.State.StoppedState and self._source.error() != QAudio.Error.NoError:
            err = self._source.error()
            log.error("录音设备中途出错：%s", err)
            self._discard()
            self.failed.emit(f"录音设备出错：{err}")

    def _drain(self):
        if self._io is None:
            return
        chunk = bytes(self._io.readAll().data())
        if not chunk:
            return
        self._buf += chunk
        mono = wavutil.to_int16_mono(chunk, self._fmt.channelCount(), _FMT_NAMES[self._fmt.sampleFormat()])
        self.level.emit(wavutil.rms_level(mono))

    def _finish_qt(self) -> float:
        self._drain()
        self._source.stop()
        fmt = self._fmt
        mono = wavutil.to_int16_mono(bytes(self._buf), fmt.channelCount(), _FMT_NAMES[fmt.sampleFormat()])
        pcm = wavutil.resample_int16_mono(mono, fmt.sampleRate(), self._rate)
        wavutil.write_wav(self._path, pcm, self._rate)
        return len(pcm) / 2 / self._rate

    # ---- ALSA ----
    def _start_alsa(self, plug: str):
        cmd = ["arecord", "-q", "-D", plug, "-f", "S16_LE", "-r", str(self._rate), "-c", "1",
               "-t", "wav", "-d", str(int(self._cur_max) + 2), self._path]
        self._proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self._backend = "alsa"
        QTimer.singleShot(400, self._check_alsa)

    def _check_alsa(self):
        if self._backend == "alsa" and self._proc and self._proc.poll() not in (None, 0):
            err = self._read_stderr()
            self._discard()
            self.failed.emit(f"arecord 失败：{err}")

    def _read_stderr(self) -> str:
        p = self._proc
        if p is None or p.stderr is None:
            return ""
        try:
            return p.stderr.read().decode(errors="ignore").strip()
        except (OSError, ValueError):
            return ""
        finally:
            p.stderr.close()

    def _finish_alsa(self) -> float:
        p = self._proc
        sent_int = False
        if p.poll() is None:
            p.send_signal(signal.SIGINT)
            sent_int = True
            try:
                p.wait(timeout=2)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
                raise RuntimeError("arecord 未能正常停止")
        rc = p.returncode
        err = self._read_stderr()
        size = os.path.getsize(self._path) if os.path.exists(self._path) else 0
        if (not sent_int and rc != 0) or size <= _WAV_HEADER:
            raise RuntimeError(f"arecord 异常退出（rc={rc}）：{err}")
        # 头部时长可能是预写的上限值（arecord 异常退出时不回写），以实际文件大小为准
        real = (size - _WAV_HEADER) / 2 / self._rate
        return min(wavutil.wav_duration(self._path) or real, real)

    # ---- 公共 ----
    def stop(self):
        """停止并输出 WAV（发出 finished 或 failed）。"""
        if not self.is_recording():
            return
        self._limit.stop()
        backend, path = self._backend, self._path
        try:
            seconds = self._finish_qt() if backend == "qt" else self._finish_alsa()
        except Exception as e:  # noqa: BLE001
            log.exception("录音结束处理失败")
            self._discard()
            self.failed.emit(f"录音失败：{e}")
            return
        if seconds < self._min_s:
            self._discard()
            self.failed.emit(f"录音过短或没有收到声音（{seconds:.1f} 秒）")
            return
        self._reset()
        self.finished.emit(path, seconds)

    def cancel(self):
        """立即停止并丢弃录音，不发信号（用于返回首页）。"""
        self._discard()

    def _discard(self):
        self._limit.stop()
        if self._source is not None:
            self._source.stop()
        if self._proc is not None:
            if self._proc.poll() is None:
                self._proc.kill()
                try:
                    self._proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
            if self._proc.stderr and not self._proc.stderr.closed:
                self._proc.stderr.close()
        path = self._path
        self._reset()
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass

    def _reset(self):
        if self._source is not None:
            self._source.deleteLater()
        self._source = self._io = self._proc = None
        self._backend = None
        self._buf = bytearray()
