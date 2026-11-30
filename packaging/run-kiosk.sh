#!/bin/sh
# 由 systemd 调用：在 tty1 上启动只有展览程序一个客户端的 X 服务器。
# xinit 的退出码不等于程序的退出码，所以由 kiosk-session.sh 写标记文件来传递“管理员退出”。
FLAG="${XDG_RUNTIME_DIR:-/tmp}/rdk-exhibit.admin-exit"
rm -f "$FLAG"

# 重启服务时，上一个 X 服务器可能还没完全退出：最多等 10 秒；锁文件的进程已不存在则视为残留并清除
LOCK=/tmp/.X0-lock
i=0
while [ -e "$LOCK" ] && [ $i -lt 20 ]; do
  pid=$(tr -d ' ' < "$LOCK" 2>/dev/null)
  if [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; then
    rm -f "$LOCK" /tmp/.X11-unix/X0 2>/dev/null
    break
  fi
  sleep 0.5
  i=$((i + 1))
done

/usr/bin/xinit /opt/rdk-exhibit/bin/kiosk-session.sh -- :0 vt1 -keeptty -nocursor -s 0 -dpms -nolisten tcp
if [ -e "$FLAG" ]; then
  rm -f "$FLAG"
  exit 10
fi
exit 1
