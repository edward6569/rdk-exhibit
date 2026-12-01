"""AI 对讲页：按住说话 → 正在听 → 正在想 → 正在说。

限制：每次进入最多 max_rounds 轮或 max_seconds 秒；连续失败 max_consecutive_failures 次也结束；
每日总轮数上限 daily_max_rounds。网络失败/超时显示友好提示，不崩溃、不卡死。
返回主页（on_leave）在任何阶段都立即停止录音、作废进行中的请求、停止播放、删除临时文件。
"""
from __future__ import annotations

import logging
import time

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from modules.ai.config import load_ai_config, missing_keys
from modules.ai.pipeline import AiPipeline, delete_file
from modules.ai.providers import AIError
from modules.ai.usage import DailyUsage
from modules.audio import Recorder
from modules.touch import enable_kinetic_scroll

from . import theme
from .widgets import Page, header, label

log = logging.getLogger(__name__)

MSG = {
    "greeting": "你好！按住右边的大按钮，问我关于“两弹一星”的问题吧。",
    "ready": "按住按钮说话",
    "listening": "正在听…",
    "thinking": "正在想…",
    "speaking": "正在说…",
    "too_short": "按住按钮说话哦，说完再松开",
    "empty": "我没听清，再说一次吧",
    "network": "网络有点忙，稍后再试",
    "mic": "麦克风好像没准备好，请找工作人员帮忙",
    "end": "今天先聊到这里，你可以把机会留给下一位小朋友",
    "disabled": "暂未开放，敬请期待",
    "daily": "今天的小助手休息啦，明天再来吧",
    "privacy": "你的声音只用于本次回答，不会被保存",
}

READY, LISTENING, THINKING, SPEAKING, ENDED, DISABLED = range(6)


