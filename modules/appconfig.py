"""运行参数（config/app.json）。外部文件覆盖内置文件，二者都缺省时使用 DEFAULTS。"""
from __future__ import annotations

import copy
import json
import logging

from .paths import external_root, resource_path

log = logging.getLogger(__name__)

DEFAULTS: dict = {
    "display": {
        "design_width": 1024,
        "design_height": 600,
        # "auto"：按实际屏幕分辨率 / 设计分辨率自动缩放；也可填数字，如 1.0
        "scale_factor": "auto",
        "fullscreen": True,
        "hide_cursor": True,
    },
    "audio": {
        # 设备匹配：description 或设备 id 中包含 include 任一关键字、且不含 exclude 任一关键字
        "input_include": ["USB"],
        "input_exclude": ["Monitor", "duplex-audio", "simple-card", "HDMI"],
        "output_include": ["USB"],
        "output_exclude": ["duplex-audio", "simple-card", "HDMI"],
        # 找不到 USB 设备时是否回退到系统默认设备（False 则报“未找到设备”）
        "fallback_to_default": True,
        "volume": 0.8,
        "record_max_seconds": 8,
        "record_min_seconds": 0.5,
        "sample_rate": 16000,
    },
    "kiosk": {
        "idle_timeout_seconds": 90,
        "admin_taps": 5,
        "admin_tap_window_seconds": 3,
        "admin_password_sha256": "",
    },
    # 小游戏（默认开启）：首页右侧出现“趣味互动”入口；设为 false 则与无游戏版完全一致
    "games": {"enabled": True},
    "logging": {"level": "INFO"},
}


def _type_ok(default, value) -> bool:
    if default is None:
        return True
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, (int, float)):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if isinstance(default, str):
        # 如 scale_factor 默认 "auto"，也允许填数字
        return isinstance(value, (str, int, float)) and not isinstance(value, bool)
    return isinstance(value, type(default))


def _merge(base: dict, over: dict, where: str = "") -> dict:
    for k, v in over.items():
        key = f"{where}{k}"
        if k in base and isinstance(base[k], dict):
            if isinstance(v, dict):
                _merge(base[k], v, key + ".")
            else:
                log.error("配置项 %s 应为对象，已忽略", key)
        elif k in base and not _type_ok(base[k], v):
            log.error("配置项 %s 类型不正确（%r），沿用默认值 %r", key, v, base[k])
        else:
            base[k] = v
    return base


_config: dict | None = None


def load_app_config(reload: bool = False) -> dict:
    global _config
    if _config is not None and not reload:
        return _config
    cfg = copy.deepcopy(DEFAULTS)
    for path in (resource_path("config/app.json"), external_root() / "config/app.json"):
        if not path.is_file():
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("顶层必须是 JSON 对象")
            trial = _merge(copy.deepcopy(cfg), data)
        except (OSError, ValueError, TypeError) as e:
            log.error("配置文件 %s 读取失败，已忽略：%s", path, e)
            continue
        cfg = trial
        log.info("已加载配置 %s", path)
    _config = cfg
    return cfg
