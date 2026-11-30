"""AI 对讲链路自检（打包后可用：rdk-exhibit --ai-test）。不需要麦克风、不打印任何密钥。

先用 TTS 把一个问题合成为语音，再走 ASR → LLM → 内容检查 → TTS，逐步报告耗时与结果。
用于部署验收：确认密钥、网络、HTTPS 证书、系统时间都正常。
"""
from __future__ import annotations

import tempfile
import time
from pathlib import Path

from ..audio.wavutil import fix_wav_header
from .config import load_ai_config, missing_keys
from .providers import AIError, build
from .safety import SafetyFilter, tidy_answer

QUESTION = "钱学森爷爷是做什么的？"


def run() -> int:
    cfg = load_ai_config()
    if cfg is None:
        print("✗ 未读取到 AI 配置：检查 $EXHIBIT_HOME/config/ai.json（默认 /opt/rdk-exhibit/config/ai.json）")
        return 2
    print("供应商：", ", ".join(f"{p}={cfg[p].get('provider')}" for p in ("asr", "llm", "tts")))
    miss = missing_keys(cfg)
    if miss:
        print("✗ 配置缺少：", ", ".join(miss))
        return 2
    try:
        asr, llm, tts = build(cfg)
    except AIError as e:
        print(f"✗ 配置错误：{e}")
        return 2
    safety = SafetyFilter(cfg.get("sensitive_words_file") or "config/sensitive_words.txt")
    tmp = Path(tempfile.mkdtemp(prefix="rdk-aitest-"))

    def step(name, fn):
        t0 = time.monotonic()
        r = fn()
        print(f"✓ {name}（{time.monotonic() - t0:.1f}s）")
        return r

    try:
        q = str(tmp / "q.wav")
        step("语音合成（问题）", lambda: tts.synthesize(QUESTION, q, 10))
        fix_wav_header(q)
        text = step("语音识别", lambda: asr.recognize(q, 10))
        print(f"  识别结果：{text}")
        raw = step("大模型回答", lambda: llm.chat(
            [{"role": "system", "content": cfg.get("system_prompt", "")}, {"role": "user", "content": text}], 15))
        ans = tidy_answer(raw)
        print(f"  回答：{ans}")
        if safety.hit(ans) or safety.hit(raw):
            print("  （回答命中内容检查词，界面会改用兜底话术）")
        a = str(tmp / "a.wav")
        step("语音合成（回答）", lambda: tts.synthesize(ans, a, 10))
        print(f"  回答语音 {fix_wav_header(a):.1f} 秒")
    except AIError as e:
        print(f"✗ 失败 [{e.kind}]：{e}")
        hints = {"auth": "检查密钥/Appkey 是否正确、是否已开通服务",
                 "network": "检查网络、DNS 与系统时间（timedatectl）",
                 "quota": "调用量或并发超限，检查云服务额度",
                 "config": "检查 ai.json 字段"}
        if e.kind in hints:
            print("  建议：" + hints[e.kind])
        return 1
    finally:
        for f in tmp.glob("*"):
            f.unlink(missing_ok=True)
        tmp.rmdir()
    print("AI 对讲链路正常")
    return 0
