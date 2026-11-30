"""每日调用轮数计数（防止费用失控）。只记录日期和次数，不记录任何对话内容。"""
from __future__ import annotations

import datetime
import json
import logging
import os
import tempfile
from pathlib import Path

from ..paths import external_root

log = logging.getLogger(__name__)


def _state_file() -> Path:
    for d in (external_root() / "state", Path(tempfile.gettempdir()) / "rdk-exhibit-state"):
        try:
            d.mkdir(parents=True, exist_ok=True)
            if os.access(d, os.W_OK):
                return d / "ai_usage.json"
        except OSError:
            continue
    return Path(tempfile.gettempdir()) / "rdk-exhibit-ai_usage.json"


class DailyUsage:
    def __init__(self, limit: int):
        self.limit = int(limit)
        self.path = _state_file()

    def _read(self) -> tuple[str, int]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return str(data.get("date", "")), int(data.get("count", 0))
        except (OSError, ValueError, TypeError):
            return "", 0

    def count_today(self) -> int:
        day, n = self._read()
        return n if day == datetime.date.today().isoformat() else 0

    def exhausted(self) -> bool:
        return self.limit > 0 and self.count_today() >= self.limit

    def add(self):
        today = datetime.date.today().isoformat()
        n = self.count_today() + 1
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"date": today, "count": n}), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as e:
            log.error("调用计数写入失败：%s", e)
