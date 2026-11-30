# 一键打包（Windows + Docker Desktop）：在项目根目录或任意位置运行
#   powershell -ExecutionPolicy Bypass -File packaging\build.ps1
# 可选参数：-AptMirror ""（不用镜像源） -PipIndex https://pypi.org/simple -BaseImage ubuntu:22.04（可直连 Docker Hub 时） -NoCache
# 产物：dist\rdk-exhibit（aarch64）、dist\file-check.txt、dist\build-info.txt
param(
    [string]$AptMirror = "mirrors.tuna.tsinghua.edu.cn",
    [string]$PipIndex = "https://pypi.tuna.tsinghua.edu.cn/simple",
    [string]$BaseImage = "docker.m.daocloud.io/library/ubuntu:22.04",
    [switch]$NoCache
)
# 注意：docker 把进度输出写到 stderr；Windows PowerShell 5.1 在 Stop 模式下会把它当成异常中断，
# 所以这里用 Continue，并逐步检查 $LASTEXITCODE。
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Image = "rdk-exhibit-builder"

docker info *> $null
if ($LASTEXITCODE -ne 0) { throw "Docker 未运行：请先启动 Docker Desktop" }

Write-Host "== 构建打包镜像（首次通过 QEMU 模拟 arm64，较慢；之后走缓存）"
$buildArgs = @("buildx", "build", "--platform", "linux/arm64", "-f", "packaging/Dockerfile.aarch64", "-t", $Image, "--load",
               "--build-arg", "APT_MIRROR=$AptMirror", "--build-arg", "PIP_INDEX_URL=$PipIndex", "--build-arg", "BASE_IMAGE=$BaseImage")
if ($NoCache) { $buildArgs += "--no-cache" }
& docker @buildArgs . 2>&1 | ForEach-Object { "$_" }
if ($LASTEXITCODE -ne 0) { throw "镜像构建失败" }

Write-Host "== 在容器中运行 PyInstaller"
New-Item -ItemType Directory -Force (Join-Path $Root "dist") | Out-Null
& docker run --rm --platform linux/arm64 -v "${Root}:/src:ro" -v "${Root}\dist:/out" $Image 2>&1 | ForEach-Object { "$_" }
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败" }

Write-Host "== 架构验证"
Get-Content -Encoding UTF8 (Join-Path $Root "dist\file-check.txt")
Get-Content -Encoding UTF8 (Join-Path $Root "dist\build-info.txt")
