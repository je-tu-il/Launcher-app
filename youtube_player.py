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
import json
import os
import shutil
import subprocess
import threading
import urllib.request
from PyQt6.QtCore import QObject, QUrl, pyqtSignal

try:
    from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
    HAS_QT_MULTIMEDIA = True
except Exception:
    HAS_QT_MULTIMEDIA = False

CREATE_NO_WINDOW = 0x08000000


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

    _resolved_internal = pyqtSignal(int, dict)
    _error_internal = pyqtSignal(int, str)
    _sponsors_internal = pyqtSignal(int, list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._request_id = 0
        self._current_track = None
        self._duration_ms = 0
        self._sponsor_segments = []
        self._ffplay_proc = None
        self._player = None
        self._audio_output = None

        self._resolved_internal.connect(self._on_resolved)
        self._error_internal.connect(self._on_error)
        self._sponsors_internal.connect(self._on_sponsors_loaded)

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
        query = (query or "").strip()
        if not query:
            return

        if not shutil.which("yt-dlp"):
            self.playback_error.emit("yt-dlp introuvable dans le PATH Windows.")
            return

        self._request_id += 1
        req_id = self._request_id
        self.search_started.emit(query)
        self.state_changed.emit("loading")

        def _worker():
            try:
                cmd = [
                    "yt-dlp",
                    "--no-playlist",
                    "--no-warnings",
                    "--ignore-config",
                    "--dump-single-json",
                    "-f", "bestaudio[ext=m4a]/bestaudio/best",
                    f"ytsearch1:{query}",
                ]
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=CREATE_NO_WINDOW,
                )
                out, err = proc.communicate(timeout=20)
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

                if not info or not info.get("url"):
                    self._error_internal.emit(req_id, "Flux audio YouTube indisponible.")
                    return

                dur_sec = float(info.get("duration") or 0)
                dur_str = info.get("duration_string") or format_duration(dur_sec)
                track = {
                    "title": info.get("title") or query,
                    "uploader": info.get("uploader") or info.get("channel") or "YouTube",
                    "duration": dur_sec,
                    "duration_string": dur_str,
                    "url": info.get("url"),
                    "video_id": info.get("id") or "",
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
                    proc.kill()
                except Exception:
                    pass
                self._error_internal.emit(req_id, "Délai dépassé lors de la recherche YouTube.")
            except Exception as e:
                self._error_internal.emit(req_id, f"Erreur YouTube : {e}")

        threading.Thread(target=_worker, name="YouTubeSearchWorker", daemon=True).start()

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
            self._player.setSource(QUrl.fromLocalFile(path))
            self._player.play()
        else:
            self._start_ffplay(path)

    def _on_resolved(self, req_id: int, track: dict):
        if req_id != self._request_id:
            return
        self._stop_ffplay()
        self._sponsor_segments = []
        self._current_track = track
        self._duration_ms = int(float(track.get("duration") or 0) * 1000)
        self.track_loaded.emit(track)

        if self._player:
            self._player.setSource(QUrl(track["url"]))
            self._player.play()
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
            self._player.play()
        elif self._current_track and self._current_track.get("url"):
            url = self._current_track["url"]
            qurl = QUrl.fromLocalFile(url) if os.path.exists(url) else QUrl(url)
            self._player.setSource(qurl)
            self._player.play()

    def seek_ms(self, pos_ms: int):
        if self._player and self._player.isSeekable():
            self._player.setPosition(max(0, int(pos_ms)))

    def set_volume(self, volume_0_to_100: int):
        if self._audio_output:
            self._audio_output.setVolume(max(0.0, min(1.0, volume_0_to_100 / 100.0)))

    def stop(self):
        self._request_id += 1
        self._sponsor_segments = []
        if self._player:
            self._player.stop()
        self._stop_ffplay()
        self.progress_updated.emit(0, self._duration_ms)
        self.state_changed.emit("stopped")

    def cleanup(self):
        self.stop()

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
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.state_changed.emit("stopped")

    def _on_qt_error(self, error, error_str):
        if self._current_track and self._current_track.get("url") and error != QMediaPlayer.Error.NoError:
            # Fallback to headless ffplay if QtMultimedia rejects stream codec/headers
            self._player.stop()
            self._start_ffplay(self._current_track["url"])
