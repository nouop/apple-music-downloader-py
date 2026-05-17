"""
Apple Music Downloader — FastAPI Web Server

启动:
    python -m am_downloader.server
    uvicorn am_downloader.server:app --host 0.0.0.0 --port 8000 --reload
"""
from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from am_downloader.server_pkg.routes import router as api_router
from am_downloader.server_pkg.tasks import get_all_tasks


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期"""
    # 启动时
    os.makedirs("AM-DL downloads", exist_ok=True)
    os.makedirs("AM-DL-Atmos downloads", exist_ok=True)
    os.makedirs("AM-DL-AAC downloads", exist_ok=True)
    os.makedirs("AM-DL-MV downloads", exist_ok=True)
    poller_task = asyncio.create_task(progress_poller())
    yield
    # 关闭时
    poller_task.cancel()
    try:
        await poller_task
    except asyncio.CancelledError:
        pass


app = FastAPI(
    title="Apple Music Downloader",
    description="Download Apple Music albums in ALAC / Dolby Atmos / AAC quality with a web UI",
    version="2.0.0",
    lifespan=lifespan,
)

# CORS — 允许前端开发服务器
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API 路由
app.include_router(api_router)

# 前端静态文件 — 从 am_downloader/server.py 向上到项目根，再进入 frontend/
FRONTEND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend")
if os.path.exists(FRONTEND_DIR):
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/", response_class=HTMLResponse)
def index():
    """前端入口页面"""
    index_path = os.path.join(FRONTEND_DIR, "index.html")
    if os.path.exists(index_path):
        with open(index_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    # 如果没有前端，返回简单的 API 文档页
    return HTMLResponse(content="""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <title>Apple Music Downloader</title>
        <style>
            body { font-family: -apple-system, sans-serif; max-width: 800px; margin: 50px auto; padding: 20px; background:#000;color:#fff; }
            h1 { color: #fff; }
            a { color: #007aff; }
        </style>
    </head>
    <body>
        <h1>🎵 Apple Music Downloader API</h1>
        <p>Server is running. Frontend not found at: """ + FRONTEND_DIR + """</p>
        <p><a href="/docs">📖 API Documentation (Swagger)</a></p>
        <p><a href="/redoc">📖 API Documentation (ReDoc)</a></p>
    </body>
    </html>
    """)


# ── WebSocket ────────────────────────────────────────

# 存储已连接的 WebSocket 客户端
_ws_clients: set[WebSocket] = set()


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    _ws_clients.add(websocket)
    try:
        while True:
            # 接收客户端消息（心跳 / 订阅任务）
            data = await websocket.receive_text()
            msg = json.loads(data)

            if msg.get("type") == "subscribe":
                task_id = msg.get("task_id", "")
                await websocket.send_json({"type": "subscribed", "task_id": task_id})

            elif msg.get("type") == "ping":
                await websocket.send_json({"type": "pong"})

    except WebSocketDisconnect:
        _ws_clients.discard(websocket)
    except Exception:
        _ws_clients.discard(websocket)


async def broadcast_progress(task_status):
    """向所有 WebSocket 客户端推送进度更新"""
    disconnected = set()
    for ws in _ws_clients:
        try:
            await ws.send_json({
                "type": "task_update",
                "data": task_status.model_dump(),
            })
        except Exception:
            disconnected.add(ws)
    _ws_clients -= disconnected


# ── 后台轮询 ─────────────────────────────────────────

async def progress_poller():
    """定期检查任务状态并广播"""
    while True:
        await asyncio.sleep(1)
        for task in get_all_tasks():
            if task.status.status in ("downloading", "processing"):
                try:
                    await broadcast_progress(task.status)
                except Exception:
                    pass


# Progress poller 已在 lifespan 中启动，无需单独的 on_event

# ── 直接运行入口 ─────────────────────────────────────

def main():
    """CLI 入口: am-dl-web"""
    import click as _click

    @_click.command()
    @_click.option("--host", default="0.0.0.0", help="Bind host")
    @_click.option("--port", default=8000, help="Bind port")
    @_click.option("--reload", is_flag=True, help="Enable auto-reload")
    def run(host, port, reload):
        """Start Apple Music Downloader Web Server"""
        import uvicorn
        print(f"Starting Apple Music Downloader Web Server at http://{host}:{port}")
        uvicorn.run("am_downloader.server:app", host=host, port=port, reload=reload)

    run()


if __name__ == "__main__":
    main()
