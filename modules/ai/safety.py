"""AI 回复内容检查（system prompt 之外的第二道防线）与长度控制。"""
from __future__ import annotations

import logging
import re

from ..paths import find_resource

log = logging.getLogger(__name__)

FALLBACK_ANSWER = "这个问题我们换一个吧，你想知道科学家们的故事吗？"


class SafetyFilter:
    def __init__(self, words_file: str = "config/sensitive_words.txt"):
        self.words: list[str] = []
        path = find_resource(words_file)
        if path is None:
            log.warning("未找到敏感词表 %s，仅依赖 system prompt 约束", words_file)
            return
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                w = line.strip()
                if w and not w.startswith("#"):
                    self.words.append(w)
        except OSError as e:
            log.error("敏感词表读取失败：%s", e)
        log.info("已加载 %d 个内容检查词（%s）", len(self.words), path)

    def hit(self, text: str) -> str | None:
        return next((w for w in self.words if w in text), None)


def tidy_answer(text: str, max_chars: int = 120) -> str:
    """去掉 Markdown/列表符号/表情等不适合朗读的内容，并截断到 max_chars（尽量在句末断开）。"""
    t = re.sub(r"[*#`>_~]|^\s*[-•\d]+[.、)]\s*", "", text, flags=re.M)
    t = re.sub(r"[\U0001F000-\U0001FAFF☀-➿]", "", t)
    t = re.sub(r"\s+", "", t)
    if len(t) <= max_chars:
        return t
    cut = t[:max_chars]
    end = max(cut.rfind(p) for p in "。！？!?")
    return cut[: end + 1] if end >= max_chars // 2 else cut + "……"
