"""ASR / LLM / TTS 适配器。供应商和密钥来自 config/ai.json，换供应商只需改配置或新增一个类。

已实现：
- 阿里云智能语音交互（默认）：一句话识别 ASR + 语音合成 TTS（RESTful，AccessKey 自动换取 Token）
- 百度短语音识别（ASR，标准版 / 极速版，按 url + dev_pid 区分）
- 百度短文本在线合成（TTS，请求 WAV 以兼容 ALSA 回退播放）
- OpenAI 兼容的对话接口（LLM）：DeepSeek、豆包（火山方舟）、通义等只需改 base_url / model / api_key
- mock：不联网的模拟实现，用于开发和测试

所有方法在后台线程调用，超时由调用方传入（剩余时间预算）。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import threading
import time
import urllib.parse
import uuid
from pathlib import Path

import requests

from ..audio.wavutil import make_tone

log = logging.getLogger(__name__)

CUID = "rdk-exhibit"


class AIError(Exception):
    """kind: network（网络/超时/服务端 5xx） / auth（密钥错误） / quota（配额超限） / empty（没听清） /
    bad_response（返回异常） / config（配置缺失）"""

    def __init__(self, kind: str, msg: str = ""):
        super().__init__(msg or kind)
        self.kind = kind


def _post(url: str, timeout: float, **kw) -> requests.Response:
    if timeout <= 0.2:
        raise AIError("network", "时间预算已用完")
    try:
        r = requests.post(url, timeout=(min(4.0, timeout), timeout), **kw)
    except requests.Timeout as e:
        raise AIError("network", f"请求超时：{url}") from e
    except requests.RequestException as e:
        raise AIError("network", f"网络错误：{e}") from e
    if r.status_code in (401, 403):
        raise AIError("auth", f"HTTP {r.status_code}：{r.text[:200]}")
    if r.status_code >= 500 or r.status_code == 429:
        raise AIError("network", f"HTTP {r.status_code}：{r.text[:200]}")
    return r


# ---------------- 百度鉴权 ----------------
class BaiduToken:
    """access_token 缓存（有效期 30 天，提前 1 天刷新）。ASR 与 TTS 若用同一组密钥会共用缓存。"""

    URL = "https://aip.baidubce.com/oauth/2.0/token"
    _cache: dict[tuple[str, str], tuple[str, float]] = {}
    _lock = threading.Lock()

    @classmethod
    def get(cls, api_key: str, secret_key: str, timeout: float) -> str:
        if not api_key or not secret_key:
            raise AIError("config", "百度 api_key / secret_key 未填写")
        key = (api_key, secret_key)
        with cls._lock:
            tok, exp = cls._cache.get(key, ("", 0.0))
            if tok and time.time() < exp:
                return tok
        r = _post(cls.URL, timeout, params={"grant_type": "client_credentials", "client_id": api_key,
                                            "client_secret": secret_key})
        try:
            data = r.json()
        except ValueError as e:
            raise AIError("bad_response", "百度鉴权返回非 JSON") from e
        tok = data.get("access_token")
        if not tok:
            raise AIError("auth", f"百度鉴权失败：{data.get('error')} {data.get('error_description')}")
        ttl = float(data.get("expires_in", 2592000))
        with cls._lock:
            cls._cache[key] = (tok, time.time() + max(60.0, ttl - 86400))
        return tok

    @classmethod
    def invalidate(cls, api_key: str, secret_key: str):
        with cls._lock:
            cls._cache.pop((api_key, secret_key), None)


# ---------------- ASR ----------------
class ASR:
    def recognize(self, wav_path: str, timeout: float) -> str:
        raise NotImplementedError


class BaiduASR(ASR):
    def __init__(self, c: dict):
        self.c = c

    def recognize(self, wav_path: str, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        tok = BaiduToken.get(self.c.get("api_key", ""), self.c.get("secret_key", ""), timeout)
        raw = Path(wav_path).read_bytes()
        body = {"format": "wav", "rate": 16000, "channel": 1, "cuid": CUID, "token": tok,
                "dev_pid": int(self.c.get("dev_pid", 1537)), "speech": base64.b64encode(raw).decode(), "len": len(raw)}
        r = _post(self.c.get("url") or "https://vop.baidu.com/server_api", deadline - time.monotonic(), json=body)
        try:
            data = r.json()
        except ValueError as e:
            raise AIError("bad_response", "ASR 返回非 JSON") from e
        err = int(data.get("err_no", -1))
        if err == 0:
            text = "".join(data.get("result") or []).strip()
            if not text:
                raise AIError("empty", "识别结果为空")
            return text
        msg = f"ASR {err} {data.get('err_msg')}"
        if err in (3301, 3307, 3314):  # 音质过差 / 识别出错 / 音频过短 → 让小朋友再说一次
            raise AIError("empty", msg)
        if err == 3302:  # 鉴权失败
            BaiduToken.invalidate(self.c.get("api_key", ""), self.c.get("secret_key", ""))
            raise AIError("auth", msg)
        if err in (3304, 3305):  # QPS / 日调用量超限
            raise AIError("quota", msg)
        if err in (3303, 3313):  # 服务端错误 / 解析超时
            raise AIError("network", msg)
        raise AIError("bad_response", msg)


# ---------------- LLM ----------------
class LLM:
    def chat(self, messages: list[dict], timeout: float) -> str:
        raise NotImplementedError


class OpenAICompatLLM(LLM):
    """POST {base_url}/chat/completions（DeepSeek：base_url=https://api.deepseek.com；
    豆包/火山方舟：https://ark.cn-beijing.volces.com/api/v3，model 填接入点 ID）。"""

    def __init__(self, c: dict):
        self.c = c

    def chat(self, messages: list[dict], timeout: float) -> str:
        key = str(self.c.get("api_key") or "")
        if not key:
            raise AIError("config", "llm.api_key 未填写")
        base = str(self.c.get("base_url") or "").rstrip("/")
        url = base if base.endswith("/chat/completions") else base + "/chat/completions"
        body = {"model": self.c.get("model", "deepseek-chat"), "messages": messages,
                "temperature": float(self.c.get("temperature", 0.7)), "max_tokens": int(self.c.get("max_tokens", 200)),
                "stream": False}
        r = _post(url, timeout, json=body, headers={"Authorization": f"Bearer {key}"})
        if r.status_code >= 400:
            raise AIError("bad_response", f"LLM HTTP {r.status_code}：{r.text[:200]}")
        try:
            choice = r.json()["choices"][0]
            text = choice["message"].get("content")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
            raise AIError("bad_response", f"LLM 返回格式异常：{r.text[:200]}") from e
        text = str(text or "").strip()
        if not text:
            if choice.get("finish_reason") == "length":
                # 推理模型先输出思考过程，max_tokens 太小时正文为空
                raise AIError("bad_response", "LLM 输出被 max_tokens 截断且正文为空（推理模型请把 max_tokens 调到 1024 以上）")
            raise AIError("bad_response", "LLM 返回空内容")
        return text


