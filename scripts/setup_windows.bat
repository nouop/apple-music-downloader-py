@echo off
chcp 65001 >nul
title Apple Music Downloader — 一键安装

echo ========================================
echo  Apple Music Downloader — 一键安装脚本
echo ========================================
echo.

:: 检查管理员权限
net session >nul 2>&1
if %errorLevel% neq 0 (
    echo [警告] 建议以管理员身份运行此脚本
    echo 右键此文件 → "以管理员身份运行"
    echo.
)

:: 检查 Python
echo [1/5] 检查 Python 环境...
python --version >nul 2>&1
if %errorLevel% neq 0 (
    echo [错误] 未找到 Python!
    echo 请先安装 Python 3.11+ ：https://www.python.org/downloads/
    echo 安装时勾选 "Add Python to PATH"
    pause
    exit /b 1
)
python --version
echo.

:: 安装项目依赖
echo [2/5] 安装 Python 依赖...
pip install --upgrade pip
pip install -e .
if %errorLevel% neq 0 (
    echo [错误] 依赖安装失败
    pause
    exit /b 1
)
echo.

:: 创建工具目录
echo [3/5] 准备外部工具目录...
if not exist "tools" mkdir tools
echo.

:: 下载 ffmpeg
echo [4/5] 下载外部工具...
echo.
echo --- ffmpeg ---
if not exist "tools\ffmpeg.exe" (
    echo 正在下载 ffmpeg...
    powershell -Command "& {Invoke-WebRequest -Uri 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile '%TEMP%\ffmpeg.zip'; Expand-Archive -Path '%TEMP%\ffmpeg.zip' -DestinationPath '%TEMP%\ffmpeg_ext' -Force; $exe = Get-ChildItem -Path '%TEMP%\ffmpeg_ext' -Recurse -Filter 'ffmpeg.exe' | Select-Object -First 1; Copy-Item $exe.FullName 'tools\ffmpeg.exe'}"
    if exist "tools\ffmpeg.exe" (
        echo ffmpeg 下载完成
    ) else (
        echo [警告] ffmpeg 下载失败，请手动下载放在 tools\ 目录
    )
) else (
    echo ffmpeg 已存在，跳过
)

echo.
echo --- mp4decrypt ---
if not exist "tools\mp4decrypt.exe" (
    echo mp4decrypt 需要手动下载
    echo 从 https://www.bento4.com/downloads/ 下载 Bento4 SDK
    echo 解压后将 mp4decrypt.exe 复制到 tools\ 目录
) else (
    echo mp4decrypt 已存在，跳过
)

echo.
echo --- MP4Box ---
if not exist "tools\MP4Box.exe" (
    echo MP4Box 需要手动下载
    echo 从 https://gpac.io/downloads/gpac-nightly-builds/ 下载
    echo 将 MP4Box.exe 复制到 tools\ 目录
) else (
    echo MP4Box 已存在，跳过
)

echo.
echo --- Wrapper 服务 ---
echo Wrapper 服务需要单独安装（FairPlay 解密）
echo 项目地址: https://github.com/WorldObservationLog/wrapper
echo 仅下载 ALAC/Atmos 时才需要此服务
echo.

:: 配置
echo [5/5] 配置...
if not exist "config.yaml" (
    if exist "config.yaml.example" (
        copy config.yaml.example config.yaml
        echo 已创建 config.yaml，请编辑填入你的 media-user-token
    ) else (
        echo [警告] 未找到 config.yaml.example
    )
) else (
    echo config.yaml 已存在
)

echo.
echo ========================================
echo  安装完成!
echo ========================================
echo.
echo 后续步骤:
echo   1. 编辑 config.yaml → 填入 media-user-token
echo      (浏览器打开 music.apple.com → F12 → Application → Cookies → media-user-token)
echo   2. 确保 tools\ 目录中有: ffmpeg.exe, MP4Box.exe, mp4decrypt.exe
echo   3. 如需要 ALAC/Atmos 下载，先启动 Wrapper 服务
echo   4. 运行:
echo      poetry run am-dl --help
echo      poetry run am-dl https://music.apple.com/us/album/xxxxx
echo.
echo   如果遇到问题，请查看 AGENTS.md 或 README.md
echo.

pause
