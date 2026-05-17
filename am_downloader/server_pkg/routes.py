"""
FastAPI 路由：下载 / 搜索 / 配置 / WebSocket
"""
from __future__ import annotations

import json
import os
import threading
from typing import Optional

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from am_downloader.api.client import AppleMusicClient, get_token
from am_downloader.api.album import get_album_resp
from am_downloader.api.search import search as api_search
from am_downloader.models.config import ConfigSet, load_config, save_config
from am_downloader.server_pkg.schemas import (
    ApiResponse,
    BatchDownloadRequest,
    ConfigResponse,
    ConfigUpdate,
    DownloadRequest,
    DownloadTaskStatus,
    SearchRequest,
    SearchResultItem,
    SearchResults,
    TaskListResponse,
)
from am_downloader.server_pkg.tasks import (
    DownloadTask,
    create_task,
    get_all_tasks,
    get_task,
    remove_task,
)
from am_downloader.utils.url_utils import parse_url, check_url

router = APIRouter(prefix="/api")

# ── 配置缓存 ──
_config: ConfigSet = ConfigSet()
_client: Optional[AppleMusicClient] = None


def get_config() -> ConfigSet:
    global _config
    try:
        _config = load_config()
    except FileNotFoundError:
        _config = ConfigSet()
    return _config


def get_client() -> AppleMusicClient:
    global _client
    cfg = get_config()
    if _client is None:
        _client = AppleMusicClient(language=cfg.language)
        try:
            _client.token = get_token()
        except Exception:
            if cfg.authorization_token and cfg.authorization_token != "your-authorization-token":
                _client.token = cfg.authorization_token.replace("Bearer ", "")
    return _client


# ── 配置 API ────────────────────────────────────────

@router.get("/config", response_model=ConfigResponse)
def read_config():
    cfg = get_config()
    return ConfigResponse(
        media_user_token=cfg.media_user_token[:20] + "..." if len(cfg.media_user_token) > 20 else cfg.media_user_token,
        storefront=cfg.storefront,
        language=cfg.language,
        lrc_type=cfg.lrc_type,
        lrc_format=cfg.lrc_format,
        embed_lrc=cfg.embed_lrc,
        embed_cover=cfg.embed_cover,
        cover_size=cfg.cover_size,
        cover_format=cfg.cover_format,
        alac_max=cfg.alac_max,
        atmos_max=cfg.atmos_max,
        aac_type=cfg.aac_type,
        mv_audio_type=cfg.mv_audio_type,
        mv_max=cfg.mv_max,
        convert_after_download=cfg.convert_after_download,
        convert_format=cfg.convert_format,
        convert_keep_original=cfg.convert_keep_original,
        alac_fix=cfg.alac_fix,
        decrypt_m3u8_port=cfg.decrypt_m3u8_port,
        get_m3u8_port=cfg.get_m3u8_port,
        save_folder=cfg.alac_save_folder,
    )


@router.put("/config", response_model=ApiResponse)
def update_config(update: ConfigUpdate):
    cfg = get_config()
    for field, value in update.model_dump(exclude_none=True).items():
        setattr(cfg, field, value)
    save_config(cfg)
    global _client
    _client = None  # 重置客户端以使用新 token
    return ApiResponse(message="Config updated")


# ── 搜索 API ────────────────────────────────────────

@router.post("/search", response_model=SearchResults)
def search_music(req: SearchRequest):
    client = get_client()
    cfg = get_config()
    storefront = cfg.storefront or "us"

    try:
        resp = api_search(client, storefront, req.query, f"{req.search_type}s", req.limit, req.offset)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    items: list[SearchResultItem] = []

    def collect(data_list, item_type: str):
        if not data_list:
            return
        for item in data_list.data:
            attrs = item.attributes
            items.append(SearchResultItem(
                id=item.id,
                name=getattr(attrs, 'name', '') or '',
                artist=getattr(attrs, 'artist_name', '') or '',
                cover_url=getattr(attrs, 'artwork', None) and attrs.artwork.url or '',
                track_count=getattr(attrs, 'track_count', 0),
                release_date=getattr(attrs, 'release_date', '') or '',
                url=getattr(attrs, 'url', '') or '',
                item_type=item_type,
            ))

    if req.search_type == "album":
        collect(resp.results.albums, "album")
        has_more = bool(resp.results.albums.next if resp.results.albums else False)
    elif req.search_type == "song":
        collect(resp.results.songs, "song")
        has_more = bool(resp.results.songs.next if resp.results.songs else False)
    elif req.search_type == "artist":
        collect(resp.results.artists, "artist")
        has_more = bool(resp.results.artists.next if resp.results.artists else False)
    else:
        has_more = False

    return SearchResults(items=items, total=len(items), has_more=has_more)


