# -*- coding: utf-8 -*-
"""
Headless Ad-Free YouTube Audio Search & Embedded Player.

- Searches YouTube via yt-dlp (`ytsearch1:<query>`) and resolves direct audio-only
  stream URLs (no browser, zero YouTube pre-roll/mid-roll ads).
- Best-effort SponsorBlock segment lookup to auto-skip embedded sponsor reads.
- Streams audio directly in-process via PyQt6 QMediaPlayer + QAudioOutput with
  play/pause, stop, seek, volume, and live elapsed / total duration tracking.
- Thread-safe: all worker updates marshal back to Qt's main thread via pyqtSignal.
"""
import glob
import json
import os
import shutil
import subprocess
import threading
import time
import unicodedata
import re
import urllib.request
from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal

try:
    from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput, QMediaDevices
    HAS_QT_MULTIMEDIA = True
except Exception:
    HAS_QT_MULTIMEDIA = False

CREATE_NO_WINDOW = 0x08000000

# Local audio cache: streaming googlevideo URLs directly in QMediaPlayer dies after
# ~30 s (throttled range requests) and restarts from 0, so we download first.
YT_CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache", "yt")
YT_CACHE_MAX_FILES = 30
YT_HISTORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache", "yt_history.json")
YT_HISTORY_MAX = 100
SEARCH_DEBOUNCE_MS = 150

# yt-dlp.exe needs ~3 s just to start: one is started ahead of time and waits for its URL on stdin.
WARM_IDLE_S = 180
YT_DOWNLOAD_CMD = [
    "yt-dlp", "--no-playlist", "--no-warnings", "--ignore-config",
    "--dump-single-json", "--no-simulate", "--no-progress",
    "-f", "bestaudio[ext=m4a]/bestaudio/best",
    "-o", os.path.join(YT_CACHE_DIR, "%(id)s.%(ext)s"),
]
YT_FAST_ARGS = ["--extractor-args", "youtube:skip=hls,dash,translated_subs"]


def _find_all(node, key: str):
    if isinstance(node, dict):
        if key in node:
            yield node[key]
        for v in node.values():
            yield from _find_all(v, key)
    elif isinstance(node, list):
        for v in node:
            yield from _find_all(v, key)


def parse_search_results(data: dict) -> list[dict]:
    """YouTube search answer -> same fields as yt-dlp's flat search."""
    out = []
    for v in _find_all(data, "videoRenderer"):
        text = lambda k: ((v.get(k) or {}).get("simpleText")
                          or "".join(r.get("text", "") for r in (v.get(k) or {}).get("runs", [])))
        length = text("lengthText")
        if not v.get("videoId") or not re.fullmatch(r"[\d:]+", length):
            continue  # live streams have no length
        seconds = 0
        for part in length.split(":"):
            seconds = seconds * 60 + int(part)
        out.append({"id": v["videoId"], "title": text("title"), "channel": text("ownerText"),
                    "duration": seconds, "view_count": int(re.sub(r"\D", "", text("viewCountText")) or 0)})
    return out


