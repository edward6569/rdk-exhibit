"""资源路径解析。

查找顺序：外部覆盖目录（EXHIBIT_HOME，默认 /opt/rdk-exhibit） → 可执行文件内置资源
（PyInstaller 的 sys._MEIPASS；源码运行时为项目根目录）。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

DEFAULT_EXTERNAL_HOME = "/opt/rdk-exhibit"


def bundled_root() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base)
    return Path(__file__).resolve().parent.parent


def external_root() -> Path:
    return Path(os.environ.get("EXHIBIT_HOME", DEFAULT_EXTERNAL_HOME))


def resource_path(rel: str) -> Path:
    """只取内置资源。"""
    return bundled_root() / rel


def find_resource(rel: str) -> Path | None:
    """外部优先，其次内置；都不存在返回 None。"""
    for root in (external_root(), bundled_root()):
        p = root / rel
        if p.is_file():
            return p
    return None


def external_only(rel: str) -> Path | None:
    """只从外部目录读取（用于 config/ai.json 这类含密钥的文件）。"""
    p = external_root() / rel
    return p if p.is_file() else None


def runtime_dir() -> Path:
    """临时文件目录（录音、TTS 音频），用完即删。"""
    d = Path(tempfile.gettempdir()) / "rdk-exhibit"
    d.mkdir(parents=True, exist_ok=True)
    return d
