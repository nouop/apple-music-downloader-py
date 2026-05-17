"""
FastAPI 后端：请求/响应 Pydantic 模型
"""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


# ── 配置 ────────────────────────────────────────────

class ConfigUpdate(BaseModel):
    media_user_token: Optional[str] = None
    storefront: Optional[str] = None
    language: Optional[str] = None
    lrc_type: Optional[str] = None
    lrc_format: Optional[str] = None
    embed_lrc: Optional[bool] = None
    save_lrc_file: Optional[bool] = None
    embed_cover: Optional[bool] = None
    cover_size: Optional[str] = None
    cover_format: Optional[str] = None
    alac_max: Optional[int] = None
    atmos_max: Optional[int] = None
    aac_type: Optional[str] = None
    mv_audio_type: Optional[str] = None
    mv_max: Optional[int] = None
    convert_after_download: Optional[bool] = None
    convert_format: Optional[str] = None
    convert_keep_original: Optional[bool] = None
    alac_fix: Optional[bool] = None
    decrypt_m3u8_port: Optional[str] = None
    get_m3u8_port: Optional[str] = None
    save_folder: Optional[str] = None


class ConfigResponse(BaseModel):
    media_user_token: str = ""
    storefront: str = "us"
    language: str = ""
    lrc_type: str = "lyrics"
    lrc_format: str = "lrc"
    embed_lrc: bool = True
    embed_cover: bool = True
    cover_size: str = "5000x5000"
    cover_format: str = "jpg"
    alac_max: int = 192000
    atmos_max: int = 2768
    aac_type: str = "aac-lc"
    mv_audio_type: str = "atmos"
    mv_max: int = 2160
    convert_after_download: bool = False
    convert_format: str = "flac"
    convert_keep_original: bool = False
    alac_fix: bool = False
    decrypt_m3u8_port: str = "127.0.0.1:10020"
    get_m3u8_port: str = "127.0.0.1:20020"
    save_folder: str = "AM-DL downloads"


# ── 下载请求 ─────────────────────────────────────────

class DownloadRequest(BaseModel):
    url: str = Field(..., description="Apple Music URL")
    quality: str = Field(default="lossless", description="lossless | atmos | aac")
    select_tracks: Optional[list[int]] = Field(default=None, description="要下载的音轨号（1-based），默认全部")


class BatchDownloadRequest(BaseModel):
    urls: list[str] = Field(..., description="多个 Apple Music URL")
    quality: str = Field(default="lossless")


# ── 搜索 ────────────────────────────────────────────

class SearchRequest(BaseModel):
    query: str = Field(..., description="搜索关键词")
    search_type: str = Field(default="album", description="album | song | artist")
    limit: int = Field(default=20, ge=1, le=50)
    offset: int = Field(default=0, ge=0)


class SearchResultItem(BaseModel):
    id: str
    name: str
    artist: str = ""
    cover_url: str = ""
    track_count: int = 0
    release_date: str = ""
    url: str = ""
    item_type: str = ""


class SearchResults(BaseModel):
    items: list[SearchResultItem]
    total: int = 0
    has_more: bool = False


# ── 任务状态 / 进度 ─────────────────────────────────

class TrackProgress(BaseModel):
    track_id: str = ""
    track_name: str = ""
    track_num: int = 0
    track_total: int = 0
    status: str = "pending"  # pending | downloading | processing | done | error | skipped
    progress: float = 0.0
    speed: str = ""
    error: str = ""


class DownloadTaskStatus(BaseModel):
    task_id: str
    url: str
    title: str = ""
    artist: str = ""
    cover_url: str = ""
    quality: str = "lossless"
    status: str = "pending"  # pending | fetching | downloading | processing | done | error
    tracks: list[TrackProgress] = []
    total_tracks: int = 0
    completed_tracks: int = 0
    error_tracks: int = 0
    created_at: str = ""
    download_path: str = ""


class TaskListResponse(BaseModel):
    tasks: list[DownloadTaskStatus]


# ── 通用 API 响应 ───────────────────────────────────

class ApiResponse(BaseModel):
    success: bool = True
    message: str = ""
    data: Any = None
