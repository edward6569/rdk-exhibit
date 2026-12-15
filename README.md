# RDK X5“两弹一星”触摸展览应用

运行在地平线 RDK X5（aarch64 / Ubuntu 22.04）上的触摸展览程序，基于 Python 3.10 + PySide6。开机直接全屏进入展览首页，无桌面、无光标，观众无法误退出。

| 模块 | 说明 |
|---|---|
| 首页 | 四个展览入口（2×2）+ AI 对讲入口 |
| 时间线 | 1960–1970 五个节点，手指横向滑动，点开看详情与语音解说 |
| 展品 | 6 件展品，详情页图片可左右滑动 |
| 人物 | 23 位“两弹一星”功勋奖章获得者（7 位追授） |
| 历史回顾 | 1945 年历史背景与“两弹一星”成就对照；克制的示意动画（≤150 粒子、约 4 秒） |
| AI 对讲 | 按住说话 → 语音识别 → 大模型（儿童科普约束）→ 语音合成播放；每次最多 5 轮 / 3 分钟 |
| 趣味互动 | 三个“两弹一星”主题小游戏：科学家猜猜乐、历史时刻猜猜猜、拼大国重器（默认开启，可在 `app.json` 关闭） |
| 音量调节 | 每页右上角的喇叭按钮：− / + 每档 10%、静音，调整时播放提示音试听；管理员页顶部也可调 |
| 管理员页 | 首页右上角连点 5 次 + 数字密码：硬件自检、音量、退出程序 |

所有展览文字来自 `data/*.json`，图片音频来自 `assets/`，均可在板子上通过外部目录替换，无需重新打包。

> 当前展览文字为**初稿**：依据百度百科等公开资料用自己的话改写，正式展出前需由展馆审核，详见 [docs/展览文字说明.md](docs/展览文字说明.md)。人物与时间线图片大多来自 Wikimedia Commons（有授权），仅于敏、陈能宽、周光召 3 张人物照仍为百度百科临时图（未授权，正式展出前须替换），4 件馆藏展品为项目方提供的实拍照片，详见 [docs/图片来源.md](docs/图片来源.md)。历史回顾页的地图为中性示意面板，需替换为经审核的合规底图。

## 截图

以下截图由界面测试 `tools/ui_smoke.py` 以 1024×600 离屏生成（与板子相同的 PySide6 6.8.0.2；硬件自检截图为板上实拍，管理员页截图中的设备报告为开发电脑的，仅示意布局），配色为“星河”中国红主题：深红径向渐变底、星点与轨道线、半透明卡片、金色细线与英文编号。

<p align="center">
  <img src="docs/images/home-hdmi.png" width="820" alt="首页：开机直接进入，四个展览入口 + AI 对讲">
  <br><sub>首页：开机直接进入</sub>
</p>

<table>
  <tr>
    <td align="center"><img src="docs/images/timeline.png" width="400" alt="时间线列表"><br><sub>时间线：横向滑动</sub></td>
    <td align="center"><img src="docs/images/timeline-detail.png" width="400" alt="时间线详情"><br><sub>时间线详情：图片、文字、语音解说</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/exhibits.png" width="400" alt="展品列表"><br><sub>展品：3×2 网格</sub></td>
    <td align="center"><img src="docs/images/exhibit-detail.png" width="400" alt="展品详情"><br><sub>展品详情：图片左右滑动</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/people.png" width="400" alt="人物列表"><br><sub>人物：23 位功勋奖章获得者</sub></td>
    <td align="center"><img src="docs/images/person-detail.png" width="400" alt="人物详情"><br><sub>人物详情（追授标识）</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/history-anim.png" width="400" alt="历史回顾动画进行中"><br><sub>历史回顾：示意动画进行中</sub></td>
    <td align="center"><img src="docs/images/history-done.png" width="400" alt="历史回顾动画结束"><br><sub>动画结束：铭记历史 · 珍爱和平</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/ai-talk.png" width="400" alt="AI 对讲正在说"><br><sub>AI 对讲：正在说（模拟模式）</sub></td>
    <td align="center"><img src="docs/images/hwcheck.png" width="400" alt="硬件自检页"><br><sub>硬件自检：设备报告、录放音、触摸四角测试</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/volume-panel.png" width="400" alt="音量面板"><br><sub>音量面板：右上角喇叭按钮展开</sub></td>
    <td align="center"><img src="docs/images/admin-volume.png" width="400" alt="管理员页音量条"><br><sub>管理员页：顶部音量条</sub></td>
  </tr>
