# AGENTS.md — Apple Music Downloader (Python)

## Build & Run

### 方式一：venv + pip（原生 Python，无需 Poetry）

```bash
# 创建虚拟环境
python3 -m venv venv
source venv/bin/activate   # macOS/Linux
# venv\Scripts\activate    # Windows

# 安装依赖
pip install -r requirements.txt

# 运行 Web Server
python -m am_downloader.server --host 0.0.0.0 --port 8000
# 或（安装后可用）
am-dl-web --host 0.0.0.0 --port 8000
# 打开浏览器 http://localhost:8000

# 运行 CLI 模式
am-dl [options] <url>
python -m am_downloader [options] <url>

# 安装开发依赖（可选）
pip install -r requirements-dev.txt

# Tests / Lint / Type check
pytest tests/ -v
ruff check am_downloader/
mypy am_downloader/
```

### 方式二：Poetry

```bash
poetry install

# Web Server
poetry run am-dl-web --host 0.0.0.0 --port 8000

# CLI
poetry run am-dl [options] <url>

# Tests / Lint / Type check
poetry run pytest tests/ -v
poetry run ruff check am_downloader/
poetry run mypy am_downloader/
```

## Architecture

```
am_downloader/cli.py           — CLI entry (click), URL routing, download orchestration
am_downloader/server.py         — FastAPI web server entry (new)
am_downloader/server_pkg/
  ├── __init__.py               — Package marker
  ├── schemas.py                — Pydantic request/response schemas
  ├── routes.py                 — FastAPI REST routes (download, search, config)
  └── tasks.py                  — Background task manager, progress callbacks
  ├── api/                     — Apple Music API HTTP clients
  │   ├── client.py            — Shared HTTP client + token auto-fetch
  │   ├── album.py, song.py, playlist.py, station.py, artist.py, music_video.py, search.py
  ├── models/
  │   ├── config.py            — ConfigSet (pydantic, YAML load/save)
  │   ├── api_models.py        — API response models (pydantic, camelCase→snake_case mapping)
  │   └── track.py             — Track task dataclass
  ├── download/
  │   ├── m3u8_downloader.py   — HLS stream download + FairPlay (via external wrapper)
  │   ├── aac_downloader.py    — AAC-LC download (WebPlayback + Widevine CDM)
  │   └── mv_downloader.py     — MV download (video+audio merge)
  ├── cdm/
  │   ├── cdm.py               — Pure Python Widevine CDM (RSA/AES/CMAC/protobuf)
  │   ├── pssh.py              — PSSH builder
  │   ├── key_manager.py       — License request → key extraction
  │   └── constants.py         — Widevine protocol constants
  ├── lyrics/lyrics.py         — TTML → LRC, CJK detection
  ├── alacfix/alacfix.py       — ALAC bitstream repair (TYPE_END patch)
  └── utils/
      ├── url_utils.py         — URL regex parsing
      ├── file_utils.py        — File helpers
      └── mp4_utils.py         — MP4Box/mp4decrypt/ffmpeg wrappers
frontend/index.html             — Vue.js SPA (served directly, no build step)
```

## Key Conventions

- **pydantic models** use `populate_by_name = True` — field names are snake_case but accept camelCase JSON keys via `alias`
- **Config YAML mapping** — `load_config()` converts kebab-case keys (e.g. `media-user-token`) to snake_case before passing to `ConfigSet`. YAML keys use hyphens; Python identifiers use underscores.
- **CLI flags** are stored in a module-level `_flags: dict[str, bool]` dict, set by `main()` via `_set_flags()` and read by `_flag()`. This is global mutable state shared across modules.
- **No async** — the entire codebase is synchronous (httpx sync client). Keep it this way.
- **External tools** (MP4Box, mp4decrypt, ffmpeg) are called via `subprocess.run(..., check=True)`. Use `shutil.which()` via `find_executable()` in `utils/mp4_utils.py` to check availability.
- **CDM is pure Python** — no native library bindings. Uses `cryptography` library for RSA/AES. Contains embedded default private key and client ID — do not commit real keys.
- **Protobuf encoding is manual** — hand-coded varint/length-delimited wire format in `cdm/cdm.py` and `cdm/pssh.py`. No `.proto` compile step. Edge cases in binary encoding are easy to miss.

## Error Handling & Output

