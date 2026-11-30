"""展览内容读取：data/*.json 与 assets/ 资源。外部覆盖目录优先（见 paths.find_resource）。

JSON 解析失败时回退到内置版本并记录日志，不崩溃。
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from .paths import external_root, find_resource, resource_path

log = logging.getLogger(__name__)


class Content:
    def __init__(self):
        self._cache: dict[str, object] = {}

    def load(self, name: str, default=None):
        """读取 data/<name>.json。"""
        if name in self._cache:
            return self._cache[name]
        rel = f"data/{name}.json"
        data = default
        for path in (external_root() / rel, resource_path(rel)):
            if not path.is_file():
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                log.info("内容 %s ← %s", name, path)
                break
            except (OSError, ValueError) as e:
                log.error("内容文件 %s 读取失败，尝试内置版本：%s", path, e)
        if data is None:
            log.error("内容 %s 缺失", name)
        self._cache[name] = data
        return data

    def asset(self, rel: str | None) -> Path | None:
        """assets 下的相对路径（JSON 里写 "images/xxx.jpg"，也接受带 "assets/" 前缀）。不存在返回 None。"""
        if not isinstance(rel, str) or not rel.strip():
            return None
        rel = rel.strip().replace("\\", "/").lstrip("/")
        if ".." in rel.split("/"):
            log.error("资源路径不允许包含 ..：%s", rel)
            return None
        if not rel.startswith("assets/"):
            rel = "assets/" + rel
        return find_resource(rel)

    def reload(self):
        self._cache.clear()