</table>

## 目录结构

```
main.py              程序入口（命令行参数见下）
ui/                  页面：首页、时间线、展品、人物、历史回顾、AI 对讲、管理员 / 硬件自检
  games/             三个小游戏（默认开启）
modules/             设备层与业务逻辑
  audio/             USB 音频设备选择、录音（16 kHz WAV）、播放
  ai/                ASR / LLM / TTS 适配器、问答流程、内容检查、每日计数、链路自检
  display.py         屏幕检测与按 1024×600 设计自动缩放
  kiosk.py           全屏、隐藏光标、屏蔽退出、无操作超时、管理员热区
  touch.py           触摸设备识别、惯性滑动、触摸坐标测试
  paths.py           资源定位：外部目录优先，其次可执行文件内置
data/                展览文字 JSON（timeline / exhibits / people / history / home / games）
assets/              图片（来源见 docs/图片来源.md）、音频、字体
config/              配置模板：ai.example.json、app.example.json、sensitive_words.txt
packaging/           Dockerfile、一键打包脚本、systemd 服务与安装脚本
tools/               开发用测试脚本（不打包）
docs/                部署说明、AI 配置说明、展览文字说明、图片来源
```

## 开发与调试

板子上（或任意装有 Python 3.10 的 Linux / Windows）：

```bash
python3 -m venv ~/exhibit-venv
~/exhibit-venv/bin/pip install -r requirements.txt
~/exhibit-venv/bin/python main.py --windowed          # 1024×600 窗口，Ctrl+Shift+Q 退出
```

> PySide6 锁定为 6.8.0.2：这是 Ubuntu 22.04（glibc 2.35）aarch64 上 pip 能安装的最新版本。

常用参数：

| 参数 | 作用 |
|---|---|
| `--windowed` | 窗口模式（开发用），不全屏、不隐藏光标 |
| `--page NAME` | 启动后直接进入某页：`timeline` `exhibits` `people` `history` `ai`（小游戏开启时可用 `games` `game_memory` `game_year` `game_puzzle`） |
| `--mock-ai` | AI 对讲使用模拟供应商，不联网 |
| `--hwcheck` | 硬件自检页：测试音、录音回放、触摸四角测试 |
| `--report` | 在终端打印屏幕 / 触摸 / 音频设备报告（可通过 SSH 运行） |
| `--audio-test` | 命令行播放测试音并录音 3 秒 |
| `--ai-test` | AI 对讲链路自检：用真实接口跑一轮（不需要麦克风） |
| `--screenshot FILE` | 启动几秒后截图并退出（远程查看界面用） |
| `--screenshot-delay SEC` | 配合 `--screenshot`，截图前等待的秒数（默认 3） |

测试脚本（在项目根目录、板子上运行）：

```bash
QT_QPA_PLATFORM=offscreen python tools/ui_smoke.py /tmp/shots   # 逐页截图 + 布局/动画/生命周期检查
QT_QPA_PLATFORM=offscreen python tools/games_smoke.py /tmp/game_shots  # 小游戏开关与通关流程截图检查
python tools/ai_smoke.py --online                                # AI 模拟流程 + 真实接口错误处理
EXHIBIT_HOME=/opt/rdk-exhibit python tools/ai_live_test.py       # 用真实密钥跑完整链路
# 离线生成语音解说，用法见 docs/展览文字说明.md
sudo cat /opt/rdk-exhibit/config/ai.json | python tools/gen_narration.py --config - --data /opt/rdk-exhibit/data --out /tmp/narr
```

## 开发须知

