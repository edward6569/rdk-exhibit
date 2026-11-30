#!/bin/sh
# 一键打包（Linux / WSL / macOS 主机，或原生 aarch64 Ubuntu 22.04）：
#   sh packaging/build.sh            Docker + QEMU 构建 aarch64 可执行文件（主方案）
#   sh packaging/build.sh --native   在 aarch64 Ubuntu 22.04 上直接打包（需已 pip 安装 requirements 与 pyinstaller）
# 产物：dist/rdk-exhibit、dist/file-check.txt、dist/build-info.txt
set -eu
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
IMAGE=rdk-exhibit-builder

if [ "${1:-}" = "--native" ]; then
  SRC="$ROOT" OUT="$ROOT/dist" PYTHON="${PYTHON:-python3}" sh packaging/container_build.sh
  exit $?
fi

command -v docker >/dev/null || { echo "未找到 docker"; exit 1; }
docker info >/dev/null 2>&1 || { echo "Docker 未运行"; exit 1; }
if [ "$(uname -m)" != "aarch64" ] && [ ! -e /proc/sys/fs/binfmt_misc/qemu-aarch64 ] && [ "$(uname -s)" = "Linux" ]; then
  echo "== 安装 QEMU arm64 模拟（binfmt）"
  docker run --privileged --rm tonistiigi/binfmt --install arm64
fi

echo "== 构建打包镜像（首次较慢，之后走缓存）"
docker buildx build --platform linux/arm64 -f packaging/Dockerfile.aarch64 -t "$IMAGE" --load \
  ${APT_MIRROR+--build-arg APT_MIRROR="$APT_MIRROR"} ${PIP_INDEX_URL+--build-arg PIP_INDEX_URL="$PIP_INDEX_URL"} ${BASE_IMAGE+--build-arg BASE_IMAGE="$BASE_IMAGE"} .

echo "== 在容器中运行 PyInstaller"
mkdir -p dist
docker run --rm --platform linux/arm64 -v "$ROOT:/src:ro" -v "$ROOT/dist:/out" "$IMAGE"

echo "== 架构验证"
cat dist/file-check.txt
