# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec — 将 Apple Music Downloader 打包为 Windows .exe

在 Windows 上运行:
    pyinstaller am_downloader.spec

生成产物:
    dist/am-dl.exe        — 主下载工具
    dist/alacfix.exe       — ALAC 修复工具
"""

# 收集所有隐藏导入（PyInstaller 无法自动检测的包）
hidden_imports = [
    # pydantic 内部模块
    "pydantic.deprecated.decorator",
    "pydantic._internal._config",
    "pydantic._internal._fields",
    "pydantic._internal._generate_schema",
    "pydantic._internal._model_construction",
    "pydantic._internal._std_types_schema",
    # cryptography
    "cryptography.hazmat.primitives.ciphers",
    "cryptography.hazmat.primitives.hashes",
    "cryptography.hazmat.primitives.asymmetric",
    "cryptography.hazmat.backends.openssl",
    # lxml
    "lxml.etree",
    "lxml._elementpath",
    # mutagen
    "mutagen.mp4",
    "mutagen.id3",
    # rich
    "rich.console",
    "rich.progress",
    "rich.table",
    "rich.panel",
    "rich.text",
    # questionary / prompt_toolkit
    "questionary",
    "prompt_toolkit",
    # protobuf
    "google.protobuf",
    # pyyaml
    "yaml",
    # httpx
    "httpx._config",
]

# 额外数据文件（config.yaml.example → 可复制为 config.yaml）
datas = [
    ("config.yaml.example", "."),
]

# -------- am-dl.exe --------
a = Analysis(
    ["am_downloader/cli.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "numpy",
        "pandas",
        "PIL",
        "scipy",
        "IPython",
        "jupyter",
        "notebook",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

exe_amdl = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="am-dl",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
    version_info=None,
)

# -------- alacfix.exe --------
b = Analysis(
    ["cmd/alacfix.py"],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz_b = PYZ(b.pure, b.zipped_data)

exe_alacfix = EXE(
    pyz_b,
    b.scripts,
    b.binaries,
    b.datas,
    [],
    name="alacfix",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
    version_info=None,
)

# 收集所有产物到单个目录
coll = COLLECT(
    exe_amdl,
    exe_alacfix,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="am-dl-portable",
)
