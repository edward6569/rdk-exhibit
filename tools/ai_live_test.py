"""用真实密钥跑一遍完整链路（开发用，不打包，不打印任何密钥）。

  EXHIBIT_HOME=/opt/rdk-exhibit python tools/ai_live_test.py

板上没有麦克风时，先用 TTS 把问题合成成语音，再交给 ASR 识别，从而验证 TTS → ASR → LLM → TTS 全链路。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.pop("EXHIBIT_AI_MOCK", None)

from modules.ai.config import load_ai_config, missing_keys  # noqa: E402
from modules.ai.providers import AIError, build  # noqa: E402
from modules.ai.safety import SafetyFilter, tidy_answer  # noqa: E402
from modules.audio.wavutil import fix_wav_header  # noqa: E402

QUESTIONS = ["钱学森爷爷是做什么的？", "原子弹的威力有多大？"]


def dur(path: str) -> float:
    with wave.open(path, "rb") as w:
        return w.getnframes() / w.getframerate()


def step(name, fn):
    t0 = time.monotonic()
    try:
        r = fn()
        print(f"  ✓ {name}（{time.monotonic() - t0:.1f}s）")
        return r
    except AIError as e:
        print(f"  ✗ {name} 失败 [{e.kind}]：{e}")
        raise


def main() -> int:
    cfg = load_ai_config()
    if cfg is None:
        print("未读取到配置：检查 $EXHIBIT_HOME/config/ai.json 是否存在、JSON 是否有效")
        return 1
    miss = missing_keys(cfg)
    print("供应商：", {p: cfg[p].get("provider") for p in ("asr", "llm", "tts")})
    if miss:
        print("缺少：", ", ".join(miss))
        return 1
    asr, llm, tts = build(cfg)
    safety = SafetyFilter(cfg.get("sensitive_words_file") or "config/sensitive_words.txt")
    tmp = Path(tempfile.mkdtemp(prefix="ailive-"))
    ok = True
    for i, q in enumerate(QUESTIONS, 1):
        print(f"\n[{i}] 问题：{q}")
        t0 = time.monotonic()
        try:
            qwav = step("TTS 合成问题语音", lambda: tts.synthesize(q, str(tmp / f"q{i}.wav"), 10))
            print(f"    头部声明 {dur(qwav):.1f} 秒 → 修正后实际 {fix_wav_header(qwav):.1f} 秒")
            text = step("ASR 识别", lambda: asr.recognize(qwav, 10))
            print(f"    识别结果：{text}")
            msgs = [{"role": "system", "content": cfg.get("system_prompt", "")}, {"role": "user", "content": text}]
            raw = step("LLM 回答", lambda: llm.chat(msgs, 15))
            ans = tidy_answer(raw)
            hit = safety.hit(ans) or safety.hit(raw)
            print(f"    回答（{len(ans)} 字）：{ans}" + (f"\n    ⚠ 命中检查词“{hit}”，界面会改用兜底话术" if hit else ""))
            awav = step("TTS 合成回答语音", lambda: tts.synthesize(ans, str(tmp / f"a{i}.wav"), 10))
            print(f"    回答语音：头部声明 {dur(awav):.1f} 秒 → 修正后实际 {fix_wav_header(awav):.1f} 秒")
            print(f"    本轮云端总耗时（不含首次合成问题）：{time.monotonic() - t0:.1f}s")
        except AIError:
            ok = False
    ok = pipeline_round(cfg, tts, tmp) and ok
    print("\n全部成功" if ok else "\n有步骤失败，见上方错误类型")
    return 0 if ok else 1


def pipeline_round(cfg, tts, tmp: Path) -> bool:
    """用界面实际使用的 AiPipeline 跑一轮，并用 Player 播放回答，测“正在说”的真实时长。"""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QGuiApplication

    from modules.ai.pipeline import AiPipeline
    from modules.appconfig import load_app_config
    from modules.audio import AudioRouter, Player

    print("\n[AiPipeline + 播放] 问题：邓稼先爷爷做了什么贡献？")
    q = str(tmp / "pq.wav")
    tts.synthesize("邓稼先爷爷做了什么贡献？", q, 10)
    fix_wav_header(q)
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    acfg = load_app_config()
    router = AudioRouter(acfg)
    player = Player(router, acfg)
    pipe = AiPipeline(cfg)
    res = {}
    t0 = time.monotonic()

    def answered(_seq, question, answer, audio):
        res.update(t_answer=time.monotonic() - t0, q=question, a=answer, audio=audio)
        if audio:
            res["t_play"] = time.monotonic()
            player.play(audio)
        else:
            app.quit()

    def played():
        res["play_s"] = time.monotonic() - res["t_play"]
        app.quit()

    pipe.answered.connect(answered)
    pipe.failed.connect(lambda _s, kind, msg: (res.update(err=f"[{kind}] {msg}"), app.quit()))
    player.finished.connect(played)
    player.failed.connect(lambda m: (res.update(err=f"播放失败 {m}"), app.quit()))
    QTimer.singleShot(60000, app.quit)
    pipe.ask(q)
    app.exec()
    from modules.ai.pipeline import delete_file
    delete_file(res.get("audio"))
    if "err" in res:
        print("  ✗", res["err"])
        return False
    print(f"  识别：{res.get('q')}\n  回答：{res.get('a')}")
    print(f"  ✓ 松手到回答就绪 {res.get('t_answer', 0):.1f}s；“正在说”实际时长 {res.get('play_s', 0):.1f}s")
    return True


if __name__ == "__main__":
    sys.exit(main())
