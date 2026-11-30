"""离线批量生成语音解说（开发/部署用，不打包）。

用 AI 对讲的语音合成配置（阿里云 TTS）把时间线、展品、人物的介绍文字预先合成为 WAV，
展出时直接播放本地文件，不需要联网。

用法（在板子上、项目根目录运行；密钥从标准输入读入，不落盘、不打印）：
    sudo cat /opt/rdk-exhibit/config/ai.json | \
        ~/exhibit-venv/bin/python tools/gen_narration.py --config - --data /opt/rdk-exhibit/data --out /tmp/narr

输出：
    <out>/audio/{timeline,exhibits,people}/<id>.wav
    <out>/data/{timeline,exhibits,people}.json   （audio 字段已改为对应 .wav 路径）
把 <out>/audio 拷到 /opt/rdk-exhibit/assets/audio，<out>/data 拷到 /opt/rdk-exhibit/data 即可。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules.ai.config import DEFAULTS  # noqa: E402
from modules.ai.providers import AIError, AliyunTTS  # noqa: E402

MAX_CHARS = 250          # 阿里云短文本合成单次上限约 300 字，留余量
PAUSE_MS = 250           # 分段之间的停顿


def clean(text: str) -> str:
    # 去掉为排版加的中英文之间空格，便于朗读
    text = re.sub(r"(?<=[一-鿿）”])\s+(?=[0-9A-Za-z])", "", text)
    text = re.sub(r"(?<=[0-9A-Za-z])\s+(?=[一-鿿（“])", "", text)
    return text.strip()


def split(text: str) -> list[str]:
    parts, cur = [], ""
    for sent in re.findall(r"[^。！？；]*[。！？；]?", text):
        if not sent:
            continue
        if cur and len(cur) + len(sent) > MAX_CHARS:
            parts.append(cur)
            cur = ""
        cur += sent
    if cur:
        parts.append(cur)
    return parts


def synth(tts: AliyunTTS, text: str, out: Path, tmp: Path):
    chunks = split(text)
    frames, params = [], None
    for i, chunk in enumerate(chunks):
        p = tmp / f"chunk{i}.wav"
        for attempt in range(3):
            try:
                tts.synthesize(chunk, str(p), timeout=30)
                break
            except AIError as e:
                if attempt == 2:
                    raise
                print(f"  重试（{e}）", flush=True)
                time.sleep(2)
        with wave.open(str(p), "rb") as w:
            params = w.getparams()
            frames.append(w.readframes(w.getnframes()))
    silence = b"\x00" * int(params.framerate * PAUSE_MS / 1000) * params.sampwidth * params.nchannels
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setparams(params)
        w.writeframes(silence.join(frames))
    return sum(len(c) for c in chunks), len(chunks)


def jobs(data: Path):
    tl = json.loads((data / "timeline.json").read_text(encoding="utf-8"))
    for n in tl.get("nodes", []):
        yield "timeline", tl, n, f"{n['date']}，{n['title']}。{n['text']}"
    ex = json.loads((data / "exhibits.json").read_text(encoding="utf-8"))
    for it in ex.get("items", []):
        yield "exhibits", ex, it, f"{it['title']}。{it['text']}"
    pp = json.loads((data / "people.json").read_text(encoding="utf-8"))
    for p in pp.get("people", []):
        yield "people", pp, p, f"{p['name']}。{p['text']}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True, help="ai.json 路径，- 表示从标准输入读")
    ap.add_argument("--data", required=True, help="展览 data 目录")
    ap.add_argument("--out", required=True)
    ap.add_argument("--voice", default="aixia", help="阿里云发音人，默认 aixia（亲和女声）")
    ap.add_argument("--speech-rate", type=int, default=-50, help="语速 -500~500，负数更慢")
    ap.add_argument("--only", default="", help="只生成指定 id（逗号分隔），用于试听")
    a = ap.parse_args()

    raw = sys.stdin.read() if a.config == "-" else Path(a.config).read_text(encoding="utf-8")
    tts_cfg = dict(DEFAULTS["tts"])
    tts_cfg.update(json.loads(raw).get("tts", {}))
    tts_cfg.update(voice=a.voice, speech_rate=a.speech_rate, volume=60)
    tts = AliyunTTS(tts_cfg)

    out, data = Path(a.out), Path(a.data)
    tmp = out / ".tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    only = set(filter(None, a.only.split(",")))
    docs = {}
    for kind, doc, item, text in jobs(data):
        docs[kind] = doc
        if only and item["id"] not in only:
            continue
        rel = f"audio/{kind}/{item['id']}.wav"
        n, k = synth(tts, clean(text), out / rel, tmp)
        item["audio"] = rel
        print(f"OK {rel}  {n} 字 / {k} 段", flush=True)
    if not only:
        (out / "data").mkdir(exist_ok=True)
        for kind, doc in docs.items():
            (out / "data" / f"{kind}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                                                        encoding="utf-8")
    for f in tmp.glob("*"):
        f.unlink()
    tmp.rmdir()


if __name__ == "__main__":
    main()