class HoldButton(QAbstractButton):
    """大圆形“按住说话”按钮；录音时外圈随音量变化。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(200, 200)
        self.level = 0.0
        self.listening = False
        self.setAccessibleName("按住说话")

    def set_level(self, v: float):
        self.level = v
        self.update()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QRectF(self.rect()).center()
        en = self.isEnabled()
        if self.listening:
            rr = 74 + 22 * min(1.0, self.level)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(*theme.rgba(theme.ACCENT, 70)))
            p.drawEllipse(c, rr, rr)
        base = QColor(theme.ACCENT) if (self.listening or self.isDown()) else QColor(theme.CARD if en else theme.PANEL)
        p.setBrush(base)
        p.setPen(QPen(QColor(theme.ACCENT if en else theme.PANEL), 3))
        p.drawEllipse(c, 72, 72)
        # 麦克风图标
        fg = QColor(theme.BG) if (self.listening or self.isDown()) else QColor(theme.TEXT if en else theme.MUTED)
        p.setPen(QPen(fg, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(c.x() - 11, c.y() - 36, 22, 40), 11, 11)
        p.drawArc(QRectF(c.x() - 22, c.y() - 22, 44, 36), 200 * 16, 140 * 16)
        p.drawLine(int(c.x()), int(c.y() + 14), int(c.x()), int(c.y() + 24))
        f = QFont(self.font())
        f.setPixelSize(17)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(c.x() - 70, c.y() + 24, 140, 28), Qt.AlignmentFlag.AlignCenter,
                   "松开发送" if self.listening else "按住说话")
        p.end()


class Bubble(QWidget):
    MAX_W = 440

    def __init__(self, text: str, mine: bool):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lb = label(text, "body")
        bg = theme.ACCENT if mine else theme.CARD
        fg = theme.BG if mine else theme.TEXT
        px = theme.FONT_BODY + 1
        lb.setStyleSheet(f"background:{bg}; color:{fg}; border-radius:14px; padding:10px 14px; font-size:{px}px;")
        # 折行标签默认会被压得很窄：按文字自然宽度给最小宽度（上限 MAX_W），短句一行显示
        f = QFont()
        f.setPixelSize(px)
        natural = QFontMetrics(f).horizontalAdvance(text) + 28 + 4
        lb.setMinimumWidth(min(natural, self.MAX_W))
        lb.setMaximumWidth(self.MAX_W)
        if mine:
            lay.addStretch(1)
            lay.addWidget(lb)
        else:
            lay.addWidget(lb)
            lay.addStretch(1)


class AiPage(Page):
    name = "ai"

    def __init__(self, services, parent=None):
        super().__init__(services, parent)
        self.cfg: dict | None = None
        self.pipe: AiPipeline | None = None
        self.usage: DailyUsage | None = None
        self.rec = Recorder(services.router, services.cfg, self)
        self.rec.level.connect(lambda v: self.btn.set_level(v))
        self.rec.finished.connect(self._on_recorded)
        self.rec.failed.connect(self._on_rec_failed)
        self.s.player.finished.connect(self._on_play_done)
        self.s.player.failed.connect(lambda _m: self._on_play_done())

        self.state = DISABLED
        self.rounds = 0
        self.fails = 0
        self.seq = -1
        self.started = 0.0
        self.press_t = 0.0
        self.end_after_current = False
        self.answer_audio = ""
        self.min_s = float(services.cfg["audio"].get("record_min_seconds", 0.5))
        self.max_rec_s = float(services.cfg["audio"].get("record_max_seconds", 8))

        self.tick = QTimer(self)
        self.tick.setInterval(1000)
        self.tick.timeout.connect(self._on_tick)
        self.leave_timer = QTimer(self)
        self.leave_timer.setSingleShot(True)
        self.leave_timer.timeout.connect(lambda: self.s.nav("home"))

        # ---- 左侧：对话记录 ----
        self.chat_host = QWidget()
        self.chat_lay = QVBoxLayout(self.chat_host)
        self.chat_lay.setContentsMargins(4, 4, 12, 4)
        self.chat_lay.setSpacing(10)
        self.chat_lay.addStretch(1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.chat_host)
        enable_kinetic_scroll(self.scroll)
        self.scroll.verticalScrollBar().rangeChanged.connect(
            lambda _a, b: self.scroll.verticalScrollBar().setValue(b))

        # ---- 右侧：状态 + 大按钮 ----
        self.status = QLabel(MSG["ready"])
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"font-size:{theme.FONT_TITLE}px; font-weight:bold; color:{theme.ACCENT};")
        self.status.setMinimumHeight(90)
        self.hint = label("", "subtitle")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.btn = HoldButton()
        self.btn.pressed.connect(self._on_press)
        self.btn.released.connect(self._on_release)
        self.info = label("", "muted")
        self.info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        privacy = label(MSG["privacy"], "muted")
        privacy.setAlignment(Qt.AlignmentFlag.AlignCenter)

        right = QVBoxLayout()
        right.setSpacing(8)
        right.addWidget(self.status)
        right.addWidget(self.hint)
        right.addStretch(1)
        right.addWidget(self.btn, 0, Qt.AlignmentFlag.AlignHCenter)
        right.addStretch(1)
        right.addWidget(self.info)
        right.addWidget(privacy)
        right_w = QWidget()
        right_w.setLayout(right)
        right_w.setFixedWidth(360)
        right_w.setStyleSheet(f"QWidget#aiRight {{ background:{theme.CARD_CSS}; border: 1px solid {theme.CARD_BORDER_CSS};"
                              f" border-radius:{theme.RADIUS}px; }}")
        right_w.setObjectName("aiRight")
        right_w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)

        body = QHBoxLayout()
        body.setContentsMargins(theme.MARGIN, 0, theme.MARGIN, theme.MARGIN)
        body.setSpacing(theme.GAP)
        body.addWidget(self.scroll, 1)
        body.addWidget(right_w)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 8, 0, 0)
        root.setSpacing(8)
        root.addWidget(header("AI 对讲", "问一问，两弹一星的故事", kicker="05 / AI TALK"))
        root.addLayout(body, 1)

    # ---------------- 生命周期 ----------------
    def on_enter(self, **kwargs):
        self._clear_chat()
        self.rounds = self.fails = 0
        self.end_after_current = False
        self.leave_timer.stop()
        self.cfg = load_ai_config()
        if self.cfg is None:
            return self._disable(MSG["disabled"], "未找到外部 config/ai.json，或已禁用")
        miss = missing_keys(self.cfg)
        if miss:
            return self._disable(MSG["disabled"], f"AI 配置缺少：{', '.join(miss)}")
        lim = self.cfg["limits"]
        self.usage = DailyUsage(int(lim.get("daily_max_rounds", 0)))
        if self.usage.exhausted():
            return self._disable(MSG["daily"], "已达到每日调用上限")
        try:
            if self.pipe is not None:
                self.pipe.reset()
                self.pipe.deleteLater()
            self.pipe = AiPipeline(self.cfg, self)
        except AIError as e:
            return self._disable(MSG["disabled"], str(e))
        self.pipe.stage.connect(self._on_stage)
        self.pipe.answered.connect(self._on_answer)
        self.pipe.failed.connect(self._on_failed)
        self.started = time.monotonic()
        self.tick.start()
        self._add(MSG["greeting"], mine=False)
        self._set(READY)

    def on_leave(self):
        self.tick.stop()
        self.leave_timer.stop()
        self.rec.cancel()
        if self.pipe is not None:
            self.pipe.cancel()
        if self.state == SPEAKING:
            self.s.player.stop()
        self._drop_audio()
        self.btn.listening = False
        self.state = DISABLED

    def _disable(self, text: str, why: str):
        log.warning("AI 对讲不可用：%s", why)
        self.tick.stop()
        self._set(DISABLED, text)

    # ---------------- 状态显示 ----------------
    def _set(self, state: int, text: str | None = None, hint: str = ""):
        self.state = state
        self.btn.listening = state == LISTENING
        self.btn.setEnabled(state in (READY, LISTENING, SPEAKING))
        default = {READY: MSG["ready"], LISTENING: MSG["listening"], THINKING: MSG["thinking"],
                   SPEAKING: MSG["speaking"], ENDED: MSG["end"]}.get(state, "")
        self.status.setText(text if text is not None else default)
        self.hint.setText(hint)
        idle = self.s.idle
        if idle is not None:
            if state in (THINKING, SPEAKING):
                idle.pause()
            elif state in (READY, DISABLED):
                idle.resume()
        self._update_info()
        self.btn.update()

    def _update_info(self):
        if self.cfg is None or self.state == DISABLED:
            self.info.setText("")
            return
        lim = self.cfg["limits"]
        left = max(0, int(lim["max_seconds"] - (time.monotonic() - self.started)))
        self.info.setText(f"第 {min(self.rounds + 1, lim['max_rounds'])} / {lim['max_rounds']} 次提问 · 剩余 {left // 60}:{left % 60:02d}")

    def _remove_first(self):
        item = self.chat_lay.takeAt(0)
        w = item.widget() if item else None
        if w is not None:
            w.hide()  # 先隐藏：deleteLater 之前它仍会按旧位置绘制
            w.setParent(None)
            w.deleteLater()

    def _clear_chat(self):
        while self.chat_lay.count() > 1:
            self._remove_first()

    def _add(self, text: str, mine: bool):
        self.chat_lay.insertWidget(self.chat_lay.count() - 1, Bubble(text, mine))
        # 只保留最近 8 条，避免长时间运行占用内存
        while self.chat_lay.count() - 1 > 8:
            self._remove_first()

    # ---------------- 录音 ----------------
    def _on_press(self):
        if self.state not in (READY, SPEAKING):
            return
        if self.state == SPEAKING:  # 小朋友抢着问：打断播放直接开始录
            self.s.player.stop()
            self._drop_audio()
        self.press_t = time.monotonic()
        if self.rec.start(max_seconds=self.max_rec_s):
            self._set(LISTENING)

    def _on_release(self):
        if self.state != LISTENING:
            return
        if time.monotonic() - self.press_t < self.min_s:
            self.rec.cancel()
            self._set(READY, hint=MSG["too_short"])
            return
        self.rec.stop()  # → finished / failed

    def _on_rec_failed(self, msg: str):
        if self.state != LISTENING:
            return
        log.warning("录音失败：%s", msg)
        too_short = "过短" in msg or "没有收到声音" in msg
        self._set(READY, hint=MSG["too_short"] if too_short else MSG["mic"])

    def _on_recorded(self, path: str, seconds: float):
        if self.state != LISTENING or self.pipe is None:
            delete_file(path)
            return
        self._set(THINKING)
        self.seq = self.pipe.ask(path)

    # ---------------- 云端结果 ----------------
    def _on_stage(self, seq: int, stage: str):
        if seq == self.seq and self.state == THINKING:
            self.hint.setText({"asr": "听懂你的问题…", "llm": "想一想怎么回答…", "tts": "准备说给你听…"}.get(stage, ""))

    def _on_answer(self, seq: int, question: str, answer: str, audio: str):
        if seq != self.seq or self.state != THINKING:
            delete_file(audio)
            return
        self.fails = 0
        self.rounds += 1
        if self.usage is not None:
            self.usage.add()
        self._add(question, mine=True)
        self._add(answer, mine=False)
        if audio:
            self.answer_audio = audio
            self._set(SPEAKING)
            if not self.s.player.play(audio):
                self._after_answer()
        else:
            self._after_answer()

    def _on_failed(self, seq: int, kind: str, detail: str):
        if seq != self.seq or self.state != THINKING:
            return
        self.fails += 1
        text = MSG["empty"] if kind == "empty" else MSG["network"]
        if self.fails >= int(self.cfg["limits"].get("max_consecutive_failures", 3)):
            return self._end()
        self._set(READY, hint=text)

    def _on_play_done(self):
        if self.state == SPEAKING:
            self._after_answer()

    def _after_answer(self):
        self._drop_audio()
        lim = self.cfg["limits"]
        if self.rounds >= lim["max_rounds"] or self.end_after_current or \
                time.monotonic() - self.started >= lim["max_seconds"] or (self.usage and self.usage.exhausted()):
            return self._end()
        self._set(READY)

    def _drop_audio(self):
        delete_file(self.answer_audio)
        self.answer_audio = ""

    # ---------------- 结束 ----------------
    def _on_tick(self):
        self._update_info()
        if self.cfg is None or self.state in (ENDED, DISABLED):
            return
        if time.monotonic() - self.started >= self.cfg["limits"]["max_seconds"]:
            if self.state == READY:
                self._end()
            else:
                self.end_after_current = True  # 等本轮回答说完再结束

    def _end(self):
        self.tick.stop()
        self.rec.cancel()
        if self.pipe is not None:
            self.pipe.cancel()
        self._set(ENDED)
        self._add(MSG["end"], mine=False)
        self.leave_timer.start(4000)
