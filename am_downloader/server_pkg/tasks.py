"""
后台下载任务管理器

将原有 CLI 的全局状态迁移到每个任务的独立上下文中，
通过回调支持 WebSocket 实时推送进度。
"""
from __future__ import annotations

import asyncio
import os
import re
import threading
import time
import uuid
from typing import Any, Callable, Optional

from am_downloader.api.album import get_album_resp, get_album_resp_by_href
from am_downloader.api.artist import get_artist_name, get_artist_relationships
from am_downloader.api.client import AppleMusicClient, get_token
from am_downloader.api.music_video import get_music_video_resp
from am_downloader.api.playlist import get_playlist_resp
from am_downloader.api.search import search
from am_downloader.api.song import get_song_resp
from am_downloader.api.station import get_station_assets_url_and_server_url
from am_downloader.download.aac_downloader import download_aac_lc, download_radio_stream, ext_mv_data
from am_downloader.download.m3u8_downloader import run as m3u8_run
from am_downloader.download.m3u8_downloader import _extract_media_from_m3u8
from am_downloader.download.mv_downloader import download_mv
from am_downloader.lyrics.lyrics import get_lyrics
from am_downloader.models.config import ConfigSet, limit_string, load_config
from am_downloader.models.track import Track
from am_downloader.server_pkg.schemas import DownloadTaskStatus, TrackProgress
from am_downloader.utils.file_utils import contains, file_exists
from am_downloader.utils.mp4_utils import find_executable, mp4box_add_tags
from am_downloader.utils.url_utils import (
    check_url,
    check_url_artist,
    check_url_mv,
    check_url_playlist,
    check_url_song,
    check_url_station,
    parse_url,
    sanitize_filename,
)

_forbidden_re = re.compile(r'[/\\<>:"|?*]')


def _sanitize(name: str) -> str:
    return _forbidden_re.sub("_", name)


# ── 辅助：从 RelationshipData 安全提取属性 ─────────

def _get_attr(td, key: str, default=""):
    """RelationshipData.attributes 是 dict，兼容 dict 和 object 两种访问方式"""
    attrs = td.attributes
    if isinstance(attrs, dict):
        return attrs.get(key, default)
    return getattr(attrs, key, default) if attrs else default


def _get_extended_hls(td) -> str:
    """提取 extendedAssetUrls.enhancedHls，兼容 dict/object"""
    attrs = td.attributes
    if isinstance(attrs, dict):
        urls = attrs.get('extendedAssetUrls', {}) or {}
        return urls.get('enhancedHls', '') if isinstance(urls, dict) else ''
    try:
        return attrs.extended_asset_urls.enhanced_hls
    except Exception:
        return ''


# ── 进度回调类型 ────────────────────────────────────

ProgressCallback = Callable[[DownloadTaskStatus], None]