- **页面注册**：页面在 `ui/app_window.py` 的 `PAGES` 表里按名称懒加载（`ui/<name>_page.py` 中的类）。某页模块缺失或出错时只显示“暂未开放”，不影响其它页面。新增页面：写一个继承 `ui/widgets.py` 中 `Page` 的类，加进 `PAGES`，再在首页加入口。
- **小游戏隔离**：游戏页名单在 `GAME_PAGES`；`games.enabled` 为 `false` 时首页不显示入口，`--page` 和代码跳转也进不去。游戏默认开启；改动游戏时请保证关闭状态下界面与无游戏版完全一致。
- **配置合并**：`modules/appconfig.py` 以内置默认值为底，逐项合并外部 `config/app.json`；类型与默认值不符的项沿用默认值并记错误日志。新增配置项请先在默认值里声明，才有类型检查和兜底。
- **资源路径**：一律通过 `modules/paths.py` 查找，外部目录 `EXHIBIT_HOME`（默认 `/opt/rdk-exhibit/`）优先于打包内置，不要写死路径。
- **主题与性能**：颜色、字体、样式只在 `ui/theme.py` 定义。RDK X5 只有 CPU 绘制，背景与卡片按尺寸合成一次后缓存，避免实时模糊、透明叠加动画和大量粒子。
- **提交前**：在板子上跑 `tools/ui_smoke.py` 和 `tools/games_smoke.py`；改了 AI 模块再跑 `tools/ai_smoke.py`。界面有变化时顺手更新 `docs/images/` 里的截图。
- **密钥**：`config/ai.json` 只放在板子上，不提交、不打包；仓库只保留 `ai.example.json`。

## 打包（x86_64 PC → aarch64 单文件）

Windows + Docker Desktop：

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

Linux / WSL：`sh packaging/build.sh`；在 aarch64 设备上原生打包：`sh packaging/build.sh --native`。

产物在 `dist/`：`rdk-exhibit`（约 63 MB）、`file-check.txt`（必须含 `ARM aarch64`）、`build-info.txt`。打包脚本会检查产物中是否包含全部页面、AI 模块、HTTPS 支持与 Qt 插件，缺失即失败。默认使用国内镜像源（DaoCloud / 清华），可通过参数改为直连。`config/ai.json` 即使存在也不会被打包。

## 部署到 RDK X5

把 `dist/rdk-exhibit` 与 `packaging/` 下的 `install.sh`、`run-kiosk.sh`、`kiosk-session.sh`、`rdk-exhibit.service`、`uninstall-kiosk.sh`、`set-admin-pin.sh` 拷到板子同一目录，然后：

```bash
sudo sh install.sh ./rdk-exhibit exhibit   # 安装依赖、创建运行用户、安装并启用开机自启
sudo sh set-admin-pin.sh                   # 设置管理员数字密码（只保存哈希）
sudo reboot                                # 重启后直接进入展览首页
```

常用命令：

```bash
journalctl -t rdk-exhibit -f               # 实时日志
sudo systemctl restart rdk-exhibit         # 重启程序（替换内容后）
sudo sh uninstall-kiosk.sh                 # 恢复为普通桌面
```

升级已安装的板子（只换可执行文件；配置、展览文字和解说音频都在 `/opt/rdk-exhibit/` 外部目录，不受影响）：

```bash
# 1. 先备份现有版本
B=/opt/rdk-exhibit-backup-$(date +%Y%m%d-%H%M%S)
sudo mkdir -p "$B" && sudo cp -a /opt/rdk-exhibit/rdk-exhibit /opt/rdk-exhibit/bin /opt/rdk-exhibit/config /opt/rdk-exhibit/data "$B"/
# 2. 把新的 dist/rdk-exhibit 拷到板子 /tmp 后安装并重启
sha256sum /tmp/rdk-exhibit                  # 与打包机上的哈希核对
sudo install -m 755 /tmp/rdk-exhibit /opt/rdk-exhibit/rdk-exhibit
sudo systemctl restart rdk-exhibit
systemctl is-active rdk-exhibit             # 应为 active
```

回滚：`sudo install -m 755 "$B/rdk-exhibit" /opt/rdk-exhibit/rdk-exhibit && sudo systemctl restart rdk-exhibit`。

> 可执行文件约 63 MB，请直接从打包机拷到板子，不要经慢速跳板中转。通过 Windows 跳板机 SSH 到板子时，跳板的 shell 是 cmd，嵌套命令里的 `$` 和引号容易被改写，建议把要执行的命令写成脚本，`scp` 到板子 `/tmp` 后用 `bash` 执行。

### 板载声卡音量（ES8326）

外接音箱插在板子的耳机口（板载 ES8326 声卡）时，系统混音器默认把 `DAC` 和耳机输出 `HPL` 各设在 −20 dB，两级叠加后声音明显比接电脑时小。部署时把两级都调到 0 dB（只是取消衰减，不额外放大）并保存，重启后保持：

