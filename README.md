# RDK X5“两弹一星”触摸展览

运行在地平线 RDK X5（aarch64 / Ubuntu 22.04）上的全屏触摸展览程序，Python 3.10 + PySide6 6.8.0.2。开机直接进入首页，含时间线、展品、人物、历史回顾、AI 对讲和三个小游戏。

<p align="center"><img src="docs/images/home.png" width="760" alt="首页"></p>

全部界面截图见 [docs/截图.md](docs/截图.md)（2026-12-15 板上截取）。

## 快速开始

```bash
pip install -r requirements.txt
python main.py --windowed --mock-ai     # 1024×600 窗口、模拟 AI，Ctrl+Shift+Q 退出
```

常用参数：`--page NAME` 直达某页，`--hwcheck` 硬件自检，`--report` 打印设备报告，`--screenshot FILE` 截图后退出。完整参数表和测试脚本见 [docs/开发说明.md](docs/开发说明.md)。

## 代码结构

```
main.py      入口          ui/        各页面（games/ 为小游戏）
modules/     音频、AI、显示、kiosk、触摸、资源路径
data/        展览文字 JSON  assets/    图片、音频、字体
config/      配置模板       packaging/ 打包与部署脚本
tools/       测试脚本       docs/      详细文档
```

## 打包与部署

```bash
sh packaging/build.sh               # x86_64 + Docker 交叉打包；板上原生打包加 --native
sudo sh install.sh ./rdk-exhibit exhibit && sudo sh set-admin-pin.sh && sudo reboot
```

升级、回滚、声卡音量和常见问题见 [docs/部署说明.md](docs/部署说明.md)。展览文字、图片和配置都可以放在板子的 `/opt/rdk-exhibit/` 下覆盖，不用重新打包。

## 文档

| 文档 | 内容 |
|---|---|
| [开发说明](docs/开发说明.md) | 目录、参数、测试、开发须知、配置与内容替换 |
| [部署说明](docs/部署说明.md) | 打包、安装、升级回滚、音箱和触摸验证、常见问题 |
| [AI 配置说明](docs/ai配置说明.md) | 语音识别、大模型、语音合成的供应商配置 |
| [小游戏说明](docs/小游戏说明.md) | 玩法、开关、内容配置 |
| [展览文字说明](docs/展览文字说明.md) / [图片来源](docs/图片来源.md) | 文字审核状态、图片授权 |

## 待办

- 展览文字和游戏成就标签为初稿，待展馆审核。
- 于敏、陈能宽、周光召 3 张人物照为百度百科临时图；专业配音、合规地图待展馆提供。
- USB 音箱麦克风待用 `--hwcheck` 完整验证；触摸四角精度待现场测试。
