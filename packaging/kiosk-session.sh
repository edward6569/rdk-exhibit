#!/bin/sh
# X 会话：关闭屏保与节能，执行可选的屏幕/触摸设置，然后运行展览程序。
xset s off -dpms s noblank 2>/dev/null
# 屏幕旋转、触摸坐标映射等现场设置（按需创建，示例见部署说明）
[ -x /opt/rdk-exhibit/display-setup.sh ] && /opt/rdk-exhibit/display-setup.sh
/opt/rdk-exhibit/rdk-exhibit
code=$?
echo "rdk-exhibit 退出，退出码 $code"
[ "$code" = "10" ] && touch "${XDG_RUNTIME_DIR:-/tmp}/rdk-exhibit.admin-exit"
exit "$code"