```bash
sudo cp /var/lib/alsa/asound.state /var/lib/alsa/asound.state.bak   # 备份原设置
amixer -c 0 sset DAC 191      # 0 dB（范围 0–191）
amixer -c 0 sset HPL 191      # 0 dB；当前路由下 HPL 同时控制左右声道
sudo alsactl store 0          # 保存，开机自动恢复
amixer -c 0 sget DAC; amixer -c 0 sget HPL   # 确认均为 [0.00dB]
```

系统音量调好后，日常大小用程序里的音量按钮调；若整体太响，可把 `DAC` 往回调（每 2 格约 1 dB）。

详细步骤（USB 音箱验证、触摸坐标校准、屏幕旋转、常见问题）见 [docs/部署说明.md](docs/部署说明.md)。

## 小游戏（默认开启）

“趣味互动”里有三个小游戏，**默认开启**。在配置里关闭后，首页、导航和无游戏版完全一致，游戏页面也无法进入。

| 游戏 | 玩法 |
|---|---|
| 科学家猜猜乐 | 4×3 共 12 张卡、6 对，每对是同一位科学家的照片卡和姓名卡。每局从 20 位有授权照片的人物中随机抽 6 位。配对成功后保持翻开并显示成就标签，翻错 0.8 秒后翻回；全部配对后显示步数和用时。 |
| 历史时刻猜猜猜 | 从时间线的 5 个关键年份（1960、1964、1966、1967、1970）中随机选一个。用 −5 / −1 / +1 / +5 大按钮调年份后提交，提示“早了 / 晚了”并缩小范围，猜中后显示当年的事件。不用键盘和输入框。 |
| 拼大国重器 | 东方红一号卫星图片切成 3×3 共 9 块并打乱。点一块选中，再点另一块交换位置；复原后播放成功音效并显示名称与年份。 |

<p align="center">
  <img src="docs/images/game-home.png" width="820" alt="开启趣味互动后的首页">
  <br><sub>首页：右下角为趣味互动入口（06 / GAMES）</sub>
</p>

<table>
  <tr>
    <td align="center"><img src="docs/images/game-hub.png" width="400" alt="趣味互动选择页"><br><sub>趣味互动：三个小游戏入口</sub></td>
    <td align="center"><img src="docs/images/game-memory.png" width="400" alt="科学家猜猜乐"><br><sub>科学家猜猜乐：翻牌配对</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/game-year.png" width="400" alt="历史时刻猜猜猜"><br><sub>历史时刻猜猜猜：年份步进与提示</sub></td>
    <td align="center"><img src="docs/images/game-puzzle.png" width="400" alt="拼大国重器"><br><sub>拼大国重器：3×3 点击交换拼图</sub></td>
  </tr>
</table>

（以上为当前“星河”中国红主题下在 RDK X5 上运行 `tools/games_smoke.py` 生成的 1024×600 界面截图。）

**开启 / 关闭**：默认开启，`app.json` 里不写 `"games"` 即为开启。要关闭时，在板子的 `/opt/rdk-exhibit/config/app.json` 顶层加上 `"games"` 一项（改回 `true` 或删掉该项即重新开启），重启服务即可，无需重新打包：

```json
{
  "kiosk": { "admin_password_sha256": "…原有内容保持不变…" },
  "games": { "enabled": false }
}
```

```bash
sudoedit /opt/rdk-exhibit/config/app.json   # 注意保留原有的 kiosk 等配置，JSON 逗号别漏
sudo systemctl restart rdk-exhibit
```

开启时首页右栏分成上下两块：上面是 AI 对讲，下面是“趣味互动”入口。关闭后入口消失，右栏只剩 AI 对讲。

**内容**：游戏文字在 `data/games.json`，同样可以放到外部目录覆盖。

- `memory.people`：参与翻牌的人物 id 和成就标签（标签为初稿，待审核）。于敏、陈能宽、周光召三位暂用百度百科临时图，未列入。
- `year.nodes`：参与猜年份的时间线节点 id；`min` / `max` 是初始范围。
- `puzzle.items`：拼图图片、裁剪范围 `crop`（原图像素 `[x, y, 宽, 高]`，不写则从中间裁成 4:3）、名称、年份与介绍，可以加多张，每局随机。

