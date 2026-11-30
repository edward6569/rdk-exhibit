# AI 对讲配置说明

AI 对讲的配置文件**只从外部目录读取**，不打包进可执行文件（因为含密钥）：

```
/opt/rdk-exhibit/config/ai.json          ← 正式配置（权限 600，属主为运行用户）
/opt/rdk-exhibit/config/sensitive_words.txt  ← 可选，替换内置的内容检查词表
```

文件不存在、JSON 格式错误、`enabled` 为 `false` 或缺少密钥时，首页 AI 卡片显示“暂未开放”，其它展览功能不受影响。

## 快速开始

```bash
sudo mkdir -p /opt/rdk-exhibit/config
sudo cp config/ai.example.json /opt/rdk-exhibit/config/ai.json   # 模板在项目 config/ 下
sudo nano /opt/rdk-exhibit/config/ai.json                         # 填入阿里云 AccessKey/Appkey 与 LLM 的 API Key
sudo chown exhibit:exhibit /opt/rdk-exhibit/config/ai.json
sudo chmod 600 /opt/rdk-exhibit/config/ai.json
```

改完重新进入 AI 对讲页即生效（每次进入都会重新读取配置），无需重启程序。

## 字段说明

### 阿里云准备工作（默认方案）

1. 开通「智能语音交互」，在控制台**创建项目**，记下项目的 **Appkey**（一句话识别和语音合成可共用同一个项目）。
2. 在「AccessKey 管理」创建 AccessKey（建议用 RAM 子账号，只授予 `AliyunNLSFullAccess` 权限），记下 **AccessKey ID / AccessKey Secret**。
3. 三个值分别填入 `asr` 和 `tts` 的 `access_key_id`、`access_key_secret`、`appkey`。程序会自动用 AccessKey 换取 Token（约 24 小时有效，自动续期），不需要手动填 Token。

### asr（语音识别）

| 字段 | 含义 |
|---|---|
| `provider` | `aliyun`（默认，阿里云一句话识别）、`baidu` 或 `mock`（模拟，不联网） |
| `access_key_id` / `access_key_secret` | 阿里云 AccessKey |
| `appkey` | 智能语音交互项目的 Appkey |
| `region` | 地域，默认 `cn-shanghai` |
| `timeout` | 本步超时（秒） |

改用百度时：`provider` 填 `baidu`，并填 `api_key`、`secret_key`（百度「语音技术」应用），可选 `url`（标准版 `https://vop.baidu.com/server_api` / 极速版 `https://vop.baidu.com/pro_api`）与 `dev_pid`（`1537` / 极速版 `80001`）。

### llm（大模型对话）

| 字段 | 含义 |
|---|---|
| `provider` | `openai_compatible`（也可写 `deepseek` / `doubao`，等价）或 `mock` |
| `base_url` | DeepSeek：`https://api.deepseek.com`；豆包（火山方舟）：`https://ark.cn-beijing.volces.com/api/v3` |
| `model` | DeepSeek：`deepseek-chat`；豆包：填方舟控制台里的**接入点 ID**（ep-xxxx） |
| `api_key` | 对应平台的 API Key |
| `temperature` / `max_tokens` | 生成参数；`max_tokens` 默认 1024。推理类模型（如 deepseek-flash、deepseek-reasoner、开启思考的 qwen3）会先消耗 token 思考，设太小会导致正文为空；回答长度由提示词和程序截断（≤120 字）控制 |
| `timeout` | 本步超时（秒） |

其它兼容 OpenAI `/chat/completions` 接口的国内模型同样只需改这三项。例如**阿里云通义千问**（百炼 / DashScope，API Key 在百炼控制台单独申请，不是上面的 AccessKey）：

```json
"llm": { "provider": "openai_compatible", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
         "model": "qwen-plus", "api_key": "sk-...", "temperature": 0.7, "max_tokens": 1024, "timeout": 10 }
```

### tts（语音合成）

| 字段 | 含义 |
|---|---|
| `provider` | `aliyun`（默认）、`baidu` 或 `mock` |
| `access_key_id` / `access_key_secret` / `appkey` / `region` | 同 ASR（可填同一组） |
| `voice` | 发音人，默认 `aitong`（艾彤，儿童音）；其它如 `sitong`（思彤，儿童音）、`xiaoyun`（小云，标准女声）。以控制台「语音合成」发音人列表为准 |
| `volume` | 音量 0–100，默认 50 |
| `speech_rate` / `pitch_rate` | 语速 / 语调，-500–500，默认 0；给小朋友听可把语速调慢到 -100 左右 |
| `timeout` | 本步超时（秒） |

改用百度时：`provider` 填 `baidu`，填 `api_key`、`secret_key`，可选 `per`（`4` 度丫丫童声）、`spd` / `pit` / `vol`（0–15）。

程序固定请求 WAV 格式，以便在 USB 音箱走 ALSA 回退播放时也能播放。

### limits（使用限制）

| 字段 | 默认 | 含义 |
|---|---|---|
| `max_rounds` | 5 | 每次进入最多提问轮数 |
| `max_seconds` | 180 | 每次进入最长时长（到时等当前回答说完再结束） |
| `round_total_timeout` | 20 | 一轮（识别+思考+合成）总时长上限，超时提示“网络有点忙，稍后再试” |
| `max_consecutive_failures` | 3 | 连续失败次数达到后结束本次对讲 |
| `daily_max_rounds` | 500 | 每日总轮数上限（0 为不限）；达到后首页显示“今天的小助手休息啦” |

每日计数保存在 `/opt/rdk-exhibit/state/ai_usage.json`（只有日期和次数，不含对话内容）。

### system_prompt

LLM 的系统提示词，已按需求写好儿童内容约束（童趣语言、限定主题、不谈杀伤与暴力、2–3 句、可加鼓励语）。可由展馆修改；留空时自动使用模板中的默认提示词。

### sensitive_words_file

回复内容检查词表（system prompt 之外的第二道防线）。回复中出现任一词时，改为播放兜底话术“这个问题我们换一个吧，你想知道科学家们的故事吗？”。外部目录同名文件优先。

## 隐私

- 录音、识别文字、回复文字都不在本地保存；临时 WAV 每轮结束或离开页面时立即删除。
- 日志只记录各步骤耗时和错误类型，不记录对话内容。
- 请在所选云服务控制台确认数据留存策略，并在交付材料中注明其隐私政策链接。

## 调试

```bash
# 不联网，用模拟供应商看完整流程
./rdk-exhibit --windowed --mock-ai --page ai

# 板上测试（开发用）：模拟流程 + 用无效密钥验证真实接口地址与错误处理
python tools/ai_smoke.py --online
```

日志中的错误类型：`auth`（密钥错误）、`quota`（配额超限）、`network`（网络/超时/服务端错误）、`empty`（没听清）、`config`（配置缺失）、`bad_response`（返回异常）。