class DownloadTask:
    """单个下载任务（线程隔离）"""

    def __init__(
        self,
        task_id: str,
        url: str,
        quality: str = "lossless",
        select_tracks: Optional[list[int]] = None,
        progress_callback: Optional[ProgressCallback] = None,
    ):
        self.task_id = task_id
        self.url = url
        self.quality = quality  # lossless | atmos | aac
        self.select_tracks = select_tracks
        self._progress_callback = progress_callback

        # ── 任务状态 ──
        self.status = DownloadTaskStatus(task_id=task_id, url=url, quality=quality)
        self.status.created_at = time.strftime("%Y-%m-%d %H:%M:%S")

        # ── 内部状态 ──
        self._config: ConfigSet = ConfigSet()
        self._client: Optional[AppleMusicClient] = None
        self._track_order: list[int] = []  # 成功下载的音轨号
        self._thread: Optional[threading.Thread] = None
        self._cancelled = False

    # ── 公共接口 ──

    def start(self):
        """在新线程中启动下载"""
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def cancel(self):
        """取消下载"""
        self._cancelled = True

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # ── 进度回调 ──

    def _notify(self):
        if self._progress_callback:
            try:
                self._progress_callback(self.status)
            except Exception:
                pass

    def _set_status(self, status: str):
        self.status.status = status
        self._notify()

    def _add_track(self, track_num: int, track_name: str, track_id: str, total: int):
        tp = TrackProgress(
            track_id=track_id,
            track_name=track_name,
            track_num=track_num,
            track_total=total,
            status="pending",
        )
        self.status.tracks.append(tp)
        self.status.total_tracks = total

    def _update_track(self, idx: int, **kwargs):
        if 0 <= idx < len(self.status.tracks):
            tp = self.status.tracks[idx]
            for k, v in kwargs.items():
                setattr(tp, k, v)
        self._notify()

    def _track_done(self, idx: int, success: bool = True, error: str = ""):
        if 0 <= idx < len(self.status.tracks):
            tp = self.status.tracks[idx]
            tp.status = "done" if success else "error"
            tp.progress = 100.0 if success else tp.progress
            tp.error = error
        if success:
            self.status.completed_tracks += 1
        else:
            self.status.error_tracks += 1
        self._notify()

    # ── 下载逻辑 ──

    def _run(self):
        """下载主流程（在线程中执行）"""
        try:
            # 1. 加载配置
            self._set_status("preparing")
            try:
                self._config = load_config()
            except FileNotFoundError:
                self._config = ConfigSet()

            # 2. 初始化客户端
            self._client = AppleMusicClient(language=self._config.language)
            try:
                token = get_token()
                self._client.token = token
            except Exception:
                if self._config.authorization_token and self._config.authorization_token != "your-authorization-token":
                    self._client.token = self._config.authorization_token.replace("Bearer ", "")
                else:
                    raise RuntimeError("Failed to get token")

            # 3. 解析 URL
            parsed = parse_url(self.url)
            if not parsed:
                raise RuntimeError(f"Invalid URL: {self.url}")

            # 4. 根据 URL 类型分发
            self._set_status("fetching")
            url_type = parsed.url_type
            storefront = parsed.storefront

            if url_type == "album":
                self._download_album(parsed.item_id, storefront)
            elif url_type == "playlist":
                self._download_playlist(parsed.item_id, storefront)
            elif url_type == "song":
                self._download_song(parsed.item_id, storefront)
            elif url_type == "artist":
                self._download_artist(parsed.item_id, storefront)
            elif url_type == "music-video":
                self._download_mv(parsed.item_id, storefront, None)
            elif url_type == "station":
                self._download_station(parsed.item_id, storefront)
            else:
                raise RuntimeError(f"Unsupported URL type: {url_type}")

            # 完成后根据实际结果设置最终状态
            total = self.status.total_tracks
            ok = self.status.completed_tracks
            err = self.status.error_tracks
            if err > 0 and ok == 0:
                self.status.status = "error"
            elif err > 0:
                self.status.status = "done"  # 部分成功
            else:
                self.status.status = "done"

        except Exception as e:
            self.status.status = "error"
            self._notify()
            raise

    # ── 专辑下载 ──

    def _download_album(self, album_id: str, storefront: str):
        resp = get_album_resp(self._client, storefront, album_id)
        if not resp.data:
            raise RuntimeError("Empty album response")

        meta = resp.data[0]
        self.status.title = meta.attributes.name or ""
        self.status.artist = meta.attributes.artist_name or ""
        if meta.attributes.artwork:
            self.status.cover_url = meta.attributes.artwork.url or ""

        codec = "ATMOS" if self.quality == "atmos" else ("AAC" if self.quality == "aac" else "ALAC")

        tracks_data = meta.relationships.tracks.data

        save_dir = self._make_album_dir(meta, album_id, codec)

        # 注册音轨
        for i, td in enumerate(tracks_data):
            self._add_track(i + 1, _get_attr(td, 'name'), td.id, len(tracks_data))

        self._set_status("downloading")

        for i, td in enumerate(tracks_data):
            if self._cancelled:
                return

            if self.select_tracks and (i + 1) not in self.select_tracks:
                self._track_done(i, success=False, error="Not selected")
                continue

            try:
                self._update_track(i, status="downloading", progress=0)
                enh_hls = _get_extended_hls(td)
                self._download_single_track(
                    track=Track(
                        id=td.id, type=td.type, name=_get_attr(td, 'name'),
                        storefront=storefront, language=self._config.language,
                        save_dir=save_dir, codec=codec,
                        task_num=i + 1, task_total=len(tracks_data),
                        m3u8=enh_hls,
                        web_m3u8=enh_hls,
                        resp=td, pre_type="albums", pre_id=album_id,
                    ),
                    track_idx=i,
                )
                self._track_done(i, success=True)
            except Exception as e:
                self._track_done(i, success=False, error=str(e))

    # ── 播放列表下载 ──

    def _download_playlist(self, playlist_id: str, storefront: str):
        resp = get_playlist_resp(self._client, storefront, playlist_id)
        if not resp.data:
            raise RuntimeError("Empty playlist response")

        meta = resp.data[0]
        self.status.title = meta.attributes.name or ""
        self.status.artist = meta.attributes.curator_name or "Apple Music"
        if meta.attributes.artwork:
            self.status.cover_url = meta.attributes.artwork.url or ""

        codec = "ATMOS" if self.quality == "atmos" else ("AAC" if self.quality == "aac" else "ALAC")
        tracks_data = meta.relationships.tracks.data

        save_dir = os.path.join(
            self._config.aac_save_folder if self.quality == "aac" else self._config.alac_save_folder,
            _sanitize(limit_string(meta.attributes.name or playlist_id, self._config.limit_max)),
        )
        os.makedirs(save_dir, exist_ok=True)

        for i, td in enumerate(tracks_data):
            self._add_track(i + 1, _get_attr(td, 'name'), td.id, len(tracks_data))

        self._set_status("downloading")

        for i, td in enumerate(tracks_data):
            if self._cancelled:
                return
            if self.select_tracks and (i + 1) not in self.select_tracks:
                self._track_done(i, success=False, error="Not selected")
                continue
            try:
                self._update_track(i, status="downloading", progress=0)
                enh_hls = _get_extended_hls(td)
                self._download_single_track(
                    track=Track(
                        id=td.id, type=td.type, name=_get_attr(td, 'name'),
                        storefront=storefront, language=self._config.language,
                        save_dir=save_dir, codec=codec,
                        task_num=i + 1, task_total=len(tracks_data),
                        m3u8=enh_hls,
                        web_m3u8=enh_hls,
                        resp=td, pre_type="playlists", pre_id=playlist_id,
                    ),
                    track_idx=i,
                )
                self._track_done(i, success=True)
            except Exception as e:
                self._track_done(i, success=False, error=str(e))

        self.status.download_path = save_dir

    # ── 单曲下载 ──

    def _download_song(self, song_id: str, storefront: str):
        resp = get_song_resp(self._client, storefront, song_id)
        if not resp.data:
            raise RuntimeError("No song data")

        sd = resp.data[0]
        self.status.title = sd.attributes.name or ""
        self.status.artist = sd.attributes.artist_name or ""

        codec = "ATMOS" if self.quality == "atmos" else ("AAC" if self.quality == "aac" else "ALAC")
        save_dir = os.path.join(self._config.alac_save_folder, "Singles")
        os.makedirs(save_dir, exist_ok=True)

        self._add_track(1, sd.attributes.name or "", sd.id, 1)
        self._set_status("downloading")

        try:
            self._update_track(0, status="downloading", progress=0)
            self._download_single_track(
                track=Track(
                    id=sd.id, type="songs", name=sd.attributes.name or "",
                    storefront=storefront, language=self._config.language,
                    save_dir=save_dir, codec=codec, task_num=1, task_total=1,
                    m3u8=sd.attributes.extended_asset_urls.enhanced_hls,
                    web_m3u8=sd.attributes.extended_asset_urls.enhanced_hls,
                    resp=sd, pre_type="albums", pre_id="",
                ),
                track_idx=0,
            )
            self._track_done(0, success=True)
            self.status.download_path = save_dir
        except Exception as e:
            self._track_done(0, success=False, error=str(e))

    # ── 艺术家下载 ──

    def _download_artist(self, artist_id: str, storefront: str):
        self._set_status("fetching")
        try:
            artist_name, _ = get_artist_name(self._client, storefront, artist_id, self._config.language)
        except Exception:
            artist_name = artist_id

        self.status.title = f"All albums by {artist_name}"
        self.status.artist = artist_name

        album_items = get_artist_relationships(self._client, storefront, artist_id, "albums", self._config.language)
        album_urls = [item.get("attributes", {}).get("url", "") for item in album_items
                      if item.get("attributes", {}).get("url")]

        for url in album_urls:
            if self._cancelled:
                return
            task = DownloadTask(
                task_id=self.task_id,
                url=url,
                quality=self.quality,
                progress_callback=self._progress_callback,
            )
            task._run()

        self._set_status("done")

    # ── MV 下载 ──

    def _download_mv(self, mv_id: str, storefront: str, track_obj):
        if len(self._config.media_user_token) <= 50 or not find_executable("mp4decrypt"):
            raise RuntimeError("media-user-token or mp4decrypt not available")

        self._add_track(1, mv_id, mv_id, 1)
        self._set_status("downloading")
        self._update_track(0, status="downloading", progress=0)

        try:
            download_mv(
                mv_id, self._config.mv_save_folder,
                self._client, storefront,
                self._config.media_user_token,
                config=self._config,
            )
            self._track_done(0, success=True)
            self.status.download_path = self._config.mv_save_folder
        except Exception as e:
            self._track_done(0, success=False, error=str(e))

    # ── 电台下载 ──

    def _download_station(self, station_id: str, storefront: str):
        if len(self._config.media_user_token) <= 50:
            raise RuntimeError("media-user-token not set")

        self._add_track(1, "Radio Stream", station_id, 1)
        self._set_status("downloading")
        self._update_track(0, status="downloading", progress=0)

        try:
            assets_url, server_url = get_station_assets_url_and_server_url(
                self._client, station_id, self._config.media_user_token
            )
            track_m3u8 = assets_url.replace("index.m3u8", "256/prog_index.m3u8")
            hex_key, enc_path = download_radio_stream(
                station_id, track_m3u8, self._client.token,
                self._config.media_user_token, server_url,
            )
            save_dir = self._config.aac_save_folder
            os.makedirs(save_dir, exist_ok=True)
            out_path = os.path.join(save_dir, f"{station_id}.m4a")
            ext_mv_data(hex_key, enc_path, out_path)
            self._track_done(0, success=True)
            self.status.download_path = save_dir
        except Exception as e:
            self._track_done(0, success=False, error=str(e))

    # ── 单音轨下载（核心） ──

    def _download_single_track(self, track: Track, track_idx: int):
        """下载单个音轨"""
        track_path = os.path.join(track.save_dir, f"{_sanitize(track.name)}.m4a")
        track.save_path = track_path
        track.save_name = os.path.basename(track_path)

        # 已存在则跳过
        if file_exists(track_path):
            self._update_track(track_idx, status="done", progress=100)
            return

        # MV 类型
        if track.type == "music-videos":
            self._download_mv(track.id, track.storefront, track)
            return

        # 判断是否使用 AAC-LC
        need_aac = (self.quality == "aac")
        if not track.web_m3u8 and not need_aac:
            if self.quality == "atmos":
                raise RuntimeError("Unavailable")
            need_aac = True

        # 下载
        self._set_status("downloading")
        if need_aac:
            download_aac_lc(track.id, track_path, self._client.token, self._config.media_user_token)
        else:
            track_m3u8_url, _ = _extract_media_from_m3u8(track.m3u8, False)
            m3u8_run(track.id, track_m3u8_url, track_path, self._config)

        # 后处理
        self._update_track(track_idx, progress=90, status="processing")

        tags = ["tool=", "artist=AppleMusic"]
        mp4box_add_tags(tags, track_path)

        if self._config.embed_lrc:
            try:
                lrc = get_lyrics(
                    track.storefront, track.id, self._config.lrc_type,
                    self._config.language, self._config.lrc_format,
                    self._client.token, self._config.media_user_token,
                )
                self._write_tags(track, lrc)
            except Exception:
                pass

    # ── 辅助方法 ──

    def _make_album_dir(self, meta, album_id: str, codec: str) -> str:
        base = self._config.alac_save_folder
        if self.quality == "atmos":
            base = self._config.atmos_save_folder
        elif self.quality == "aac":
            base = self._config.aac_save_folder

        artist = limit_string(meta.attributes.artist_name or "Unknown", self._config.limit_max)
        album = limit_string(meta.attributes.name or album_id, self._config.limit_max)
        folder = os.path.join(base, _sanitize(f"{artist} - {album}"))
        os.makedirs(folder, exist_ok=True)
        self.status.download_path = folder
        return folder

    def _write_tags(self, track: Track, lrc: str = ""):
        try:
            from mutagen.mp4 import MP4
        except ImportError:
            return
        if not track.save_path or not os.path.exists(track.save_path):
            return
        mp4 = MP4(track.save_path)
        mp4["\xa9nam"] = track.resp.attributes.name if track.resp else track.name
        mp4["\xa9ART"] = track.resp.attributes.artist_name if track.resp else ""
        mp4["aART"] = track.resp.attributes.artist_name if track.resp else ""
        mp4["\xa9alb"] = track.resp.attributes.album_name if track.resp else ""
        if track.resp:
            disc_num = track.resp.attributes.disc_number or 1
            track_num = track.resp.attributes.track_number or track.task_num
            mp4["disk"] = [(disc_num, 1)]
            mp4["trkn"] = [(track_num, track.task_total)]
        if lrc:
            mp4["\xa9lyr"] = lrc
        mp4.save()


# ── 全局任务注册表 ──

_tasks: dict[str, DownloadTask] = {}


def create_task(url: str, quality: str = "lossless", select_tracks: Optional[list[int]] = None,
                progress_callback: Optional[ProgressCallback] = None) -> DownloadTask:
    task_id = str(uuid.uuid4())[:8]
    task = DownloadTask(
        task_id=task_id,
        url=url,
        quality=quality,
        select_tracks=select_tracks,
        progress_callback=progress_callback,
    )
    _tasks[task_id] = task
    return task


def get_task(task_id: str) -> Optional[DownloadTask]:
    return _tasks.get(task_id)


def get_all_tasks() -> list[DownloadTask]:
    return list(_tasks.values())


def remove_task(task_id: str):
    _tasks.pop(task_id, None)