**音效**：配对成功、翻错 / 猜错、过关三种提示音由程序用正弦波合成（`ui/games/common.py`），不依赖外部素材，没有版权问题。

**测试**：`QT_QPA_PLATFORM=offscreen python tools/games_smoke.py /tmp/game_shots` 会检查开关、三个游戏的完整通关流程并逐步截图。

## 配置与内容替换

板子上的外部目录 `/opt/rdk-exhibit/`（环境变量 `EXHIBIT_HOME` 可改）中的同名文件优先于可执行文件内置的版本：

| 路径 | 说明 |
|---|---|
| `config/ai.json` | AI 对讲配置（含密钥，权限 600，只放在板子上）。模板见 `config/ai.example.json`，说明见 [docs/ai配置说明.md](docs/ai配置说明.md) |
| `config/app.json` | 运行参数：音频设备关键字、默认音量、无操作超时、管理员密码哈希等。模板见 `config/app.example.json` |
| `config/sensitive_words.txt` | AI 回复内容检查词表 |
| `data/*.json` | 展览文字，放同名文件即可覆盖 |
| `assets/...` | 图片 / 音频 / 字体，按 JSON 中的相对路径放置（图片请用 JPG/PNG） |

音量调节只改程序内的播放音量（解说、AI 回答、自检测试音共用），不改系统 / USB 音箱的硬件音量；调节结果不保存，重启程序后恢复 `config/app.json` 中的 `audio.volume`（默认 `0.8`，即 80%）。若 100% 仍不够响，先检查系统混音器：板载声卡见上文“板载声卡音量（ES8326）”，USB 音箱可用 `alsamixer` 调高硬件音量。首页的音量按钮在隐藏管理员热区左侧，不影响连点进入管理员页。

界面配色在 `ui/theme.py` 中定义（“星河”中国红，只有这一套）。整屏背景按窗口尺寸绘制一次并缓存，首页卡片配图与压暗渐变也按尺寸合成一次，运行时只贴图，不做动画、模糊或实时混合。年份、编号用内置的 Barlow Condensed 窄体字（`assets/fonts/`，SIL OFL），中文仍用系统的 Noto Sans CJK。首页底部语录取自 `data/home.json` 的 `quotes`，每 15 秒换一条，可按展馆审核意见增删。

AI 对讲默认使用阿里云智能语音交互（ASR + TTS）与 OpenAI 兼容接口的大模型（DeepSeek、通义千问等），也支持百度语音；改配置即可切换供应商。

## 现状与待办

- 已在 RDK X5（HDMI 1920×1080 显示器）上实测：开机约 27 秒进入首页，各页面、AI 对讲真实链路、开机自启、管理员入口均正常。
- 已接入 1024×600 HDMI 触摸屏（ILI 多点触摸控制器，USB HID）：免驱识别，按原生分辨率 1:1 显示，点按与页面切换正常。触摸 USB 线须接屏幕上的数据（Touch）口；换屏后重启程序或板子即可按新分辨率适配。
- 2026-12-01 在 RDK X5 + 1024×600 触摸屏上实测音量调节版本：每页右上角音量面板、讲解播放正常（管理页音量条未在板子上测）；板载声卡 DAC / HPL 已从 −20 dB 调到 0 dB。
- 2026-12-15 按当前主程序重新截取 README 界面截图（离屏渲染）；`hwcheck.png`、`admin-volume.png` 待板子联网后在板上重截。
- 展览文字为初稿（待审核）；时间线、展品、人物共 34 段语音解说已用 `tools/gen_narration.py` 离线合成，已收录在 `assets/audio/`（板端亦可通过 `/opt/rdk-exhibit/assets/audio/` 覆盖），详见 [docs/展览文字说明.md](docs/展览文字说明.md)。
- 三个小游戏（2026-12-15 起默认开启）已于 2026-12-01 在板子上开启实测：首页入口、趣味互动页、翻牌、拼图交换、猜年份提交与“早了 / 晚了”提示均正常；完整通关和提示音尚待现场确认。成就标签文字待审核。
- 待办：USB 音箱的麦克风录音与播放待用 `--hwcheck` 完整验证；触摸四角精度待现场测试；于敏、陈能宽、周光召 3 张百度百科临时图的替换、专业配音与合规地图待展馆提供。
