#!/bin/sh
# 设置管理员数字密码（在 RDK X5 上运行）：sudo sh set-admin-pin.sh
# 密码输入时不回显，只把 SHA-256 哈希写入 /opt/rdk-exhibit/config/app.json，然后重启展览程序。
set -eu
CFG_DIR=/opt/rdk-exhibit/config
CFG="$CFG_DIR/app.json"
RUN_USER="${RUN_USER:-exhibit}"
[ "$(id -u)" = 0 ] || exec sudo sh "$0" "$@"

restore() { stty echo 2>/dev/null || true; }
trap restore EXIT INT TERM

ask() {
  printf "%s" "$1" >&2
  stty -echo
  read -r v
  stty echo
  echo >&2
  printf "%s" "$v"
}

p1="$(ask "请输入新的管理员数字密码（4–12 位数字）：")"
case "$p1" in
  *[!0-9]*|"") echo "只能包含数字" >&2; exit 1;;
esac
len=$(printf "%s" "$p1" | wc -c)
if [ "$len" -lt 4 ] || [ "$len" -gt 12 ]; then echo "长度需为 4–12 位" >&2; exit 1; fi
p2="$(ask "请再输入一次：")"
[ "$p1" = "$p2" ] || { echo "两次输入不一致，未修改" >&2; exit 1; }

hash=$(printf "%s" "$p1" | sha256sum | cut -d" " -f1)
unset p1 p2

mkdir -p "$CFG_DIR"
python3 - "$CFG" "$hash" <<'EOF'
import json, os, sys
path, h = sys.argv[1], sys.argv[2]
data = {}
if os.path.exists(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        print("原 app.json 无法解析，已重新生成", file=sys.stderr)
        data = {}
data.setdefault("kiosk", {})
if not isinstance(data["kiosk"], dict):
    data["kiosk"] = {}
data["kiosk"]["admin_password_sha256"] = h
tmp = path + ".tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
os.replace(tmp, path)
EOF
chown "$RUN_USER:$RUN_USER" "$CFG" 2>/dev/null || true
chmod 640 "$CFG"
echo "已保存（只保存了密码的哈希值）：$CFG"

if systemctl is-enabled rdk-exhibit >/dev/null 2>&1; then
  systemctl restart rdk-exhibit
  echo "展览程序已重启，新密码生效。"
fi
echo "使用方法：首页右上角空白处 3 秒内连点 5 次 → 输入密码 → 管理页（硬件自检、退出程序）。"
