#!/bin/sh
# 恢复为普通桌面（开发调试用）：停止并禁用展览服务，开机进入图形桌面。
set -eu
[ "$(id -u)" = 0 ] || { echo "请用 sudo 运行"; exit 1; }
systemctl disable --now rdk-exhibit.service 2>/dev/null || true
systemctl set-default graphical.target
echo "已恢复桌面模式。立即进入桌面：sudo systemctl start lightdm   （或 sudo reboot）"
