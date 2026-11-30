"""AI 对讲配置：只从外部目录读取 config/ai.json（含密钥，不打包进可执行文件）。

开发调试：环境变量 EXHIBIT_AI_MOCK=1（或 main.py --mock-ai）使用模拟供应商，不联网。
"""
from __future__ import annotations

import copy
import json
import logging
import os

from ..paths import external_only, find_resource

log = logging.getLogger(__name__)

DEFAULTS: dict = {
    "enabled": True,
    "asr": {"provider": "aliyun", "access_key_id": "", "access_key_secret": "", "appkey": "", "region": "cn-shanghai",
            "timeout": 8},
    "llm": {"provider": "openai_compatible", "base_url": "https://api.deepseek.com", "model": "deepseek-chat",
            "api_key": "", "temperature": 0.7, "max_tokens": 1024, "timeout": 10},
    "tts": {"provider": "aliyun", "access_key_id": "", "access_key_secret": "", "appkey": "", "region": "cn-shanghai",
            "voice": "aitong", "volume": 50, "speech_rate": 0, "pitch_rate": 0, "timeout": 8},
    "limits": {"max_rounds": 5, "max_seconds": 180, "round_total_timeout": 20, "max_consecutive_failures": 3,
               "daily_max_rounds": 500},
    "system_prompt": "",
    "sensitive_words_file": "config/sensitive_words.txt",
}

MOCK: dict = {
    "asr": {"provider": "mock"},
    "llm": {"provider": "mock"},
    "tts": {"provider": "mock"},
}


def _merge(base: dict, over: dict) -> dict:
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def mock_enabled() -> bool:
    return os.environ.get("EXHIBIT_AI_MOCK") == "1"


def load_ai_config() -> dict | None:
    """返回合并默认值后的配置；未配置（或配置损坏、enabled=false）返回 None。"""
    cfg = copy.deepcopy(DEFAULTS)
    if mock_enabled():
        _merge(cfg, MOCK)
        mock_override = os.environ.get("EXHIBIT_AI_MOCK_FAIL", "")
        if mock_override:
            cfg["mock_fail"] = mock_override
        _fill_prompt(cfg)
        return cfg
    path = external_only("config/ai.json")
    if path is None:
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("顶层必须是 JSON 对象")
        _merge(cfg, data)
    except (OSError, ValueError, TypeError) as e:
        log.error("AI 配置 %s 读取失败，AI 对讲暂停：%s", path, e)
        return None
    if not cfg.get("enabled", True):
        return None
    _fill_prompt(cfg)
    return cfg


def _fill_prompt(cfg: dict):
    if not str(cfg.get("system_prompt") or "").strip():
        tpl = find_resource("config/ai.example.json")
        try:
            with open(tpl, encoding="utf-8") as f:
                cfg["system_prompt"] = json.load(f).get("system_prompt", "")
        except (OSError, ValueError, TypeError):
            log.error("system_prompt 为空且无法读取模板，LLM 将缺少儿童内容约束")


def missing_keys(cfg: dict) -> list[str]:
    """列出未填写的必需密钥（mock 供应商不需要）。"""
    required = {
        "aliyun": ("access_key_id", "access_key_secret", "appkey"),
        "baidu": ("api_key", "secret_key"),
        "openai_compatible": ("api_key",), "deepseek": ("api_key",), "doubao": ("api_key",),
        "mock": (),
    }
    out = []
    for part in ("asr", "llm", "tts"):
        sec = cfg.get(part) or {}
        keys = required.get(str(sec.get("provider") or ""), ())
        out += [f"{part}.{k}" for k in keys if not str(sec.get(k) or "").strip()]
    return out
