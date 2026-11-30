"""一轮问答：录音 WAV → ASR → LLM（带多轮上下文）→ 内容检查 → TTS。

在后台线程执行，界面线程不阻塞。单步超时取配置值与本轮剩余预算（round_total_timeout）的较小者。
cancel() 后，后台线程即使稍后返回，其结果也会被丢弃（按轮次编号判断）。
临时文件：输入 WAV 在本轮结束后删除；TTS 输出由调用方播放后删除（delete_file）。
"""
from __future__ import annotations

import logging
import os
import threading
import time
import uuid

from PySide6.QtCore import QObject, Signal

from ..audio.wavutil import fix_wav_header
from ..paths import runtime_dir
from .providers import AIError, build
from .safety import FALLBACK_ANSWER, SafetyFilter, tidy_answer

log = logging.getLogger(__name__)


def delete_file(path: str | None):
    if path and os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass


class AiPipeline(QObject):
    stage = Signal(int, str)  # 轮次编号, "asr" / "llm" / "tts"
    answered = Signal(int, str, str, str)  # 轮次编号, 问题, 回答, TTS 音频路径（可能为空：TTS 失败时只显示文字）
    failed = Signal(int, str, str)  # 轮次编号, kind, 详细信息（只写日志）

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.asr, self.llm, self.tts = build(cfg)
        self.safety = SafetyFilter(cfg.get("sensitive_words_file") or "config/sensitive_words.txt")
        self.history: list[dict] = []
        self._seq = 0
        self._lock = threading.Lock()

    def reset(self):
        """新会话：清空上下文并作废进行中的请求。"""
        self.cancel()
        self.history = []

    def cancel(self):
        with self._lock:
            self._seq += 1

    def _current(self, seq: int) -> bool:
        with self._lock:
            return seq == self._seq

    def ask(self, wav_path: str) -> int:
        with self._lock:
            self._seq += 1
            seq = self._seq
        history = list(self.history)
        threading.Thread(target=self._run, args=(seq, wav_path, history), daemon=True, name=f"ai-round-{seq}").start()
        return seq

    def _run(self, seq: int, wav_path: str, history: list[dict]):
        lim = self.cfg.get("limits") or {}
        deadline = time.monotonic() + float(lim.get("round_total_timeout", 20))

        def budget(part: str) -> float:
            return min(float((self.cfg.get(part) or {}).get("timeout", 8)), deadline - time.monotonic())

        out_path = ""
        try:
            self.stage.emit(seq, "asr")
            t0 = time.monotonic()
            question = self.asr.recognize(wav_path, budget("asr"))
            log.info("ASR 完成 %.1fs", time.monotonic() - t0)  # 不记录识别内容（隐私）
            if not self._current(seq):
                return
            self.stage.emit(seq, "llm")
            t0 = time.monotonic()
            msgs = [{"role": "system", "content": self.cfg.get("system_prompt", "")}] + history[-8:] + \
                   [{"role": "user", "content": question}]
            raw = self.llm.chat(msgs, budget("llm"))
            log.info("LLM 完成 %.1fs", time.monotonic() - t0)
            answer = tidy_answer(raw)
            hit = self.safety.hit(answer) or self.safety.hit(raw)
            if hit:
                log.warning("回复触发内容检查词，改用兜底话术")
                answer = FALLBACK_ANSWER
            if not self._current(seq):
                return
            self.stage.emit(seq, "tts")
            out_path = str(runtime_dir() / f"tts-{uuid.uuid4().hex[:8]}.wav")
            try:
                t0 = time.monotonic()
                self.tts.synthesize(answer, out_path, budget("tts"))
                secs = fix_wav_header(out_path)
                if secs <= 0:
                    raise AIError("bad_response", "TTS 返回的不是有效 WAV")
                log.info("TTS 完成 %.1fs，语音 %.1f 秒", time.monotonic() - t0, secs)
            except AIError as e:
                # 语音合成失败时仍显示文字回答，不算整轮失败
                log.error("TTS 失败（只显示文字）：%s", e)
                delete_file(out_path)
                out_path = ""
            if not self._current(seq):
                delete_file(out_path)
                return
            if hit is None:
                self.history = history + [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]
            self.answered.emit(seq, question, answer, out_path)
        except AIError as e:
            log.error("AI 对讲失败 [%s]：%s", e.kind, e)
            delete_file(out_path)
            if self._current(seq):
                self.failed.emit(seq, e.kind, str(e))
        except Exception as e:  # noqa: BLE001  任何意外都不能让界面卡死
            log.exception("AI 对讲异常")
            delete_file(out_path)
            if self._current(seq):
                self.failed.emit(seq, "bad_response", str(e))
        finally:
            delete_file(wav_path)