# ── URL 解析 API ────────────────────────────────────

@router.get("/parse-url", response_model=ApiResponse)
def parse_music_url(url: str):
    """解析 Apple Music URL，返回专辑/歌曲信息"""
    parsed = parse_url(url)
    if not parsed:
        raise HTTPException(status_code=400, detail="Invalid URL")

    client = get_client()
    cfg = get_config()

    try:
        storefront, item_id = check_url(url)
        if parsed.url_type == "album":
            resp = get_album_resp(client, storefront, item_id)
            if resp.data:
                meta = resp.data[0]
                tracks = []
                for td in meta.relationships.tracks.data:
                    tracks.append({
                        "id": td.id,
                        "name": td.attributes.name,
                        "track_number": td.attributes.track_number,
                        "duration": td.attributes.duration_in_millis,
                    })
                return ApiResponse(data={
                    "type": "album",
                    "id": item_id,
                    "storefront": storefront,
                    "title": meta.attributes.name,
                    "artist": meta.attributes.artist_name,
                    "cover_url": meta.attributes.artwork.url if meta.attributes.artwork else "",
                    "track_count": meta.attributes.track_count,
                    "tracks": tracks,
                })
        return ApiResponse(data={"type": parsed.url_type, "id": item_id, "storefront": storefront})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── 下载 API ────────────────────────────────────────

@router.post("/download", response_model=ApiResponse)
def start_download(req: DownloadRequest):
    """开始下载任务"""
    task = create_task(
        url=req.url,
        quality=req.quality,
        select_tracks=req.select_tracks,
        progress_callback=None,
    )
    task.start()
    return ApiResponse(message="Download started", data={"task_id": task.task_id})


@router.post("/download/batch", response_model=ApiResponse)
def start_batch_download(req: BatchDownloadRequest):
    """批量下载"""
    task_ids = []
    for url in req.urls:
        task = create_task(url=url, quality=req.quality)
        task.start()
        task_ids.append(task.task_id)
    return ApiResponse(message=f"{len(task_ids)} tasks started", data={"task_ids": task_ids})


@router.get("/download/tasks", response_model=TaskListResponse)
def list_tasks():
    """获取所有任务状态"""
    tasks = [t.status for t in get_all_tasks()]
    return TaskListResponse(tasks=tasks)


@router.get("/download/tasks/{task_id}", response_model=DownloadTaskStatus)
def get_task_status(task_id: str):
    """获取单个任务状态"""
    task = get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task.status


@router.post("/download/tasks/{task_id}/cancel", response_model=ApiResponse)
def cancel_task(task_id: str):
    """取消下载任务"""
    task = get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    task.cancel()
    return ApiResponse(message="Cancellation requested")


@router.delete("/download/tasks/{task_id}", response_model=ApiResponse)
def delete_task(task_id: str):
    """删除任务记录"""
    remove_task(task_id)
    return ApiResponse(message="Task removed")


# ── 下载文件访问 ─────────────────────────────────────

@router.get("/downloads")
def list_downloads():
    """列出已下载文件"""
    cfg = get_config()
    folders = [cfg.alac_save_folder, cfg.atmos_save_folder, cfg.aac_save_folder, cfg.mv_save_folder]
    files = []
    for folder in folders:
        if not os.path.exists(folder):
            continue
        for root, dirs, filenames in os.walk(folder):
            for fn in filenames:
                if fn.endswith(('.m4a', '.mp4', '.flac', '.mp3')):
                    full_path = os.path.join(root, fn)
                    size = os.path.getsize(full_path)
                    files.append({
                        "name": fn,
                        "path": os.path.relpath(full_path),
                        "size": size,
                        "size_human": f"{size / 1024 / 1024:.1f} MB" if size > 1024 * 1024 else f"{size / 1024:.1f} KB",
                    })
    return ApiResponse(data=files)


@router.get("/downloads/file")
def download_file(path: str):
    """下载文件"""
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path, filename=os.path.basename(path))


# ── 健康检查 ────────────────────────────────────────

@router.get("/health", response_model=ApiResponse)
def health_check():
    cfg = get_config()
    token_ok = bool(cfg.media_user_token and len(cfg.media_user_token) > 10)
    return ApiResponse(data={
        "status": "ok",
        "token_configured": token_ok,
        "storefront": cfg.storefront,
    })
