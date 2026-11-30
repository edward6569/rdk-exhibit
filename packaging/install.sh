#!/bin/sh
# 在 RDK X5 上安装（需 sudo）：
#   sudo sh install.sh ./rdk-exhibit [运行用户，默认 exhibit]
# 做了这些事：安装系统依赖、创建运行用户与 /opt/rdk-exhibit、放置可执行文件与脚本、
# 允许普通用户启动 X、关闭桌面自启（改为 multi-user.target）、安装并启用 systemd 服务。
set -eu
BIN="${1:?用法：sudo sh install.sh <rdk-exhibit 可执行文件> [用户名]}"
RUN_USER="${2:-exhibit}"
HERE="$(cd "$(dirname "$0")" && pwd)"
HOME_DIR=/opt/rdk-exhibit
[ "$(id -u)" = 0 ] || { echo "请用 sudo 运行"; exit 1; }
file "$BIN" | grep -q "ARM aarch64" || { echo "错误：$BIN 不是 aarch64 可执行文件"; exit 1; }

echo "== 安装系统依赖（最小 X11 与 Qt 运行库）"
apt-get install -y --no-install-recommends xserver-xorg xinit x11-xserver-utils libxcb-cursor0 \
  libxkbcommon-x11-0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxcb-xinerama0 \
  libpulse0 alsa-utils

echo "== 运行用户 $RUN_USER"
id "$RUN_USER" >/dev/null 2>&1 || useradd -m -s /bin/bash "$RUN_USER"
for g in audio video input render tty; do getent group "$g" >/dev/null && usermod -aG "$g" "$RUN_USER"; done
loginctl enable-linger "$RUN_USER" 2>/dev/null || true

echo "== 放置文件到 $HOME_DIR"
mkdir -p "$HOME_DIR/bin" "$HOME_DIR/config" "$HOME_DIR/data" "$HOME_DIR/assets" "$HOME_DIR/state"
install -m 755 "$BIN" "$HOME_DIR/rdk-exhibit"
install -m 755 "$HERE/run-kiosk.sh" "$HERE/kiosk-session.sh" "$HOME_DIR/bin/"
chown -R "$RUN_USER:$RUN_USER" "$HOME_DIR/config" "$HOME_DIR/data" "$HOME_DIR/assets" "$HOME_DIR/state"
[ -f "$HOME_DIR/config/ai.json" ] && chmod 600 "$HOME_DIR/config/ai.json"

echo "== 允许普通用户启动 X"
mkdir -p /etc/X11
printf 'allowed_users=anybody\nneeds_root_rights=yes\n' > /etc/X11/Xwrapper.config

echo "== 关闭桌面自启，安装服务"
systemctl set-default multi-user.target
sed "s/^User=.*/User=$RUN_USER/" "$HERE/rdk-exhibit.service" > /etc/systemd/system/rdk-exhibit.service
systemctl daemon-reload
systemctl enable rdk-exhibit.service
echo "== 完成。立即启动：sudo systemctl disable --now lightdm 2>/dev/null; sudo systemctl start rdk-exhibit"
echo "   或直接重启：sudo reboot      查看日志：journalctl -t rdk-exhibit -f"