def direct_search(query: str) -> list[dict]:
    """Asks YouTube directly (~0.6 s). Raises if YouTube refuses: the caller falls back to yt-dlp."""
    body = {
        "context": {"client": {"clientName": "WEB", "clientVersion": "2.20261201.00.00", "hl": "en"}},
        "query": query,
        "params": "EgIQAfABAQ==",  # videos only
    }
    req = urllib.request.Request(
        "https://www.youtube.com/youtubei/v1/search?prettyPrint=false", json.dumps(body).encode("utf-8"),
        {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=5) as resp:
        return parse_search_results(json.loads(resp.read()))


def load_history() -> list[dict]:
    """Most recent first: [{video_id, title, uploader, duration, query, played_at}]."""
    try:
        with open(YT_HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [e for e in data if isinstance(e, dict) and e.get("video_id")]
    except Exception:
        return []


def add_to_history(track: dict, query: str = "") -> list[dict]:
    vid = track.get("video_id")
    if not vid:
        return load_history()
    hist = [e for e in load_history() if e.get("video_id") != vid]
    hist.insert(0, {
        "video_id": vid,
        "title": track.get("title") or "",
        "uploader": track.get("uploader") or "",
        "duration": float(track.get("duration") or 0),
        "query": query,
        "played_at": int(time.time()),
    })
    hist = hist[:YT_HISTORY_MAX]
    try:
        os.makedirs(os.path.dirname(YT_HISTORY_FILE), exist_ok=True)
        tmp = YT_HISTORY_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(hist, f, ensure_ascii=False, indent=1)
        os.replace(tmp, YT_HISTORY_FILE)
    except Exception:
        pass
    return hist


def _prune_cache(keep: str = ""):
    try:
        files = [f for f in glob.glob(os.path.join(YT_CACHE_DIR, "*")) if os.path.isfile(f)]
        files.sort(key=os.path.getmtime, reverse=True)
        for f in files[YT_CACHE_MAX_FILES:]:
            if os.path.abspath(f) != os.path.abspath(keep):
                try:
                    os.remove(f)
                except OSError:
                    pass
    except Exception:
        pass


def _find_cached(video_id: str) -> str:
    if not video_id:
        return ""
    for f in glob.glob(os.path.join(YT_CACHE_DIR, f"{glob.escape(video_id)}.*")):
        if os.path.isfile(f) and not f.endswith((".part", ".ytdl")) and os.path.getsize(f) > 0:
            return f
    return ""


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"\b(vevo|official|- topic|topic)\b", " ", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _channel_matches(channel: str, artist_n: str) -> bool:
    c = _norm(channel)
    return bool(artist_n) and (c == artist_n or c.startswith(artist_n + " "))


def detect_artist(query: str, entries: list) -> bool:
    """True if the query looks like an artist name: >=3 of the top results come from its channel."""
    q = _norm(query)
    hits = sum(1 for e in entries[:12] if _channel_matches(e.get("channel") or e.get("uploader") or "", q))
    return hits >= 3


def popular_tracks(query: str, entries: list, limit: int = 30) -> list[dict]:
    """Artist songs sorted by views (official channel first, no full albums/concerts)."""
    q = _norm(query)
    out, seen = [], set()
    for e in entries:
        vid = e.get("id")
        title = e.get("title") or ""
        ch = e.get("channel") or e.get("uploader") or ""
        dur = float(e.get("duration") or 0)
        if not vid or (dur and dur > 12 * 60):
            continue
        if not (_channel_matches(ch, q) or _norm(title).startswith(q)):
            continue
        key = re.sub(r"\(.*?\)|\[.*?\]", "", _norm(title.split(" - ", 1)[-1])).strip()
        key = re.sub(r"\b(official|video|audio|lyrics?|clip|music|hq|hd|ft|feat)\b.*", "", key).strip() or key
        if key in seen:
            continue
        seen.add(key)
        out.append({"video_id": vid, "title": title, "uploader": ch, "duration": dur,
                    "views": int(e.get("view_count") or 0)})
    out.sort(key=lambda t: t["views"], reverse=True)
    return out[:limit]


def format_duration(seconds: float) -> str:
    """Formats seconds into MM:SS or H:MM:SS."""
    total = max(0, int(seconds or 0))
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def _fetch_sponsor_segments(video_id: str) -> list[tuple[float, float]]:
    """Best-effort fetch of SponsorBlock sponsor segments (non-blocking, short timeout)."""
    if not video_id:
        return []
    url = f"https://sponsor.ajay.app/api/skipSegments?videoID={video_id}&category=sponsor"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "UniversalLauncher/1.0"})
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            segments = []
            for entry in data:
                seg = entry.get("segment")
                if isinstance(seg, list) and len(seg) == 2:
                    segments.append((float(seg[0]), float(seg[1])))
            return segments
    except Exception:
        return []


