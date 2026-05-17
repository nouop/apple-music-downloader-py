# Apple Music Downloader — Windows 构建脚本
# 用法: .\scripts\build_windows.ps1
# 前提: 需在 Windows 上运行，已安装 Python 3.11+

param(
    [string]$OutputDir = "dist\am-dl-windows",
    [string]$Version = "1.0.0",
    [switch]$SkipDownload = $false,
    [switch]$CleanFirst = $false
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host " Apple Music Downloader — Windows Build " -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# ---- 清理 ----
if ($CleanFirst) {
    Write-Host "[1/5] Cleaning previous builds..." -ForegroundColor Yellow
    Remove-Item -Recurse -Force build, dist, __pycache__ -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force am_downloader\__pycache__ -ErrorAction SilentlyContinue
}

# ---- 安装 Python 依赖 ----
Write-Host "[2/5] Installing Python dependencies..." -ForegroundColor Yellow
pip install --upgrade pip
pip install -r requirements-build.txt
pip install -e .

# ---- 下载外部工具 ----
$toolsDir = "$OutputDir\tools"
New-Item -ItemType Directory -Force -Path $toolsDir | Out-Null

if (-not $SkipDownload) {
    Write-Host "[3/5] Downloading external tools..." -ForegroundColor Yellow

    # --- ffmpeg ---
    $ffmpegUrl = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
    $ffmpegZip = "$env:TEMP\ffmpeg.zip"
    if (-not (Test-Path "$toolsDir\ffmpeg.exe")) {
        Write-Host "  -> Downloading ffmpeg..." -ForegroundColor Gray
        Invoke-WebRequest -Uri $ffmpegUrl -OutFile $ffmpegZip
        Expand-Archive -Path $ffmpegZip -DestinationPath "$env:TEMP\ffmpeg_extract" -Force
        $ffmpegExe = Get-ChildItem -Path "$env:TEMP\ffmpeg_extract" -Recurse -Filter "ffmpeg.exe" | Select-Object -First 1
        Copy-Item $ffmpegExe.FullName "$toolsDir\ffmpeg.exe"
        Write-Host "  -> ffmpeg downloaded" -ForegroundColor Green
    } else {
        Write-Host "  -> ffmpeg already present, skipping" -ForegroundColor Gray
    }

    # --- mp4decrypt (Bento4) ---
    if (-not (Test-Path "$toolsDir\mp4decrypt.exe")) {
        Write-Host "  -> Downloading mp4decrypt..." -ForegroundColor Gray
        # 从 Bento4 官方下载 Windows 二进制
        $bento4Url = "https://www.bento4.com/downloads/Bento4-SDK-1-6-0-640.x86_64-microsoft-win32.zip"
        $bento4Zip = "$env:TEMP\bento4.zip"
        try {
            Invoke-WebRequest -Uri $bento4Url -OutFile $bento4Zip
            Expand-Archive -Path $bento4Zip -DestinationPath "$env:TEMP\bento4_extract" -Force
            $mp4decryptExe = Get-ChildItem -Path "$env:TEMP\bento4_extract" -Recurse -Filter "mp4decrypt.exe" | Select-Object -First 1
            if ($mp4decryptExe) {
                Copy-Item $mp4decryptExe.FullName "$toolsDir\mp4decrypt.exe"
            }
            Write-Host "  -> mp4decrypt downloaded" -ForegroundColor Green
        } catch {
            Write-Host "  -> WARNING: mp4decrypt download failed, please install manually" -ForegroundColor Yellow
        }
    }

    # --- MP4Box (gpac) ---
    if (-not (Test-Path "$toolsDir\MP4Box.exe")) {
        Write-Host "  -> Downloading MP4Box..." -ForegroundColor Gray
        # gpac nightly build
        $gpacUrl = "https://gpac.io/downloads/gpac-nightly-builds/"
        Write-Host "  -> WARNING: MP4Box must be downloaded manually from $gpacUrl" -ForegroundColor Yellow
        Write-Host "     Download the Windows 64-bit build and place MP4Box.exe in $toolsDir" -ForegroundColor Yellow
    }
}

# ---- 构建 Python exe ----
Write-Host "[4/5] Building executable with PyInstaller..." -ForegroundColor Yellow
pyinstaller --clean --noconfirm am_downloader.spec

# ---- 组装最终发行包 ----
Write-Host "[5/5] Assembling final package..." -ForegroundColor Yellow

$releaseDir = $OutputDir
New-Item -ItemType Directory -Force -Path $releaseDir | Out-Null

# 复制 Python 构建产物
Copy-Item -Recurse -Force "dist\am-dl-portable\*" "$releaseDir\" -ErrorAction SilentlyContinue

# 复制配置文件模板
Copy-Item -Force "config.yaml.example" "$releaseDir\config.yaml.example"

# 创建 README
@"
Apple Music Downloader v$Version — Portable Windows Edition
==========================================================

快速开始:
  1. 将 config.yaml.example 复制为 config.yaml
  2. 编辑 config.yaml，填入你的 media-user-token
  3. 确保 tools\ 目录中的外部工具可用（ffmpeg.exe, MP4Box.exe, mp4decrypt.exe）
  4. 运行: am-dl.exe <Apple Music URL>

外部工具:
  - ffmpeg.exe  — 用于动画封面和格式转换
  - MP4Box.exe  — 用于 ALAC/Atmos 封装
  - mp4decrypt.exe — 用于 MV 解密
  - Wrapper 服务 — FairPlay 解密需要单独运行（https://github.com/WorldObservationLog/wrapper）

使用方法:
  am-dl.exe <url>                    下载专辑（默认 ALAC）
  am-dl.exe --atmos <url>            下载 Dolby Atmos
  am-dl.exe --aac <url>              下载 AAC-LC
  am-dl.exe --select <url>           交互式选择音轨
  am-dl.exe --all-album <url>        下载艺术家全部专辑
  am-dl.exe --search album "关键词"   交互搜索
"@ | Out-File -FilePath "$releaseDir\README.txt" -Encoding UTF8

Write-Host ""
Write-Host "========================================" -ForegroundColor Green
Write-Host " Build Complete! " -ForegroundColor Green
Write-Host " Output: $releaseDir" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Green