# ---------------- TTS ----------------
class TTS:
    def synthesize(self, text: str, out_path: str, timeout: float) -> str:
        """合成语音写入 out_path（WAV），返回实际路径。"""
        raise NotImplementedError


class BaiduTTS(TTS):
    def __init__(self, c: dict):
        self.c = c

    def synthesize(self, text: str, out_path: str, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        tok = BaiduToken.get(self.c.get("api_key", ""), self.c.get("secret_key", ""), timeout)
        # 百度要求 tex 做两次 URL 编码：这里先编码一次，表单提交时 requests 再编码一次
        form = {"tex": urllib.parse.quote_plus(text), "tok": tok, "cuid": CUID, "ctp": 1, "lan": "zh",
                "spd": self.c.get("spd", 5), "pit": self.c.get("pit", 5), "vol": self.c.get("vol", 7),
                "per": self.c.get("per", 4), "aue": 6}  # aue=6 → WAV
        r = _post(self.c.get("url") or "https://tsn.baidu.com/text2audio", deadline - time.monotonic(), data=form)
        ctype = r.headers.get("Content-Type", "")
        if not ctype.startswith("audio"):
            try:
                data = r.json()
            except ValueError:
                data = {"err_msg": r.text[:200]}
            err = data.get("err_no")
            if err == 502:  # token 验证失败
                BaiduToken.invalidate(self.c.get("api_key", ""), self.c.get("secret_key", ""))
                raise AIError("auth", f"TTS {err} {data.get('err_msg')}")
            if err == 503:  # 合成后端错误
                raise AIError("network", f"TTS {err} {data.get('err_msg')}")
            raise AIError("bad_response", f"TTS 失败：{data}")
        Path(out_path).write_bytes(r.content)
        return out_path


# ---------------- 阿里云智能语音交互（NLS） ----------------
def _pct(s: str) -> str:
    """阿里云 POP 签名用的 URL 编码（RFC 3986）。"""
    return urllib.parse.quote(str(s), safe="~")


def pop_signature(params: dict, secret: str, method: str = "GET") -> tuple[str, str]:
    """阿里云 RPC 风格（POP）签名，返回 (canonicalized_query, signature)。"""
    canon = "&".join(f"{_pct(k)}={_pct(params[k])}" for k in sorted(params))
    to_sign = f"{method}&%2F&" + _pct(canon)
    sig = base64.b64encode(hmac.new((secret + "&").encode(), to_sign.encode(), hashlib.sha1).digest()).decode()
    return canon, sig


class AliyunToken:
    """用 AccessKey 调 CreateToken 换取 NLS Token（有效期通常 24 小时，提前 10 分钟刷新）。"""

    _cache: dict[tuple[str, str, str], tuple[str, float]] = {}
    _lock = threading.Lock()

    @classmethod
    def get(cls, c: dict, timeout: float) -> str:
        ak, sk = str(c.get("access_key_id") or ""), str(c.get("access_key_secret") or "")
        region = str(c.get("region") or "cn-shanghai")
        if not ak or not sk:
            raise AIError("config", "阿里云 access_key_id / access_key_secret 未填写")
        key = (ak, sk, region)
        with cls._lock:
            tok, exp = cls._cache.get(key, ("", 0.0))
            if tok and time.time() < exp:
                return tok
        params = {
            "AccessKeyId": ak, "Action": "CreateToken", "Format": "JSON", "RegionId": region,
            "SignatureMethod": "HMAC-SHA1", "SignatureNonce": uuid.uuid4().hex, "SignatureVersion": "1.0",
            "Timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "Version": "2019-02-28",
        }
        canon, sig = pop_signature(params, sk)
        url =f"https://nls-meta.{region}.aliyuncs.com/?Signature={_pct(sig)}&{canon}"
        if timeout <= 0.2:
            raise AIError("network", "时间预算已用完")
        try:
            r = requests.get(url, timeout=(min(4.0, timeout), timeout))
        except requests.Timeout as e:
            raise AIError("network", "阿里云 CreateToken 超时") from e
        except requests.RequestException as e:
            raise AIError("network", f"网络错误：{e}") from e
        try:
            data = r.json()
        except ValueError as e:
            raise AIError("network" if r.status_code >= 500 else "bad_response", f"CreateToken HTTP {r.status_code}") from e
        tok = (data.get("Token") or {}).get("Id")
        if not tok:
            code = str(data.get("Code") or r.status_code)
            kind = "network" if r.status_code >= 500 else "auth"
            raise AIError(kind, f"阿里云 CreateToken 失败：{code} {data.get('Message', '')}")
        expire = float((data.get("Token") or {}).get("ExpireTime") or time.time() + 3600)
        with cls._lock:
            cls._cache[key] = (tok, max(time.time() + 60, expire - 600))
        return tok

    @classmethod
    def invalidate(cls, c: dict):
        with cls._lock:
            cls._cache.pop((str(c.get("access_key_id") or ""), str(c.get("access_key_secret") or ""),
                            str(c.get("region") or "cn-shanghai")), None)


def _nls_status_kind(status: int) -> str:
    if status in (40000001, 40000002, 40000003):  # Token 无效/过期、AppKey 错误
        return "auth"
    if status in (40000005, 40000006):  # 并发/配额
        return "quota"
    if status >= 50000000 or status in (40000004, 40000010):  # 服务端错误/空闲超时/免费试用到期等
        return "network"
    return "bad_response"


class AliyunASR(ASR):
    """一句话识别 RESTful：POST https://nls-gateway-<region>.aliyuncs.com/stream/v1/asr"""

    def __init__(self, c: dict):
        self.c = c

    def recognize(self, wav_path: str, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        appkey = str(self.c.get("appkey") or "")
        if not appkey:
            raise AIError("config", "阿里云 appkey 未填写")
        tok = AliyunToken.get(self.c, timeout)
        region = str(self.c.get("region") or "cn-shanghai")
        url = self.c.get("url") or f"https://nls-gateway-{region}.aliyuncs.com/stream/v1/asr"
        params = {"appkey": appkey, "format": "wav", "sample_rate": 16000,
                  "enable_punctuation_prediction": "true", "enable_inverse_text_normalization": "true"}
        r = _post(url, deadline - time.monotonic(), params=params, data=Path(wav_path).read_bytes(),
                  headers={"X-NLS-Token": tok, "Content-Type": "application/octet-stream"})
        try:
            data = r.json()
        except ValueError as e:
            raise AIError("bad_response", f"ASR 返回非 JSON（HTTP {r.status_code}）") from e
        status = int(data.get("status", -1))
        if status == 20000000:
            text = str(data.get("result") or "").strip()
            if not text:
                raise AIError("empty", "识别结果为空")
            return text
        kind = _nls_status_kind(status)
        if kind == "auth":
            AliyunToken.invalidate(self.c)
        raise AIError(kind, f"阿里云 ASR {status} {data.get('message')}")


class AliyunTTS(TTS):
    """语音合成 RESTful：POST https://nls-gateway-<region>.aliyuncs.com/stream/v1/tts（请求 WAV）"""

    def __init__(self, c: dict):
        self.c = c

    def synthesize(self, text: str, out_path: str, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        appkey = str(self.c.get("appkey") or "")
        if not appkey:
            raise AIError("config", "阿里云 appkey 未填写")
        tok = AliyunToken.get(self.c, timeout)
        region = str(self.c.get("region") or "cn-shanghai")
        url = self.c.get("url") or f"https://nls-gateway-{region}.aliyuncs.com/stream/v1/tts"
        body = {"appkey": appkey, "token": tok, "text": text, "format": "wav", "sample_rate": 16000,
                "voice": self.c.get("voice", "aitong"), "volume": int(self.c.get("volume", 50)),
                "speech_rate": int(self.c.get("speech_rate", 0)), "pitch_rate": int(self.c.get("pitch_rate", 0))}
        r = _post(url, deadline - time.monotonic(), json=body)
        if r.headers.get("Content-Type", "").startswith("audio"):
            Path(out_path).write_bytes(r.content)
            return out_path
        try:
            data = r.json()
        except ValueError:
            data = {"message": r.text[:200]}
        status = int(data.get("status", -1) or -1)
        kind = _nls_status_kind(status)
        if kind == "auth":
            AliyunToken.invalidate(self.c)
        raise AIError(kind, f"阿里云 TTS {status} {data.get('message')}")


# ---------------- Mock ----------------
class MockASR(ASR):
    def __init__(self, c: dict, fail: str = ""):
        self.fail = fail

    def recognize(self, wav_path: str, timeout: float) -> str:
        time.sleep(min(0.6, timeout))
        if self.fail == "network":
            raise AIError("network", "mock 网络错误")
        if self.fail == "timeout":
            time.sleep(timeout + 0.5)
            raise AIError("network", "mock 超时")
        if self.fail == "empty":
            raise AIError("empty", "mock 没听清")
        return "钱学森爷爷是做什么的？"


class MockLLM(LLM):
    def __init__(self, c: dict, fail: str = ""):
        self.fail = fail

    def chat(self, messages: list[dict], timeout: float) -> str:
        time.sleep(min(0.8, timeout))
        if self.fail == "unsafe":
            return "这个问题涉及杀伤力的细节。"
        return "钱学森爷爷是一位了不起的科学家，他带领大家研制火箭和导弹，让祖国更强大。你也要好好学习，长大一起探索宇宙哦！"


class MockTTS(TTS):
    def __init__(self, c: dict, fail: str = ""):
        self.fail = fail

    def synthesize(self, text: str, out_path: str, timeout: float) -> str:
        time.sleep(min(0.3, timeout))
        return make_tone(out_path, freq=660, seconds=1.2, rate=16000, volume=0.15)


def build(cfg: dict) -> tuple[ASR, LLM, TTS]:
    fail = str(cfg.get("mock_fail") or "")
    makers = {
        "asr": {"aliyun": AliyunASR, "baidu": BaiduASR, "mock": lambda c: MockASR(c, fail)},
        "llm": {"openai_compatible": OpenAICompatLLM, "deepseek": OpenAICompatLLM, "doubao": OpenAICompatLLM,
                "mock": lambda c: MockLLM(c, fail)},
        "tts": {"aliyun": AliyunTTS, "baidu": BaiduTTS, "mock": lambda c: MockTTS(c, fail)},
    }
    out = []
    for part in ("asr", "llm", "tts"):
        c = cfg.get(part) or {}
        prov = str(c.get("provider") or "")
        if prov not in makers[part]:
            raise AIError("config", f"{part}.provider={prov!r} 不支持，可选 {list(makers[part])}")
        out.append(makers[part][prov](c))
    return tuple(out)  # type: ignore[return-value]