class YouTubeAudioPlayer(QObject):
    """Embedded headless YouTube audio searcher & player."""

    search_started = pyqtSignal(str)
    track_loaded = pyqtSignal(dict)
    playback_error = pyqtSignal(str)
    progress_updated = pyqtSignal(int, int)  # (position_ms, duration_ms)
    state_changed = pyqtSignal(str)          # "loading" | "playing" | "paused" | "stopped"
    history_changed = pyqtSignal()
    track_ended = pyqtSignal()               # played to the end (not stopped by the user)
    artist_found = pyqtSignal(str, list)     # (artist query, popular tracks)

    _resolved_internal = pyqtSignal(int, dict)
    _error_internal = pyqtSignal(int, str)
    _sponsors_internal = pyqtSignal(int, list)
    _artist_internal = pyqtSignal(int, str, list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._request_id = 0
        self._current_track = None
        self._duration_ms = 0
        self._sponsor_segments = []
        self._ffplay_proc = None
        self._player = None
        self._audio_output = None
        self._yt_proc = None
        self._warm_proc = None
        self._warm_lock = threading.Lock()
        self._warm_timer = QTimer(self)
        self._warm_timer.setSingleShot(True)
        self._warm_timer.setInterval(WARM_IDLE_S * 1000)
        self._warm_timer.timeout.connect(self._drop_warm)
        self._pending_query = ""
        self._resume_ms = 0      # position gardée par stop(), reprise par toggle_pause()
        self._seek_on_play = 0
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.timeout.connect(self._launch_pending_search)

        self._resolved_internal.connect(self._on_resolved)
        self._error_internal.connect(self._on_error)
        self._sponsors_internal.connect(self._on_sponsors_loaded)
        self._artist_internal.connect(self._on_artist_found)

        if HAS_QT_MULTIMEDIA:
            self._player = QMediaPlayer(self)
            self._audio_output = QAudioOutput(self)
            self._audio_output.setVolume(0.85)
            self._player.setAudioOutput(self._audio_output)

            self._player.positionChanged.connect(self._on_qt_position)
            self._player.durationChanged.connect(self._on_qt_duration)
            self._player.playbackStateChanged.connect(self._on_qt_state)
            self._player.mediaStatusChanged.connect(self._on_qt_media_status)
            self._player.errorOccurred.connect(self._on_qt_error)

            # QAudioOutput stays bound to the device that was default at startup:
            # if Windows switches output (headset, VB-Cable...), sound goes nowhere.
            self._media_devices = QMediaDevices(self)
            self._media_devices.audioOutputsChanged.connect(self._sync_audio_device)

    def _sync_audio_device(self):
        if not self._audio_output:
            return
        try:
            default = QMediaDevices.defaultAudioOutput()
            if not default.isNull() and default.id() != self._audio_output.device().id():
                self._audio_output.setDevice(default)
            if self._audio_output.isMuted():
                self._audio_output.setMuted(False)
        except Exception:
            pass

    def _qt_play(self, url: str, start_ms: int = 0):
        self._sync_audio_device()
        self._resume_ms = 0
        self._seek_on_play = max(0, int(start_ms))
        self._player.setSource(QUrl())  # same file again: forces a clean reload
        self._player.setSource(QUrl.fromLocalFile(url) if os.path.exists(url) else QUrl(url))
        self._player.play()

    @property
    def current_track(self) -> dict | None:
        return self._current_track

    def is_active(self) -> bool:
        if self._player and self._player.playbackState() != QMediaPlayer.PlaybackState.StoppedState:
            return True
        return self._ffplay_proc is not None and self._ffplay_proc.poll() is None

    def is_playing(self) -> bool:
        if self._player:
            return self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        return self._ffplay_proc is not None and self._ffplay_proc.poll() is None

    def play_youtube_search(self, query: str):
        """Debounced: a burst of requests only launches the last one."""
        query = (query or "").strip()
        if not query:
            return

        # Same search again: keep the current track instead of re-querying YouTube.
        if self._pending_query == query and (self._debounce.isActive() or
                                             (self._yt_proc and self._yt_proc.poll() is None)):
            return
        last = getattr(self, "_last_artist", None)
        if last and last[0] == query:
            self.artist_found.emit(last[1], last[2])
            return
        cur = self._current_track
        if cur and cur.get("video_id") and getattr(self, "_resolved_query", None) == query:
            if self._player and self._player.playbackState() == QMediaPlayer.PlaybackState.PausedState:
                self._player.play()
            elif not self.is_active():
                self.toggle_pause()
            return

        if not shutil.which("yt-dlp"):
            self.playback_error.emit("yt-dlp introuvable dans le PATH Windows.")
            return

        self._request_id += 1  # invalidates any in-flight search immediately
        self._kill_search_proc()
        self._pending_query = query
        self.search_started.emit(query)
        self.state_changed.emit("loading")
        self.prewarm()
        self._debounce.start(SEARCH_DEBOUNCE_MS)

    def play_history_entry(self, entry: dict):
        """Replays a history entry: from the local cache if present, else re-download by id."""
        vid = (entry or {}).get("video_id") or ""
        if not vid:
            return
        cached = _find_cached(vid)
        if cached:
            self._debounce.stop()
            self._kill_search_proc()
            self._request_id += 1
            track = {
                "title": entry.get("title") or vid,
                "uploader": entry.get("uploader") or "YouTube",
                "duration": float(entry.get("duration") or 0),
                "duration_string": format_duration(entry.get("duration") or 0),
                "url": cached,
                "video_id": vid,
            }
            self._query_for_req = entry.get("query", "")
            self._on_resolved(self._request_id, track)
        else:
            self.play_youtube_search(f"https://www.youtube.com/watch?v={vid}")

    @staticmethod
    def _spawn_download(extra: list, batch: bool) -> subprocess.Popen:
        os.makedirs(YT_CACHE_DIR, exist_ok=True)
        return subprocess.Popen(
            YT_DOWNLOAD_CMD + extra + (["-a", "-"] if batch else []),
            stdin=subprocess.PIPE if batch else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW)

    def prewarm(self):
        """Call when a YouTube search looks likely. Cheap to repeat; released after WARM_IDLE_S."""
        self._warm_timer.start()
        if self._warm_proc and self._warm_proc.poll() is None:
            return
        threading.Thread(target=self._ensure_warm, name="YtDlpWarmup", daemon=True).start()

    def _ensure_warm(self):
        with self._warm_lock:
            if self._warm_proc and self._warm_proc.poll() is None:
                return
            try:
                self._warm_proc = self._spawn_download(YT_FAST_ARGS, batch=True)
            except OSError:
                self._warm_proc = None

    def _take_warm(self) -> subprocess.Popen:
        self._ensure_warm()
        with self._warm_lock:
            proc, self._warm_proc = self._warm_proc, None
        return proc or self._spawn_download(YT_FAST_ARGS, batch=True)

    def _drop_warm(self):
        with self._warm_lock:
            proc, self._warm_proc = self._warm_proc, None
        if proc:
            try:
                proc.stdin.close()  # end of input: yt-dlp leaves by itself
            except OSError:
                pass

    def _kill_search_proc(self):
        proc = self._yt_proc
        self._yt_proc = None
        if proc and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass

    def _launch_pending_search(self):
        query = self._pending_query
        req_id = self._request_id
        self._query_for_req = query
        is_url = query.startswith(("http://", "https://"))
        force_artist = query[:1] in ("@", ":")
        if force_artist:
            query = query[1:].strip()
        target = query if is_url else f"ytsearch1:{query}"

        def _worker():
            nonlocal target
            proc = None
            try:
                if not is_url:
                    entries = self._flat_search(req_id, query, 25)
                    if req_id != self._request_id:
                        return
                    if force_artist or detect_artist(query, entries):
                        tracks = popular_tracks(query, entries)
                        if tracks:
                            self._artist_internal.emit(req_id, query, tracks)
                            return
                        if force_artist:
                            self._error_internal.emit(req_id, f"Aucun titre trouvé pour l'artiste « {query} ».")
                            return
                    if entries and entries[0].get("id"):
                        target = f"https://www.youtube.com/watch?v={entries[0]['id']}"
                proc = self._take_warm()
                if req_id != self._request_id:
                    proc.stdin.close()
                    return
                self._yt_proc = proc
                out, err = proc.communicate(target + "\n", timeout=180)
                if req_id != self._request_id:
                    return
                if proc.returncode != 0 or not out.strip().startswith("{"):
                    # Second try the plain way, with every format source.
                    proc = self._spawn_download([target], batch=False)
                    self._yt_proc = proc
                    out, err = proc.communicate(timeout=180)
                    if req_id != self._request_id:
                        return
                if proc.returncode != 0 or not out.strip():
                    self._error_internal.emit(req_id, "Aucun résultat YouTube trouvé.")
                    return

                payload = json.loads(out)
                if "entries" in payload and payload["entries"]:
                    info = payload["entries"][0]
                else:
                    info = payload

                vid_id = (info or {}).get("id") or ""
                local_path = _find_cached(vid_id)
                if not local_path:
                    self._error_internal.emit(req_id, "Téléchargement audio YouTube impossible.")
                    return
                try:
                    os.utime(local_path, None)
                except OSError:
                    pass
                _prune_cache(keep=local_path)

                dur_sec = float(info.get("duration") or 0)
                dur_str = info.get("duration_string") or format_duration(dur_sec)
                track = {
                    "title": info.get("title") or query,
                    "uploader": info.get("uploader") or info.get("channel") or "YouTube",
                    "duration": dur_sec,
                    "duration_string": dur_str,
                    "url": local_path,
                    "video_id": vid_id,
                }
                self._resolved_internal.emit(req_id, track)

                # Fetch SponsorBlock sponsor segments in parallel after playback starts
                vid = track["video_id"]
                if vid:
                    segs = _fetch_sponsor_segments(vid)
                    if segs and req_id == self._request_id:
                        self._sponsors_internal.emit(req_id, segs)
            except subprocess.TimeoutExpired:
                try:
                    if proc:
                        proc.kill()
                except Exception:
                    pass
                self._error_internal.emit(req_id, "Délai dépassé lors de la recherche YouTube.")
            except Exception as e:
                if req_id == self._request_id:
                    self._error_internal.emit(req_id, f"Erreur YouTube : {e}")

        threading.Thread(target=_worker, name="YouTubeSearchWorker", daemon=True).start()

    def _flat_search(self, req_id: int, query: str, count: int) -> list:
        """Fast metadata-only search (no download)."""
        try:
            entries = direct_search(query)
            if entries:
                return entries[:count]
        except Exception:
            pass
        if req_id != self._request_id:
            return []
        try:
            proc = subprocess.Popen(
                ["yt-dlp", "--flat-playlist", "--dump-single-json", "--no-warnings",
                 "--ignore-config", f"ytsearch{count}:{query}"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW)
            if req_id != self._request_id:
                proc.kill()
                return []
            self._yt_proc = proc
            out, _ = proc.communicate(timeout=60)
            return [e for e in (json.loads(out).get("entries") or []) if isinstance(e, dict)]
        except Exception:
            return []

    def _on_artist_found(self, req_id: int, artist: str, tracks: list):
        if req_id != self._request_id:
            return
        self._pending_query = ""
        self._last_artist = (getattr(self, "_query_for_req", artist), artist, tracks)
        # Do not touch the music currently playing: just report its real state.
        if self._player:
            self._on_qt_state(self._player.playbackState())
        else:
            self.state_changed.emit("playing" if self.is_active() else "stopped")
        self.artist_found.emit(artist, tracks)

    def play_video_id(self, video_id: str, query: str = ""):
        """Plays one specific video (cache first)."""
        self.play_history_entry({"video_id": video_id, "query": query or video_id})

    def play_local_file(self, path: str, title: str = "", artist: str = "", duration: float = 0.0):
        if not path or not os.path.exists(path):
            self.playback_error.emit(f"Fichier introuvable : {path}")
            return
        self._request_id += 1
        self._stop_ffplay()
        self._sponsor_segments = []
        track = {
            "title": title or os.path.splitext(os.path.basename(path))[0],
            "uploader": artist or "Local",
            "duration": duration,
            "duration_string": format_duration(duration),
            "url": path,
            "video_id": "",
        }
        self._current_track = track
        self._duration_ms = int(duration * 1000) if duration else 0
        self.track_loaded.emit(track)
        if self._player:
            self._qt_play(path)
        else:
            self._start_ffplay(path)

    def _on_resolved(self, req_id: int, track: dict):
        if req_id != self._request_id:
            return
        self._stop_ffplay()
        self._sponsor_segments = []
        self._current_track = track
        self._resolved_query = getattr(self, "_query_for_req", "")
        self._duration_ms = int(float(track.get("duration") or 0) * 1000)
        self.track_loaded.emit(track)
        if track.get("video_id"):
            add_to_history(track, getattr(self, "_query_for_req", ""))
            self.history_changed.emit()

        if self._player:
            self._qt_play(track["url"])
        else:
            self._start_ffplay(track["url"])

    def _on_error(self, req_id: int, message: str):
        if req_id != self._request_id:
            return
        self.state_changed.emit("stopped")
        self.playback_error.emit(message)

    def _on_sponsors_loaded(self, req_id: int, segments: list):
        if req_id == self._request_id:
            self._sponsor_segments = segments

    def _start_ffplay(self, media_url: str):
        self._stop_ffplay()
        ffplay_bin = shutil.which("ffplay")
        if not ffplay_bin:
            self.playback_error.emit("Ni QtMultimedia ni ffplay disponible pour la lecture audio.")
            self.state_changed.emit("stopped")
            return
        try:
            cmd = [
                ffplay_bin,
                "-nodisp",
                "-autoexit",
                "-loglevel", "quiet",
                media_url,
            ]
            self._ffplay_proc = subprocess.Popen(cmd, creationflags=CREATE_NO_WINDOW)
            self.state_changed.emit("playing")
        except Exception as e:
            self.playback_error.emit(f"Erreur lecture ffplay : {e}")
            self.state_changed.emit("stopped")

    def _stop_ffplay(self):
        if self._ffplay_proc:
            try:
                self._ffplay_proc.terminate()
            except Exception:
                pass
            self._ffplay_proc = None

    def toggle_pause(self):
        if not self._player:
            return
        if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()
        elif self._player.playbackState() == QMediaPlayer.PlaybackState.PausedState:
            self._sync_audio_device()
            self._player.play()
        elif self._current_track and self._current_track.get("url"):
            self._qt_play(self._current_track["url"], self._resume_ms)

    def pause(self):
        if self._player and self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()

    def restart(self):
        """Back to the start of the current track, and plays it."""
        if not (self._player and self._current_track and self._current_track.get("url")):
            return
        self._resume_ms = self._seek_on_play = 0
        if self._player.playbackState() == QMediaPlayer.PlaybackState.StoppedState:
            self._qt_play(self._current_track["url"])
            return
        self._player.setPosition(0)
        self._player.play()

    def seek_ms(self, pos_ms: int):
        if self._player and self._player.isSeekable():
            self._player.setPosition(max(0, int(pos_ms)))

    def set_volume(self, volume_0_to_100: int):
        if self._audio_output:
            self._audio_output.setVolume(max(0.0, min(1.0, volume_0_to_100 / 100.0)))

    def stop(self):
        self._request_id += 1
        self._debounce.stop()
        self._kill_search_proc()
        if self._player:
            if self._player.playbackState() != QMediaPlayer.PlaybackState.StoppedState:
                self._resume_ms = self._player.position()
            self._player.stop()
        self._stop_ffplay()
        self.progress_updated.emit(0, self._duration_ms)
        self.state_changed.emit("stopped")

    def cleanup(self):
        self.stop()
        self._drop_warm()

    def _on_qt_position(self, pos_ms: int):
        # SponsorBlock auto-skip check
        if self._sponsor_segments and self._player:
            pos_sec = pos_ms / 1000.0
            for start, end in self._sponsor_segments:
                if start <= pos_sec < end - 0.5:
                    self._player.setPosition(int(end * 1000))
                    return
        dur = self._player.duration() if self._player else 0
        if dur <= 0:
            dur = self._duration_ms
        self.progress_updated.emit(pos_ms, dur)

    def _on_qt_duration(self, dur_ms: int):
        if dur_ms > 0:
            self._duration_ms = dur_ms
            pos = self._player.position() if self._player else 0
            self.progress_updated.emit(pos, dur_ms)

    def _on_qt_state(self, state):
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.state_changed.emit("playing")
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self.state_changed.emit("paused")
        elif state == QMediaPlayer.PlaybackState.StoppedState:
            self.state_changed.emit("stopped")

    def _on_qt_media_status(self, status):
        if self._seek_on_play and status in (QMediaPlayer.MediaStatus.LoadedMedia,
                                             QMediaPlayer.MediaStatus.BufferedMedia):
            pos, self._seek_on_play = self._seek_on_play, 0
            self._player.setPosition(pos)
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self._resume_ms = 0
            self.track_ended.emit()
            self.state_changed.emit("stopped")

    def _on_qt_error(self, error, error_str):
        if self._current_track and self._current_track.get("url") and error != QMediaPlayer.Error.NoError:
            # Fallback to headless ffplay if QtMultimedia rejects stream codec/headers
            self._player.stop()
            self._start_ffplay(self._current_track["url"])