- **No `logging` module** — all output goes through `rich.Console().print()` (colored user-facing messages) or `print()` (tool subprocess errors). Do not introduce `logging`.
- **Error strategy**: Network calls use `resp.raise_for_status()`. CLI-level loops use broad `except Exception:` with `console.print()` to keep batch jobs running. Critical failures (missing token, missing config) raise `RuntimeError` or `FileNotFoundError` and `sys.exit(1)`.
- **External tool wrappers** (`mp4box_add_tags`, `mp4decrypt_decrypt`, `ffmpeg_*`) return `bool` and print errors on failure — they do not raise.

## Import Conventions

- **Order**: stdlib → third-party → local (`from am_downloader...`). No isort config but roughly followed.
- **Circular imports**: Use local imports inside functions where needed (e.g., `Track.get_album_data()` imports `api.album` locally).
- **Always use absolute imports** from `am_downloader`, not relative.

## State Management

- Module-level mutable state in `cli.py`: `config` (ConfigSet), `counter`, `ok_dict`, `added_tracks` persist across the download loop and are used for JSON output and statistics.
- **Token auto-fetch** (`api/client.py:get_token()`) scrapes `music.apple.com` page JS to extract a JWT. This is fragile and depends on Apple's page structure. Falls back to `config.authorization_token` if scraping fails.

## Testing Conventions

- **Tests are minimal** — focus on config loading, URL regex parsing, and lyrics (TTML→LRC) conversion. Download tests need external services (wrapper, MP4Box, mp4decrypt).
- **Style**: Assertive unit tests with `pytest`. Use `tempfile` for config tests. No network calls in tests.
- **Mock tools available**: `pytest-httpx` and `pytest-mock` are in dev dependencies but rarely used.

## Code Style

- **Line length**: 120 (ruff config)
- **Type annotations**: Used on most functions and classes, but `mypy` is configured with `strict = false` and `ignore_missing_imports = true`. Annotations are guidance, not enforced.
- **Docstrings**: Mixed Chinese/English, brief function-level. No strict Sphinx/Google style.
- **Naming**: `snake_case` for functions/variables/modules, `PascalCase` for classes. Private helpers use leading underscore.

## External Dependencies (must be installed separately)

| Tool | Required For |
|------|-------------|
| **MP4Box** (gpac) | ALAC/Atmos muxing |
| **mp4decrypt** (Bento4) | MV decryption |
| **ffmpeg** | Animated artwork, format conversion |
| **[wrapper](https://github.com/WorldObservationLog/wrapper)** | FairPlay decryption (must be running separately) |
| **agent.js / agent-arm64.js** | Frida scripts used by wrapper (not by this Python code) |

### FairPlay Wrapper Protocol

The `m3u8_downloader` communicates with the external wrapper via raw TCP socket on `config.decrypt_m3u8_port`:
1. Send 4-byte big-endian length prefix + data (adam_id + encrypted segment bytes)
2. Read response: 4-byte big-endian length + decrypted data
3. Errors are detected by checking if response starts with `b"Error: "`

This custom binary protocol is implemented directly in `download/m3u8_downloader.py` — no protobuf or HTTP involved.

## Configuration

- `config.yaml.example` → copy to `config.yaml`
- Keys use hyphens in YAML (e.g. `media-user-token`), converted to underscores in Python
- Auth tokens are required for lyrics, AAC-LC, MV, and station downloads

## Windows Build & Packaging

Build scripts live in `scripts/`. PyInstaller spec is at `am_downloader.spec`.

| File | Purpose |
|------|---------|
| `am_downloader.spec` | PyInstaller spec — two EXE targets (am-dl + alacfix) |
| `requirements-build.txt` | Build-only deps (pyinstaller) — kept separate from pyproject.toml to keep CI fast |
| `scripts/build_windows.ps1` | PowerShell build script — downloads tools, builds EXE, assembles portable package |
| `scripts/am-dl-setup.iss` | Inno Setup installer script — creates setup.exe |
| `scripts/setup_windows.bat` | One-click user setup — installs deps, downloads tools, creates config |
| `.github/workflows/build-windows.yml` | CI/CD — auto-build on tag push |

**Build locally on Windows:**
```powershell
.\scripts\build_windows.ps1
# Output: dist\am-dl-windows\
```

**Create installer:**
```bash
# First build, then:
iscc scripts\am-dl-setup.iss
# Output: dist\am-dl-setup-1.0.0.exe
```

**CI/CD:** Push a `v*` tag to trigger automatic Windows build + GitHub Release draft.
