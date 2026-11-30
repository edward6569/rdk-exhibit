"""AI 对讲测试（开发用，不打包）。

  python tools/ai_smoke.py [--online] [截图目录]

--online：用无效密钥请求真实的百度/DeepSeek 接口，验证地址正确、错误能被识别为 auth（不需要真实密钥）。
其余为模拟供应商下的完整界面流程测试（板上无麦克风时录到的是静音，不影响流程）。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["EXHIBIT_HOME"] = tempfile.mkdtemp(prefix="aitest-home-")  # 隔离每日计数等状态
os.environ["EXHIBIT_AI_MOCK"] = "1"

failures: list[str] = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


def online_tests():
    from modules.ai.providers import AIError, BaiduToken, OpenAICompatLLM

    try:
        BaiduToken.get("invalid-key", "invalid-secret", 8)
        check(False, "百度鉴权：无效密钥应失败")
    except AIError as e:
        check(e.kind == "auth", f"百度鉴权：无效密钥 → {e.kind}（{str(e)[:80]}）")
    try:
        OpenAICompatLLM({"api_key": "sk-invalid", "base_url": "https://api.deepseek.com", "model": "deepseek-chat"}).chat(
            [{"role": "user", "content": "你好"}], 10)
        check(False, "DeepSeek：无效密钥应失败")
    except AIError as e:
        check(e.kind == "auth", f"DeepSeek：无效密钥 → {e.kind}（{str(e)[:80]}）")

    from modules.ai.providers import AliyunASR, AliyunToken, AliyunTTS
    bad = {"access_key_id": "LTAIinvalidkey000000", "access_key_secret": "invalidsecret", "appkey": "invalidappkey"}
    try:
        AliyunToken.get(bad, 8)
        check(False, "阿里云 CreateToken：无效 AccessKey 应失败")
    except AIError as e:
        check(e.kind == "auth", f"阿里云 CreateToken：无效 AccessKey → {e.kind}（{str(e)[:90]}）")
    # 绕过 CreateToken，直接用伪造 Token 请求网关，验证 ASR/TTS 接口地址与错误码处理
    AliyunToken._cache[(bad["access_key_id"], bad["access_key_secret"], "cn-shanghai")] = ("faketoken", time.time() + 600)
    import wave
    wav = os.path.join(tempfile.gettempdir(), "aitest-silence.wav")
    with wave.open(wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 16000)
    for name, fn in (("ASR", lambda: AliyunASR(bad).recognize(wav, 8)),
                     ("TTS", lambda: AliyunTTS(bad).synthesize("你好", wav + ".out.wav", 8))):
        # 每次重新放入伪造 Token（上一步鉴权失败会正确地清除缓存）
        AliyunToken._cache[(bad["access_key_id"], bad["access_key_secret"], "cn-shanghai")] = ("faketoken", time.time() + 600)
        try:
            fn()
            check(False, f"阿里云 {name}：伪造 Token 应失败")
        except AIError as e:
            check(e.kind == "auth", f"阿里云 {name}：伪造 Token → {e.kind}（{str(e)[:90]}）")


def signature_test():
    # 阿里云 POP 签名文档中的示例（AccessKeySecret=testsecret）
    from modules.ai.providers import pop_signature
    params = {"AccessKeyId": "testid", "Action": "DescribeRegions", "Format": "XML", "SignatureMethod": "HMAC-SHA1",
              "SignatureNonce": "3ee8c1b8-83d3-44af-a94f-4e0ad82fd6cf", "SignatureVersion": "1.0",
              "Timestamp": "2016-02-23T12:46:24Z", "Version": "2014-05-26"}
    _canon, sig = pop_signature(params, "testsecret")
    check(sig == "OLeaidS1JvxuMvnyHOwuJ+uX5qY=", f"阿里云签名与官方示例一致（{sig}）")


def unit_tests():
    signature_test()
    from modules.ai.safety import FALLBACK_ANSWER, SafetyFilter, tidy_answer

    s = SafetyFilter()
    check(len(s.words) > 5, f"敏感词表已加载 {len(s.words)} 个")
    check(s.hit("原子弹的杀伤力有多大") == "杀伤力", "敏感词命中")
    check(s.hit("钱学森爷爷很了不起") is None, "正常回答不误报")
    t = tidy_answer("**钱学森**是科学家。\n- 他研究火箭🚀\n" + "很厉害。" * 40)
    check(len(t) <= 122 and "*" not in t and "🚀" not in t, f"回答整理与截断（{len(t)} 字）")
    check(bool(FALLBACK_ANSWER), "兜底话术存在")


def ui_tests(out: Path):
    from PySide6.QtWidgets import QApplication

    from modules.appconfig import load_app_config
    from modules.fonts import load_fonts
    from modules.log import setup_logging
    from modules.paths import runtime_dir
    from ui import ai_page as A
    from ui.app_window import AppWindow

    setup_logging("WARNING")
    cfg = load_app_config()
    app = QApplication(sys.argv)
    load_fonts(app)
    win = AppWindow(cfg)
    win.setFixedSize(1024, 600)
    win.show()

    def pump(sec):
        end = time.monotonic() + sec
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.005)

    def wait(cond, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            app.processEvents()
            if cond():
                return True
            time.sleep(0.01)
        return False

    def ask(page, hold=1.0):
        page._on_press()
        pump(hold)
        page._on_release()

    def enter(fail=""):
        os.environ["EXHIBIT_AI_MOCK_FAIL"] = fail
        win.go("home")
        win.go("ai")
        return win.pages["ai"]

    # 1. 正常一轮
    p = enter()
    check(p.state == A.READY, "进入 AI 页为就绪状态")
    win.grab().save(str(out / "ai_ready.png"))
    ask(p)
    check(wait(lambda: p.state == A.THINKING, 3), "松开后进入“正在想”")
    check(win.idle._paused, "正在想时暂停无操作超时")  # noqa: SLF001
    check(wait(lambda: p.state == A.SPEAKING, 8), "收到回答后进入“正在说”")
    pump(0.3)  # 等布局更新再截图
    win.grab().save(str(out / "ai_speaking.png"))
    bubbles = p.chat_host.findChildren(A.Bubble)
    check(len([b for b in bubbles if b.isVisible()]) == 3, f"对话显示问候 + 问 + 答共 3 条（{len(bubbles)}）")
    q = [b for b in bubbles if b.isVisible()][1].findChild(A.QLabel)
    need = q.fontMetrics().horizontalAdvance(q.text())
    check(q.contentsRect().width() >= need, f"短问题气泡单行显示（宽 {q.contentsRect().width()} ≥ 文字 {need}）")
    check(wait(lambda: p.state == A.READY, 8), "播放结束回到就绪")
    check(p.rounds == 1, "计数 1 轮")
    check(not list(runtime_dir().glob("tts-*.wav")) and not list(runtime_dir().glob("rec-*.wav")), "临时录音/TTS 文件已删除")

    # 2. 5 轮上限
    for _ in range(4):
        ask(p)
        wait(lambda: p.state in (A.READY, A.ENDED), 15)
    check(p.state == A.ENDED and p.rounds == 5, f"5 轮后结束（rounds={p.rounds}）")
    pump(0.3)
    win.grab().save(str(out / "ai_end.png"))
    check(wait(lambda: win.current == "home", 6), "结束提示后自动返回首页")

    # 3. 太短
    p = enter()
    ask(p, hold=0.2)
    check(p.state == A.READY and A.MSG["too_short"] in p.hint.text(), "按得太短：提示按住说话")

    # 4. 网络失败 ×3 → 结束
    p = enter("network")
    ask(p)
    check(wait(lambda: p.state == A.READY and A.MSG["network"] in p.hint.text(), 8), "网络失败：提示“网络有点忙”")
    win.grab().save(str(out / "ai_network.png"))
    ask(p)
    wait(lambda: p.state == A.READY and p.fails == 2, 8)
    ask(p)
    check(wait(lambda: p.state == A.ENDED, 8), "连续失败 3 次结束本次对讲")

    # 5. 没听清
    p = enter("empty")
    ask(p)
    check(wait(lambda: A.MSG["empty"] in p.hint.text(), 8), "识别为空：提示“我没听清”")

    # 6. 超时：界面保持响应，按预算超时后提示
    p = enter("timeout")
    ask(p)
    t0 = time.monotonic()
    ok = wait(lambda: p.state == A.READY and A.MSG["network"] in p.hint.text(), 14)
    check(ok, f"ASR 超时后提示网络忙（{time.monotonic() - t0:.1f}s，界面事件循环未阻塞）")

    # 7. 不当内容 → 兜底话术
    p = enter("unsafe")
    ask(p)
    wait(lambda: p.rounds == 1, 10)
    texts = [w.findChild(A.QLabel).text() for w in p.chat_host.findChildren(A.Bubble)]
    from modules.ai.safety import FALLBACK_ANSWER
    check(FALLBACK_ANSWER in texts, "回复命中敏感词时改用兜底话术")

    # 8. 正在想时返回首页：立即停止，迟到的结果被丢弃
    p = enter()
    ask(p)
    wait(lambda: p.state == A.THINKING, 3)
    win.go_home()
    pump(2.5)
    check(win.current == "home" and p.rounds == 0, "正在想时返回首页，迟到结果被丢弃")
    check(not list(runtime_dir().glob("tts-*.wav")), "返回首页后无残留 TTS 文件")

    # 9. 录音中返回首页
    p = enter()
    p._on_press()
    pump(0.5)
    win.go_home()
    check(not p.rec.is_recording(), "录音中返回首页，录音立即停止")

    # 10. 3 分钟上限（测试中改为 3 秒）：等当前回答说完再结束
    p = enter()
    p.cfg["limits"]["max_seconds"] = 3
    ask(p)
    check(wait(lambda: p.state == A.ENDED, 15) and p.rounds == 1, "时间到：当前回答结束后结束对讲")

    # 11. 未配置（关闭 mock、无外部 ai.json）→ 暂未开放
    os.environ["EXHIBIT_AI_MOCK"] = "0"
    win.go("home")
    check(win.pages["home"].ai_card._subtitle == "暂未开放", "首页 AI 卡片显示“暂未开放”")
    win.go("ai")
    p = win.pages["ai"]
    check(p.state == A.DISABLED and not p.btn.isEnabled(), "未配置时按钮禁用并提示暂未开放")
    pump(0.3)
    check(not [b for b in p.chat_host.findChildren(A.Bubble) if b.isVisible()], "重新进入时旧对话已清空、不残留显示")
    win.grab().save(str(out / "ai_disabled.png"))
    win.shutdown()


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = Path(args[0] if args else "/tmp/ai_shots")
    out.mkdir(parents=True, exist_ok=True)
    if "--online" in sys.argv:
        online_tests()
    unit_tests()
    ui_tests(out)
    print("全部通过" if not failures else f"{len(failures)} 项失败")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
