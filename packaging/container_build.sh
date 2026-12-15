#!/bin/sh
# 在 aarch64 环境（Docker 容器，或原生 aarch64 Ubuntu 22.04）中运行 PyInstaller。
#   SRC：项目源码目录（默认 /src）  OUT：产物目录（默认 /out）  PYTHON：解释器（默认 python3）
set -eu
SRC="${SRC:-/src}"
OUT="${OUT:-/out}"
PYTHON="${PYTHON:-python3}"
NAME=rdk-exhibit
WORK="$(mktemp -d /tmp/pyi-XXXXXX)"
trap 'rm -rf "$WORK"' EXIT

echo "== 架构：$(uname -m)  $($PYTHON --version)"
[ "$(uname -m)" = "aarch64" ] || { echo "错误：必须在 aarch64 环境中打包"; exit 2; }

# 复制一份干净的资源：排除 config/ai.json（含密钥，只能放在板端外部目录）
mkdir -p "$WORK/stage"
cp -r "$SRC/data" "$SRC/assets" "$WORK/stage/"
mkdir -p "$WORK/stage/config"
for f in "$SRC"/config/*; do
  case "$(basename "$f")" in ai.json) echo "注意：已排除 config/ai.json（不打包密钥）";; *) cp -r "$f" "$WORK/stage/config/";; esac
done

# 页面在 ui/app_window.py 中通过 importlib 按名称动态加载，静态分析看不到，必须显式收集。
# --collect-submodules 会在子进程里 import 项目包，因此必须在源码目录下运行（否则容器里 cwd=/ 时会静默收集不到）。
cd "$SRC"
PAGES="ui.home_page ui.timeline_page ui.exhibits_page ui.people_page ui.history_page ui.ai_page ui.games.hub_page ui.games.memory_page ui.games.year_page ui.games.puzzle_page"
HIDDEN=""
for m in $PAGES modules.ai.providers modules.ai.pipeline; do HIDDEN="$HIDDEN --hidden-import $m"; done
REQUIRED_MODULES="$PAGES modules.ai.providers modules.ai.pipeline modules.ai.selftest requests urllib3"
REQUIRED_FILES="_ssl.cpython libqxcb.so libffmpegmediaplugin.so data/timeline.json config/sensitive_words.txt"

VERSION="$(date +%Y%m%d-%H%M)"
echo "$VERSION" > "$WORK/stage/config/VERSION"

$PYTHON -m PyInstaller --noconfirm --clean --onefile --name "$NAME" \
  --workpath "$WORK/build" --specpath "$WORK/spec" --distpath "$WORK/dist" \
  --paths "$SRC" \
  --add-data "$WORK/stage/data:data" \
  --add-data "$WORK/stage/assets:assets" \
  --add-data "$WORK/stage/config:config" \
  --collect-submodules ui --collect-submodules modules \
  $HIDDEN \
  --exclude-module tkinter --exclude-module numpy \
  --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets \
  --exclude-module PySide6.QtWebEngineQuick --exclude-module PySide6.QtWebChannel \
  --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQuickWidgets \
  --exclude-module PySide6.QtQuick3D --exclude-module PySide6.Qt3DCore --exclude-module PySide6.Qt3DRender \
  --exclude-module PySide6.QtCharts --exclude-module PySide6.QtDataVisualization --exclude-module PySide6.QtGraphs \
  --exclude-module PySide6.QtPdf --exclude-module PySide6.QtPdfWidgets --exclude-module PySide6.QtDesigner \
  --exclude-module PySide6.QtSql --exclude-module PySide6.QtTest --exclude-module PySide6.QtBluetooth \
  --exclude-module PySide6.QtNfc --exclude-module PySide6.QtPositioning --exclude-module PySide6.QtLocation \
  --exclude-module PySide6.QtSensors --exclude-module PySide6.QtSerialPort --exclude-module PySide6.QtRemoteObjects \
  --exclude-module PySide6.QtScxml --exclude-module PySide6.QtTextToSpeech --exclude-module PySide6.QtHelp \
  --exclude-module PySide6.QtUiTools --exclude-module PySide6.QtSpatialAudio --exclude-module PySide6.QtHttpServer \
  "$SRC/main.py"

echo "== 检查产物是否包含必需模块"
LIST="$WORK/contents.txt"
$PYTHON -m PyInstaller.utils.cliutils.archive_viewer --list --recursive "$WORK/dist/$NAME" > "$LIST" 2>/dev/null || true
missing=""
for m in $REQUIRED_MODULES; do
  grep -q "'$m'" "$LIST" || missing="$missing $m"
done
for f in $REQUIRED_FILES; do
  grep -q "$f" "$LIST" || missing="$missing $f"
done
if [ -n "$missing" ]; then
  echo "错误：产物缺少以下模块/文件：$missing"
  echo "（常见原因：页面通过 importlib 动态加载，--collect-submodules 未能导入项目包）"
  exit 4
fi
echo "必需模块齐全（$(echo $REQUIRED_MODULES $REQUIRED_FILES | wc -w) 项）"

mkdir -p "$OUT"
cp "$WORK/dist/$NAME" "$OUT/$NAME"
chmod +x "$OUT/$NAME"
{
  echo "版本：$VERSION"
  echo "构建时间：$(date -Iseconds)"
  echo "file：$(file -b "$OUT/$NAME")"
  echo "大小：$(du -h "$OUT/$NAME" | cut -f1)"
  echo "依赖版本："
  $PYTHON -m pip freeze 2>/dev/null | grep -Ei '^(pyside6|shiboken6|pyinstaller|requests)' | sed 's/^/  /'
} > "$OUT/build-info.txt"
file "$OUT/$NAME" | tee "$OUT/file-check.txt"
grep -q "ARM aarch64" "$OUT/file-check.txt" || { echo "错误：产物不是 ARM aarch64"; exit 3; }
echo "== 完成：$OUT/$NAME"
cat "$OUT/build-info.txt"
