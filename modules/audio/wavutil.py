"""PCM 转换与 WAV 读写（基于标准库 audioop，Python 3.10 可用）。"""
from __future__ import annotations

import audioop
import math
import wave
from array import array

TARGET_RATE = 16000


def to_int16_mono(data: bytes, channels: int, fmt: str) -> bytes:
    """任意常见采样格式 → 16-bit 单声道（不改采样率）。fmt: uint8 / int16 / int32 / float32。"""
    width = {"uint8": 1, "int16": 2, "int32": 4, "float32": 4}[fmt]
    frame = width * channels
    data = data[: len(data) - len(data) % frame]
    if fmt == "uint8":
        data = audioop.lin2lin(audioop.bias(data, 1, -128), 1, 2)
    elif fmt == "int32":
        data = audioop.lin2lin(data, 4, 2)
    elif fmt == "float32":
        a = array("f")
        a.frombytes(data)
        data = array("h", (max(-32768, min(32767, int(x * 32767))) for x in a)).tobytes()
    if channels == 2:
        data = audioop.tomono(data, 2, 0.5, 0.5)
    elif channels > 2:
        a = array("h")
        a.frombytes(data)
        data = a[0::channels].tobytes()
    return data


def resample_int16_mono(data: bytes, rate: int, target: int = TARGET_RATE) -> bytes:
    if rate == target:
        return data
    out, _ = audioop.ratecv(data, 2, 1, rate, target, None)
    return out


def rms_level(int16_mono: bytes) -> float:
    """0.0–1.0 的音量电平。"""
    if len(int16_mono) < 2:
        return 0.0
    return min(1.0, audioop.rms(int16_mono, 2) / 32768 * 4)


def write_wav(path: str, pcm: bytes, rate: int = TARGET_RATE, channels: int = 1) -> None:
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


def fix_wav_header(path: str) -> float:
    """按实际数据长度重写 WAV 头，返回真实时长（秒）。

    流式返回的 WAV（如阿里云 TTS）头部常写一个预估/最大长度，播放器会按头部时长等待，
    导致“正在说”状态多停留一段静音。"""
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        return 0.0
    # 解析 fmt / data 块，不依赖头部里的 data 长度
    pos, fmt, data_off = 12, None, -1
    while pos + 8 <= len(raw):
        cid, size = raw[pos:pos + 4], int.from_bytes(raw[pos + 4:pos + 8], "little")
        if cid == b"fmt ":
            fmt = raw[pos + 8:pos + 8 + 16]
        elif cid == b"data":
            data_off = pos + 8
            break
        pos += 8 + size + (size & 1)
    if fmt is None or data_off < 0:
        return 0.0
    channels = int.from_bytes(fmt[2:4], "little")
    rate = int.from_bytes(fmt[4:8], "little")
    width = int.from_bytes(fmt[14:16], "little") // 8
    frame = max(1, channels * width)
    pcm = raw[data_off:]
    pcm = pcm[: len(pcm) - len(pcm) % frame]
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(pcm)
    return len(pcm) / frame / float(rate or 1)


def wav_duration(path: str) -> float:
    try:
        with wave.open(path, "rb") as w:
            return w.getnframes() / float(w.getframerate() or 1)
    except (OSError, wave.Error, EOFError):
        return 0.0


def make_tone(path: str, freq: float = 880.0, seconds: float = 1.0, rate: int = 48000, volume: float = 0.3) -> str:
    n = int(seconds * rate)
    fade = int(0.02 * rate)
    samples = array("h")
    for i in range(n):
        env = min(1.0, i / fade, (n - i) / fade)
        samples.append(int(32767 * volume * env * math.sin(2 * math.pi * freq * i / rate)))
    write_wav(path, samples.tobytes(), rate)
    return path
