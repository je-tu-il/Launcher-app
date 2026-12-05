# -*- coding: utf-8 -*-
import ctypes
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser

from PyQt6.QtCore import (
    QEvent, QObject, QPoint, QSize, Qt, QTimer, QUrl, pyqtSignal
)
from PyQt6.QtGui import (
    QCursor, QFont, QIcon, QImage, QKeySequence, QPixmap
)
from PyQt6.QtNetwork import (
    QLocalServer, QLocalSocket, QNetworkAccessManager, QNetworkReply, QNetworkRequest
)
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout,
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton,
    QScrollArea, QSizePolicy, QSlider, QStyle, QSystemTrayIcon, QTabWidget, QVBoxLayout, QWidget
)

import lnk_resolver
import scanner
from config import ConfigManager, DEFAULT_TABS, resolve_discover_file
from hotkey_manager import HotkeyWorker, force_foreground_window
from note_manager import NoteManager
from styles import (
    build_app_stylesheet, build_dialog_stylesheet, build_menu_stylesheet,
    build_qt_palette, get_palette
)
from youtube_player import YouTubeAudioPlayer, format_duration

WINDOW_WIDTH = 860
WINDOW_HEIGHT = 650
IPC_SERVER_NAME = "UniversalLauncher_IPC_v1"

_PIXMAP_CACHE: dict[str, QPixmap] = {}


# ======================================================================
# Background Icon Loader (Zero UI-Thread Blocking)
# ======================================================================
class IconLoaderWorker(QObject):
    """Extracts icons/covers off the GUI thread and delivers thread-safe QImages."""
    icon_ready = pyqtSignal(str, object)  # (cache_key, QImage)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._queue = queue.Queue()
        self._pending_keys = set()
        self._lock = threading.Lock()
        self._stop = False
        self._thread = threading.Thread(target=self._run, name="IconLoaderThread", daemon=True)
        self._thread.start()

    def enqueue(self, cache_key: str, mode: str, source_path: str):
        if not cache_key or not source_path or cache_key in _PIXMAP_CACHE:
            return
        with self._lock:
            if cache_key in self._pending_keys:
                return
            self._pending_keys.add(cache_key)
        self._queue.put((cache_key, mode, source_path))

    def stop(self):
        self._stop = True
        self._queue.put(None)

    def _run(self):
        while not self._stop:
            item = self._queue.get()
            if item is None:
                break
            cache_key, mode, source_path = item
            try:
                img = None
                if mode == "music" or source_path.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".webp", ".ico")):
                    if os.path.exists(source_path):
                        raw = QImage(source_path)
                        if not raw.isNull():
                            img = raw.scaled(
                                38, 38,
                                Qt.AspectRatioMode.KeepAspectRatio,
                                Qt.TransformationMode.SmoothTransformation,
                            )
                if img is None:
                    img = lnk_resolver.extract_icon_image(source_path, size=38)

                if img is not None and not img.isNull():
                    self.icon_ready.emit(cache_key, img)
            except Exception:
                pass
            finally:
                with self._lock:
                    self._pending_keys.discard(cache_key)


# ======================================================================
# Album Dialog (Music Details & Playback)
# ======================================================================
class AlbumDialog(QDialog):
    def __init__(self, album_data: dict, palette: dict, player: YouTubeAudioPlayer = None, highlight_query: str = "", parent=None):
        super().__init__(parent)
        self.album_data = album_data
        self.palette = palette
        self.player = player
        self.setWindowTitle(album_data.get("name", "Album"))
        self.setFixedSize(560, 620)
        self.setStyleSheet(build_dialog_stylesheet(palette))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(14)

        # Header: Cover + Info
        header = QHBoxLayout()
        header.setSpacing(16)

        cover_lbl = QLabel()
        cover_lbl.setFixedSize(130, 130)
        cover_lbl.setStyleSheet(f"""
            border-radius: 12px;
            background-color: {palette['bg_card']};
            border: 1px solid {palette['border']};
        """)
        cover_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cover_path = album_data.get("cover", "")
        if cover_path and os.path.exists(cover_path):
            pix = QPixmap(cover_path)
            cover_lbl.setPixmap(pix.scaled(130, 130, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else:
            cover_lbl.setText("🎵")
            cover_lbl.setFont(QFont("Segoe UI", 36))
            cover_lbl.setStyleSheet(cover_lbl.styleSheet() + f"color: {palette['text_muted']};")
        header.addWidget(cover_lbl)

        info_layout = QVBoxLayout()
        info_layout.setSpacing(4)
        title_lbl = QLabel(album_data.get("name", "Album Inconnu"))
        title_lbl.setStyleSheet(f"font-size: 15pt; font-weight: bold; color: {palette['text_primary']};")
        title_lbl.setWordWrap(True)

        artist_lbl = QLabel(album_data.get("category", "Artiste Inconnu"))
        artist_lbl.setStyleSheet(f"font-size: 11pt; color: {palette['accent']}; font-weight: 600;")

        desc_lbl = QLabel(album_data.get("description", ""))
        desc_lbl.setStyleSheet(f"font-size: 9pt; color: {palette['text_muted']};")

        info_layout.addWidget(title_lbl)
        info_layout.addWidget(artist_lbl)
        info_layout.addWidget(desc_lbl)
        info_layout.addStretch()
        header.addLayout(info_layout)
        layout.addLayout(header)

        tracks_title = QLabel("Pistes (Double-cliquez pour écouter dans le Launcher) :")
        tracks_title.setStyleSheet(f"font-size: 9.5pt; font-weight: bold; color: {palette['text_secondary']};")
        layout.addWidget(tracks_title)

        self.tracks_list = QListWidget()
        self.tracks_list.itemDoubleClicked.connect(self._play_track_embedded)

        q = (highlight_query or "").strip().lower()
        first_match_row = 0
        found_match = False

        tracks = album_data.get("tracks", [])
        for idx, track in enumerate(tracks):
            num = track.get("track_num")
            num_str = f"{num:02d}." if num else "  • "
            dur = track.get("duration", 0)
            dur_str = format_duration(dur) if dur > 0 else ""
            title = track.get("name", "Piste")

            item = QListWidgetItem(f"{num_str}  {title}   {f'[{dur_str}]' if dur_str else ''}")
            item.setData(Qt.ItemDataRole.UserRole, track)
            self.tracks_list.addItem(item)

            if q and not found_match and q in title.lower():
                first_match_row = idx
                found_match = True

        if tracks:
            self.tracks_list.setCurrentRow(first_match_row)

        layout.addWidget(self.tracks_list)

        # Action Buttons
        btn_layout = QHBoxLayout()
        play_btn = QPushButton("▶  Écouter")
        play_btn.setObjectName("PrimaryActionBtn")
        play_btn.clicked.connect(self._play_selected)

        ext_btn = QPushButton("🎵  Lecteur externe")
        ext_btn.clicked.connect(self._play_external)

        open_folder_btn = QPushButton("📂  Dossier")
        open_folder_btn.clicked.connect(self._open_folder)

        close_btn = QPushButton("Fermer")
        close_btn.clicked.connect(self.accept)

        btn_layout.addWidget(play_btn)
        btn_layout.addWidget(ext_btn)
        btn_layout.addWidget(open_folder_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(close_btn)
        layout.addLayout(btn_layout)

    def _play_selected(self):
        item = self.tracks_list.currentItem()
        if item:
            self._play_track_embedded(item)

    def _play_track_embedded(self, item):
        track = item.data(Qt.ItemDataRole.UserRole) or {}
        path = track.get("path")
        if path and os.path.exists(path):
            if self.player:
                self.player.play_local_file(
                    path,
                    title=track.get("name", ""),
                    artist=track.get("artist", self.album_data.get("category", "")),
                    duration=float(track.get("duration") or 0.0),
                )
            else:
                os.startfile(path)

    def _play_external(self):
        item = self.tracks_list.currentItem()
        if item:
            track = item.data(Qt.ItemDataRole.UserRole) or {}
            path = track.get("path")
            if path and os.path.exists(path):
                try:
                    os.startfile(path)
                except Exception as e:
                    print(f"Error playing track: {e}")

    def _open_folder(self):
        path = self.album_data.get("path")
        if path and os.path.exists(path):
            subprocess.Popen(["explorer", path])


# ======================================================================
# Discover Detail Dialog (Preserves 100% of Info & Category)
# ======================================================================
class DiscoverDetailDialog(QDialog):
    def __init__(self, app_data: dict, palette: dict, parent=None):
        super().__init__(parent)
        self.app_data = app_data
        self.setWindowTitle(app_data.get("name", "Détails"))
        self.setFixedSize(500, 320)
        self.setStyleSheet(build_dialog_stylesheet(palette))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)

        cat_lbl = QLabel(app_data.get("category", "Découverte"))
        cat_lbl.setObjectName("SettingsSectionTitle")
        layout.addWidget(cat_lbl)

        title_lbl = QLabel(app_data.get("name", ""))
        title_lbl.setObjectName("SettingsHeaderTitle")
        title_lbl.setWordWrap(True)
        layout.addWidget(title_lbl)

        tag = app_data.get("tag", "")
        if tag:
            tag_badge = QLabel(tag)
            tag_badge.setObjectName("AccentBadge")
            tag_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            layout.addWidget(tag_badge)

        card = QFrame()
        card.setObjectName("SettingsCard")
        card_l = QVBoxLayout(card)
        card_l.setContentsMargins(14, 12, 14, 12)
        desc_lbl = QLabel(app_data.get("description", "") or "Aucune description.")
        desc_lbl.setWordWrap(True)
        desc_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        card_l.addWidget(desc_lbl)
        layout.addWidget(card, 1)

        btns = QHBoxLayout()
        url = app_data.get("url", "")
        if url:
            open_btn = QPushButton("🌐  Ouvrir le lien")
            open_btn.setObjectName("PrimaryActionBtn")
            open_btn.clicked.connect(lambda: (webbrowser.open(url), self.accept()))
            btns.addWidget(open_btn)
        else:
            search_btn = QPushButton("🔍  Rechercher sur le web")
            search_btn.setObjectName("PrimaryActionBtn")
            q = urllib.parse.quote_plus(app_data.get("name", ""))
            search_btn.clicked.connect(lambda: (webbrowser.open(f"https://www.google.com/search?q={q}"), self.accept()))
            btns.addWidget(search_btn)

        copy_btn = QPushButton("📋  Copier")
        copy_btn.clicked.connect(self._copy)
        close_btn = QPushButton("Fermer")
        close_btn.clicked.connect(self.accept)

        btns.addWidget(copy_btn)
        btns.addStretch()
        btns.addWidget(close_btn)
        layout.addLayout(btns)

    def _copy(self):
        text = f"{self.app_data.get('name', '')} ({self.app_data.get('category', '')}) — {self.app_data.get('description', '')}"
        QApplication.clipboard().setText(text)
        if self.parent() and hasattr(self.parent(), "show_toast"):
            self.parent().show_toast("Informations copiées !")


# ======================================================================
# AppCard (Lightweight, Zero Inline Stylesheet)
# ======================================================================
class AppCard(QFrame):
    def __init__(self, app_data: dict, mode: str, roots: dict = None, network_manager=None, icon_loader: IconLoaderWorker = None, parent=None):
        super().__init__(parent)
        self.app_data = app_data
        self.mode = mode
        self.roots = roots or {}
        self.network_manager = network_manager
        self.icon_loader = icon_loader
        self._icon_requested = False
        self._is_active = False
        self._alive = True
        self._pending_cache_key = None

        # Search fields pre-calculation
        self._search_name = app_data.get("name", "").lower()
        self._search_desc = app_data.get("description", "").lower()
        self._search_cat = app_data.get("category", "").lower()
        self._search_tag = app_data.get("tag", "").lower()
        self._search_tracks = [
            (tr.get("name", "").lower(), tr.get("artist", "").lower())
            for tr in app_data.get("tracks", [])
        ]
        self._search_blob = f"{self._search_name} {self._search_cat} {self._search_tag} {self._search_desc}"
        if self._search_tracks:
            self._search_blob += " " + " ".join(t[0] for t in self._search_tracks)

        self.setObjectName("AppCard")
        self.setProperty("active", "false")
        self.setFixedSize(248, 106)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        # Header: Icon + Name
        top_layout = QHBoxLayout()
        top_layout.setSpacing(10)

        self.icon_label = QLabel()
        self.icon_label.setObjectName("CardIcon")
        self.icon_label.setFixedSize(40, 40)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top_layout.addWidget(self.icon_label)

        name_layout = QVBoxLayout()
        name_layout.setSpacing(2)

        self.name_label = QLabel(app_data.get("name", "Inconnu"))
        self.name_label.setObjectName("CardTitle")
        self.name_label.setWordWrap(True)
        name_layout.addWidget(self.name_label)

        cat_text = app_data.get("category", "")
        if cat_text:
            self.cat_label = QLabel(cat_text)
            self.cat_label.setObjectName("CardCategory")
            name_layout.addWidget(self.cat_label)

        top_layout.addLayout(name_layout, 1)
        layout.addLayout(top_layout)

        # Description
        desc_text = app_data.get("description", "")
        self._default_desc_short = desc_text[:68] + "..." if len(desc_text) > 68 else desc_text
        self.desc_label = QLabel(self._default_desc_short)
        self.desc_label.setObjectName("CardDesc")
        self.desc_label.setWordWrap(True)
        self.desc_label.setFixedHeight(26)
        layout.addWidget(self.desc_label)

        self._tooltip_built = False
        self._set_placeholder_icon()

    def enterEvent(self, event):
        if not self._tooltip_built:
            self._tooltip_built = True
            tooltip_lines = [f"<b>{self.app_data.get('name', '')}</b>"]
            cat_text = self.app_data.get("category", "")
            desc_text = self.app_data.get("description", "")
            if cat_text:
                tooltip_lines.append(f"<i>Catégorie : {cat_text}</i>")
            if desc_text:
                tooltip_lines.append(f"<p>{desc_text}</p>")
            path_str = self.app_data.get("path") or self.app_data.get("url", "")
            if path_str:
                tooltip_lines.append(f"<small>{path_str}</small>")
            self.setToolTip("<br>".join(tooltip_lines))
        super().enterEvent(event)

    def mark_deleted(self):
        self._alive = False

    def set_temp_snippet(self, snippet: str | None):
        if snippet:
            self.desc_label.setText(snippet[:68] + "..." if len(snippet) > 68 else snippet)
        else:
            self.desc_label.setText(self._default_desc_short)

    def set_active(self, active: bool):
        if self._is_active != active:
            self._is_active = active
            self.setProperty("active", "true" if active else "false")
            self.style().unpolish(self)
            self.style().polish(self)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._icon_requested:
            self._icon_requested = True
            self._request_icon()

    def _resolve_path(self) -> str:
        path = self.app_data.get("path", "")
        if not path:
            return ""
        if path.lower().startswith("shell:appsfolder\\"):
            return path
        path = os.path.expandvars(path)
        if os.path.isabs(path):
            return path
        root = self.roots.get(self.mode, "")
        return os.path.join(root, path) if root else path

    def _set_placeholder_icon(self):
        if self.mode == "music":
            self.icon_label.setText("🎵")
        elif self.mode == "discover":
            self.icon_label.setText("💡")
        elif self.mode == "notes":
            self.icon_label.setText("📝")
        else:
            name = self.app_data.get("name", "?")
            self.icon_label.setText(name[0].upper() if name else "?")

    def _request_icon(self):
        custom_icon = self.app_data.get("icon")
        if custom_icon and os.path.exists(custom_icon):
            self._enqueue_or_apply(f"custom:{custom_icon}", "local", custom_icon)
            return

        if self.mode == "music":
            cover_path = self.app_data.get("cover")
            if cover_path and os.path.exists(cover_path):
                self._enqueue_or_apply(f"cover:{cover_path}", "music", cover_path)
            return

        if self.mode in ["local", "portable", "games", "notes"]:
            path = self._resolve_path()
            if path and (path.lower().startswith("shell:appsfolder\\") or os.path.exists(path)):
                self._enqueue_or_apply(f"icon:{os.path.normcase(path)}", self.mode, path)
            return

        if self.mode == "discover" and self.network_manager:
            url = self.app_data.get("url")
            if url:
                domain = QUrl(url).host()
                if domain:
                    cache_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache", "icons")
                    os.makedirs(cache_dir, exist_ok=True)
                    cache_file = os.path.join(cache_dir, f"{domain}.png")
                    if os.path.exists(cache_file):
                        self._enqueue_or_apply(f"fav:{cache_file}", "music", cache_file)
                    else:
                        req = QNetworkRequest(QUrl(f"https://www.google.com/s2/favicons?domain={domain}&sz=64"))
                        reply = self.network_manager.get(req)
                        reply.finished.connect(lambda r=reply, cf=cache_file: self._on_favicon(r, cf))

    def _enqueue_or_apply(self, cache_key: str, mode: str, source_path: str):
        pix = _PIXMAP_CACHE.get(cache_key)
        if pix is not None:
            self.icon_label.setText("")
            self.icon_label.setPixmap(pix)
            return
        self._pending_cache_key = cache_key
        win = self.window()
        if hasattr(win, "register_icon_waiter"):
            win.register_icon_waiter(cache_key, self)
        if self.icon_loader:
            self.icon_loader.enqueue(cache_key, mode, source_path)

    def apply_loaded_pixmap(self, pix: QPixmap):
        if not self._alive or pix.isNull():
            return
        try:
            self.icon_label.setText("")
            self.icon_label.setPixmap(pix)
        except RuntimeError:
            pass

    def _on_favicon(self, reply, cache_file: str):
        try:
            if reply.error() == QNetworkReply.NetworkError.NoError:
                img = QImage()
                img.loadFromData(reply.readAll())
                if not img.isNull():
                    pix = QPixmap.fromImage(img).scaled(
                        36, 36,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    _PIXMAP_CACHE[f"fav:{cache_file}"] = pix
                    pix.save(cache_file, "PNG")
                    if self._alive:
                        self.icon_label.setText("")
                        self.icon_label.setPixmap(pix)
        except RuntimeError:
            pass
        finally:
            try:
                reply.deleteLater()
            except RuntimeError:
                pass

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.launch()
        elif event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.pos())

    def launch(self):
        win = self.window()
        if self.mode == "music":
            if hasattr(win, "run_modal_dialog"):
                query = win.search_bar.text().strip()
                dlg = AlbumDialog(self.app_data, win.palette, player=win.yt_player, highlight_query=query, parent=win)
                win.run_modal_dialog(dlg)
            return

        if self.mode in ["local", "portable", "games", "notes"]:
            if self.app_data.get("is_admin"):
                target = self._resolve_path() or self.app_data.get("path", "")
                try:
                    res = ctypes.windll.shell32.ShellExecuteW(
                        None, "runas", target, None, os.path.expanduser("~"), 1
                    )
                    if res <= 32:
                        raise OSError(f"ShellExecuteW code {res}")
                    win.hide_launcher()
                except Exception as e:
                    QMessageBox.critical(win, "Erreur Élévation", f"Échec du lancement admin : {e}")
                return

            path = self._resolve_path()
            if path.lower().startswith("shell:appsfolder\\"):
                try:
                    os.startfile(path)
                    win.hide_launcher()
                except Exception as e:
                    QMessageBox.critical(win, "Erreur", f"Échec du lancement : {e}")
                return

            if not path or not os.path.exists(path):
                QMessageBox.warning(win, "Fichier introuvable", f"Chemin introuvable :\n{path}")
                return

            if path.lower().endswith(".lnk"):
                target = lnk_resolver.resolve_lnk(path)
                if target and os.path.exists(target):
                    try:
                        cwd = target if os.path.isdir(target) else os.path.dirname(target)
                        if os.path.isdir(target):
                            os.startfile(target)
                        else:
                            subprocess.Popen([target], cwd=cwd or None)
                        win.hide_launcher()
                        return
                    except Exception:
                        pass

            try:
                os.startfile(path)
                win.hide_launcher()
            except Exception as e:
                QMessageBox.critical(win, "Erreur", f"Échec du lancement : {e}")

        elif self.mode == "discover":
            url = self.app_data.get("url")
            if url:
                webbrowser.open(url)
                win.hide_launcher()
            elif hasattr(win, "run_modal_dialog"):
                dlg = DiscoverDetailDialog(self.app_data, win.palette, parent=win)
                win.run_modal_dialog(dlg)

    def _show_context_menu(self, pos):
        win = self.window()
        menu = QMenu(self)
        menu.setStyleSheet(build_menu_stylesheet(win.palette))

        admin_act = None
        open_loc_act = None
        copy_act = menu.addAction("📋  Copier les informations")

        if self.mode in ["local", "portable", "games", "notes", "music"]:
            admin_act = menu.addAction("⚡  Exécuter en administrateur")
            open_loc_act = menu.addAction("📂  Ouvrir l'emplacement")
            menu.addSeparator()

        hide_act = menu.addAction("👁️  Masquer l'application")

        act = menu.exec(self.mapToGlobal(pos))
        if act == copy_act:
            text = f"{self.app_data.get('name')} - {self.app_data.get('description', '')}"
            QApplication.clipboard().setText(text)
            win.show_toast("Informations copiées !")
        elif admin_act and act == admin_act:
            path = self._resolve_path()
            if path and os.path.exists(path):
                ctypes.windll.shell32.ShellExecuteW(None, "runas", path, None, os.path.dirname(path) or None, 1)
                win.hide_launcher()
        elif open_loc_act and act == open_loc_act:
            path = self._resolve_path()
            if path and os.path.exists(path):
                subprocess.Popen(f'explorer /select,"{path}"')
        elif act == hide_act:
            win.hide_app(self.app_data.get("name"))


# ======================================================================
# Settings Dialog (Modern Card-Based UI)
# ======================================================================
class SettingsDialog(QDialog):
    def __init__(self, config_mgr: ConfigManager, palette: dict, parent=None):
        super().__init__(parent)
        self.config_mgr = config_mgr
        self.palette = palette
        self.setWindowTitle("Paramètres du Launcher")
        self.resize(680, 700)
        self.setMinimumSize(580, 540)
        self.setStyleSheet(build_dialog_stylesheet(palette))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(14)

        # Header
        hdr_title = QLabel("⚙  Paramètres & Personnalisation")
        hdr_title.setObjectName("SettingsHeaderTitle")
        hdr_sub = QLabel("Configurez vos onglets, raccourcis globaux, thèmes et dossiers sources.")
        hdr_sub.setObjectName("SettingsHeaderSubtitle")
        layout.addWidget(hdr_title)
        layout.addWidget(hdr_sub)

        tabs = QTabWidget()
        layout.addWidget(tabs, 1)

        # 1. Onglets
        tab_page = QWidget()
        tab_vbox = QVBoxLayout(tab_page)
        tab_vbox.setContentsMargins(12, 12, 12, 12)
        tab_vbox.setSpacing(10)

        lbl = QLabel("Activez / désactivez les onglets et modifiez leur ordre d'affichage :")
        lbl.setStyleSheet(f"color: {palette['text_secondary']}; font-size: 9pt;")
        tab_vbox.addWidget(lbl)

        self.order_keys = list(self.config_mgr.tab_order)
        disabled_set = self.config_mgr.disabled_tabs
        labels = {t["key"]: f"{t['icon']}  {t['label']}" for t in DEFAULT_TABS}

        self.tab_container = QWidget()
        self.tab_container_layout = QVBoxLayout(self.tab_container)
        self.tab_container_layout.setContentsMargins(0, 0, 0, 0)
        self.tab_container_layout.setSpacing(6)

        self._refresh_tab_order_ui(disabled_set, labels)
        tab_vbox.addWidget(self.tab_container)
        tab_vbox.addStretch()
        tabs.addTab(self._create_scrollable_page(tab_page), "📑 Onglets")

        # 2. Apparence & Comportement
        app_page = QWidget()
        app_vbox = QVBoxLayout(app_page)
        app_vbox.setContentsMargins(12, 12, 12, 12)
        app_vbox.setSpacing(14)

        vis_card = QFrame()
        vis_card.setObjectName("SettingsCard")
        vis_form = QFormLayout(vis_card)
        vis_form.setContentsMargins(16, 14, 16, 14)
        vis_form.setSpacing(12)

        vis_title = QLabel("🎨  Interface & Thème")
        vis_title.setObjectName("SettingsSectionTitle")
        vis_form.addRow(vis_title)

        self.theme_combo = QComboBox()
        self.theme_combo.setFont(QFont("Segoe UI", 10))
        self.theme_combo.view().setFont(QFont("Segoe UI", 10))
        self.theme_combo.addItems(["dark", "oled", "light"])
        self.theme_combo.setCurrentText(self.config_mgr.config.get("theme", "dark"))
        vis_form.addRow("Thème :", self.theme_combo)

        op_row = QHBoxLayout()
        op_val = int(self.config_mgr.config.get("opacity", 0.98) * 100)
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(40, 100)
        self.opacity_slider.setValue(op_val)
        self.opacity_badge = QLabel(f"{op_val}%")
        self.opacity_badge.setObjectName("AccentBadge")
        self.opacity_badge.setFixedWidth(54)
        self.opacity_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.opacity_slider.valueChanged.connect(lambda v: self.opacity_badge.setText(f"{v}%"))
        op_row.addWidget(self.opacity_slider, 1)
        op_row.addWidget(self.opacity_badge)
        vis_form.addRow("Opacité :", op_row)

        self.top_check = QCheckBox("Garder la fenêtre toujours au premier plan")
        self.top_check.setChecked(self.config_mgr.config.get("always_on_top", True))
        vis_form.addRow("", self.top_check)
        app_vbox.addWidget(vis_card)

        sys_card = QFrame()
        sys_card.setObjectName("SettingsCard")
        sys_form = QFormLayout(sys_card)
        sys_form.setContentsMargins(16, 14, 16, 14)
        sys_form.setSpacing(12)

        sys_title = QLabel("⌨  Raccourci Global & Démarrage")
        sys_title.setObjectName("SettingsSectionTitle")
        sys_form.addRow(sys_title)

        hk_row = QHBoxLayout()
        self.hotkey_edit = QLineEdit(self.config_mgr.config.get("hotkey", "<cmd>+<space>"))
        self.hotkey_edit.setPlaceholderText("<cmd>+<space>")
        preset_win = QPushButton("Win+Espace")
        preset_win.clicked.connect(lambda: self.hotkey_edit.setText("<cmd>+<space>"))
        preset_alt = QPushButton("Alt+Espace")
        preset_alt.clicked.connect(lambda: self.hotkey_edit.setText("<alt>+<space>"))
        hk_row.addWidget(self.hotkey_edit, 1)
        hk_row.addWidget(preset_win)
        hk_row.addWidget(preset_alt)
        sys_form.addRow("Raccourci :", hk_row)

        self.startup_check = QCheckBox("Lancer automatiquement au démarrage de Windows (silencieux)")
        self.startup_check.setChecked(self._check_startup())
        sys_form.addRow("", self.startup_check)
        app_vbox.addWidget(sys_card)
        app_vbox.addStretch()

        tabs.addTab(self._create_scrollable_page(app_page), "🎨 Apparence")

        # 3. Emplacements & Base de données
        path_page = QWidget()
        path_vbox = QVBoxLayout(path_page)
        path_vbox.setContentsMargins(12, 12, 12, 12)
        path_vbox.setSpacing(12)

        roots_card = QFrame()
        roots_card.setObjectName("SettingsCard")
        path_form = QFormLayout(roots_card)
        path_form.setContentsMargins(16, 14, 16, 14)
        path_form.setSpacing(10)

        roots_title = QLabel("📁  Dossiers Sources & Fichiers")
        roots_title.setObjectName("SettingsSectionTitle")
        path_form.addRow(roots_title)

        roots = self.config_mgr.roots
        self.games_edit = self._add_path_row(path_form, "Dossier Jeux :", roots.get("games", ""), is_folder=True)
        self.port_edit = self._add_path_row(path_form, "Dossier Portable :", roots.get("portable", ""), is_folder=True)
        self.music_edit = self._add_path_row(path_form, "Dossier Musique :", roots.get("music", ""), is_folder=True)

        notes_dir = roots.get("doc_notes") or roots.get("notes", "")
        if notes_dir and os.path.isfile(notes_dir):
            notes_dir = os.path.dirname(notes_dir)
        self.notes_dir_edit = self._add_path_row(path_form, "Dossier Notes :", notes_dir, is_folder=True)

        discover_file = resolve_discover_file(roots.get("discover", ""), notes_dir)
        self.discover_edit = self._add_path_row(path_form, "Fichier Discover :", discover_file, is_folder=False)
        self.db_edit = self._add_path_row(path_form, "Base (apps.json) :", self.config_mgr.get_db_path(), is_folder=False)

        path_vbox.addWidget(roots_card)
        path_vbox.addStretch()
        tabs.addTab(self._create_scrollable_page(path_page), "📂 Emplacements")

        # 4. Applications Masquées
        hidden_page = QWidget()
        hidden_layout = QVBoxLayout(hidden_page)
        hidden_layout.setContentsMargins(12, 12, 12, 12)
        hidden_layout.setSpacing(10)
        self.hidden_list = QListWidget()
        for app in self.config_mgr.config.get("hidden_apps", []):
            self.hidden_list.addItem(app)
        hidden_layout.addWidget(self.hidden_list)

        unhide_btn = QPushButton("👁️  Réafficher l'application sélectionnée")
        unhide_btn.clicked.connect(self._unhide_selected)
        hidden_layout.addWidget(unhide_btn)

        tabs.addTab(self._create_scrollable_page(hidden_page), "👁️ Masquées")

        # Bottom Buttons
        bottom_layout = QHBoxLayout()
        save_btn = QPushButton("💾  Enregistrer et appliquer")
        save_btn.setObjectName("PrimaryActionBtn")
        save_btn.clicked.connect(self._save)

        close_btn = QPushButton("Annuler")
        close_btn.clicked.connect(self.reject)

        bottom_layout.addStretch()
        bottom_layout.addWidget(close_btn)
        bottom_layout.addWidget(save_btn)
        layout.addLayout(bottom_layout)

    def _create_scrollable_page(self, content_widget: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background: transparent; border: none;")
        scroll.setWidget(content_widget)
        return scroll

    def _add_path_row(self, form_layout, label: str, val: str, is_folder: bool = True) -> QLineEdit:
        line_edit = QLineEdit(val)
        btn = QPushButton("Parcourir…")
        btn.setFixedWidth(96)
        if is_folder:
            btn.clicked.connect(lambda: self._browse_dir(line_edit))
        else:
            btn.clicked.connect(lambda: self._browse_file(line_edit))

        row_layout = QHBoxLayout()
        row_layout.setSpacing(6)
        row_layout.addWidget(line_edit, 1)
        row_layout.addWidget(btn)
        form_layout.addRow(label, row_layout)
        return line_edit

    def _browse_dir(self, line_edit: QLineEdit):
        start = line_edit.text().strip()
        if start and not os.path.isdir(start):
            start = os.path.dirname(start)
        if not start or not os.path.exists(start):
            start = os.path.expanduser("~")
        d = QFileDialog.getExistingDirectory(self, "Sélectionner un dossier", start)
        if d:
            line_edit.setText(os.path.normpath(d))

    def _browse_file(self, line_edit: QLineEdit):
        start = line_edit.text().strip()
        if start and not os.path.exists(start):
            start = os.path.dirname(start)
        if not start or not os.path.exists(start):
            start = os.path.expanduser("~")
        f, _ = QFileDialog.getOpenFileName(
            self, "Sélectionner un fichier", start,
            "Fichiers pris en charge (*.json *.md *.txt);;Tous les fichiers (*)"
        )
        if f:
            line_edit.setText(os.path.normpath(f))

    def _refresh_tab_order_ui(self, disabled_set, labels):
        while self.tab_container_layout.count():
            item = self.tab_container_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        self.tab_checkboxes = {}
        for key in self.order_keys:
            if key not in labels:
                continue
            row = QFrame()
            row.setObjectName("TabOrderRow")
            h = QHBoxLayout(row)
            h.setContentsMargins(12, 8, 10, 8)

            cb = QCheckBox(labels[key])
            cb.setChecked(key not in disabled_set)
            self.tab_checkboxes[key] = cb
            h.addWidget(cb)
            h.addStretch()

            up_btn = QPushButton("▲")
            up_btn.setFixedSize(30, 28)
            up_btn.clicked.connect(lambda ch, k=key: self._move_tab(k, -1))
            down_btn = QPushButton("▼")
            down_btn.setFixedSize(30, 28)
            down_btn.clicked.connect(lambda ch, k=key: self._move_tab(k, 1))

            h.addWidget(up_btn)
            h.addWidget(down_btn)
            self.tab_container_layout.addWidget(row)

    def _move_tab(self, key, direction):
        idx = self.order_keys.index(key)
        new_idx = idx + direction
        if 0 <= new_idx < len(self.order_keys):
            self.order_keys[idx], self.order_keys[new_idx] = self.order_keys[new_idx], self.order_keys[idx]
            disabled = {k for k, cb in self.tab_checkboxes.items() if not cb.isChecked()}
            labels = {t["key"]: f"{t['icon']}  {t['label']}" for t in DEFAULT_TABS}
            self._refresh_tab_order_ui(disabled, labels)

    def _unhide_selected(self):
        row = self.hidden_list.currentRow()
        if row >= 0:
            item = self.hidden_list.takeItem(row)
            hidden = self.config_mgr.config.get("hidden_apps", [])
            if item.text() in hidden:
                hidden.remove(item.text())

    def _startup_dir(self) -> str:
        return os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")

    def _check_startup(self) -> bool:
        sdir = self._startup_dir()
        return (
            os.path.exists(os.path.join(sdir, "Universal-Launcher.lnk"))
            or os.path.exists(os.path.join(sdir, "Universal-Launcher.bat"))
        )

    def _set_startup(self, enable: bool):
        startup_dir = self._startup_dir()
        lnk_file = os.path.join(startup_dir, "Universal-Launcher.lnk")
        legacy_bat = os.path.join(startup_dir, "Universal-Launcher.bat")
        try:
            if os.path.exists(legacy_bat):
                os.remove(legacy_bat)
            if enable:
                os.makedirs(startup_dir, exist_ok=True)
                app_dir = os.path.dirname(os.path.abspath(__file__))
                script_path = os.path.join(app_dir, "Launcher.py")
                py_dir = os.path.dirname(sys.executable)
                pyw = os.path.join(py_dir, "pythonw.exe")
                if not os.path.exists(pyw):
                    pyw = sys.executable

                import win32com.client
                shell = win32com.client.Dispatch("WScript.Shell")
                shortcut = shell.CreateShortcut(lnk_file)
                shortcut.TargetPath = pyw
                shortcut.Arguments = f'"{script_path}"'
                shortcut.WorkingDirectory = app_dir
                shortcut.WindowStyle = 7
                shortcut.Description = "Universal Windows Launcher"
                shortcut.Save()
            else:
                if os.path.exists(lnk_file):
                    os.remove(lnk_file)
        except Exception as e:
            print(f"Erreur configuration démarrage Windows : {e}")

    def _save(self):
        cfg = self.config_mgr.config
        cfg["theme"] = self.theme_combo.currentText()
        self._set_startup(self.startup_check.isChecked())
        cfg["opacity"] = self.opacity_slider.value() / 100.0
        cfg["always_on_top"] = self.top_check.isChecked()
        cfg["hotkey"] = self.hotkey_edit.text().strip() or "<cmd>+<space>"

        roots = cfg.setdefault("roots", {})
        roots["games"] = self.games_edit.text().strip()
        roots["portable"] = self.port_edit.text().strip()
        roots["music"] = self.music_edit.text().strip()
        notes_dir = self.notes_dir_edit.text().strip()
        roots["notes"] = notes_dir
        roots["doc_notes"] = notes_dir
        roots["discover"] = self.discover_edit.text().strip()

        new_db = self.db_edit.text().strip()
        if new_db:
            self.config_mgr.set_db_path(new_db)

        disabled = [k for k, cb in self.tab_checkboxes.items() if not cb.isChecked()]
        cfg["tabs"] = {
            "order": self.order_keys,
            "disabled": disabled
        }

        self.config_mgr.save()
        parent_ref = self.parent()
        self.accept()
        if parent_ref and hasattr(parent_ref, "reload_application"):
            QTimer.singleShot(40, parent_ref.reload_application)


# ======================================================================
# Add App Dialog
# ======================================================================
class AddAppDialog(QDialog):
    def __init__(self, config_mgr: ConfigManager, palette: dict, parent=None):
        super().__init__(parent)
        self.config_mgr = config_mgr
        self.palette = palette
        self.setWindowTitle("Ajouter une application ou découverte")
        self.setFixedSize(460, 390)
        self.setStyleSheet(build_dialog_stylesheet(palette))

        form = QFormLayout(self)
        form.setContentsMargins(20, 20, 20, 20)
        form.setSpacing(12)

        self.type_combo = QComboBox()
        self.type_combo.setFont(QFont("Segoe UI", 10))
        self.type_combo.view().setFont(QFont("Segoe UI", 10))
        self.type_combo.addItems(["portable", "games", "local", "discover"])
        form.addRow("Type :", self.type_combo)

        self.name_edit = QLineEdit()
        form.addRow("Nom :", self.name_edit)

        path_h = QHBoxLayout()
        self.path_edit = QLineEdit()
        browse_btn = QPushButton("Parcourir…")
        browse_btn.setFixedWidth(96)
        browse_btn.clicked.connect(self._browse)
        path_h.addWidget(self.path_edit, 1)
        path_h.addWidget(browse_btn)
        form.addRow("Chemin / URL :", path_h)

        self.cat_edit = QLineEdit()
        self.cat_edit.setPlaceholderText("ex: Utilitaires, Audio, etc.")
        form.addRow("Catégorie :", self.cat_edit)

        self.desc_edit = QLineEdit()
        form.addRow("Description :", self.desc_edit)

        btn_layout = QHBoxLayout()
        add_btn = QPushButton("✚  Ajouter")
        add_btn.setObjectName("PrimaryActionBtn")
        add_btn.clicked.connect(self._add)
        btn_layout.addStretch()
        btn_layout.addWidget(add_btn)
        form.addRow(btn_layout)

    def _browse(self):
        f, _ = QFileDialog.getOpenFileName(self, "Choisir un exécutable", "", "Exécutables (*.exe *.lnk);;Tous (*)")
        if f:
            self.path_edit.setText(os.path.normpath(f))
            if not self.name_edit.text():
                self.name_edit.setText(os.path.splitext(os.path.basename(f))[0])

    def _add(self):
        app_type = self.type_combo.currentText()
        name = self.name_edit.text().strip()
        path = self.path_edit.text().strip()
        cat = self.cat_edit.text().strip() or "Autres"
        desc = self.desc_edit.text().strip()

        if not name:
            QMessageBox.warning(self, "Champ manquant", "Le nom est requis.")
            return

        if app_type == "discover":
            notes_dir = self.config_mgr.roots.get("doc_notes") or self.config_mgr.roots.get("notes", "")
            discover_path = resolve_discover_file(self.config_mgr.roots.get("discover", ""), notes_dir)
            if discover_path:
                nm = NoteManager(discover_path)
                full_desc = f"{desc} {path}".strip() if (desc and path) else (desc or path)
                nm.add_note(name, full_desc, category=cat)
        else:
            entry = {
                "name": name,
                "path": path,
                "category": cat,
                "description": desc,
                "is_scanned": False,
                "type": app_type
            }
            self.config_mgr.data.setdefault(app_type, []).append(entry)
            self.config_mgr.save()

        parent_ref = self.parent()
        self.accept()
        if parent_ref and hasattr(parent_ref, "reload_application"):
            QTimer.singleShot(40, parent_ref.reload_application)


# ======================================================================
# Main Search Launcher Window
# ======================================================================
class SearchLauncher(QMainWindow):
    def __init__(self):
        super().__init__()
        self.config_mgr = ConfigManager()
        self.palette = get_palette(self.config_mgr.config.get("theme", "dark"))
        self.network_manager = QNetworkAccessManager(self)

        self._artist_lock = None         # Lowercase locked artist name (exact)
        self._artist_lock_display = ""
        self._all_cards: list[AppCard] = []
        self._active_card: AppCard | None = None
        self._active_card_idx = -1
        self._populated_tabs: set[str] = set()
        self._lazy_tab_queue: list[str] = []
        self._tab_filter_state: dict[str, tuple] = {}
        self._note_text_cache: dict[str, tuple[float, int, str]] = {}
        self._icon_waiters: dict[str, list[AppCard]] = {}
        self._modal_open = False
        self._last_show_ts = 0.0
        self._current_always_on_top = bool(self.config_mgr.config.get("always_on_top", True))
        self._current_hotkey = self.config_mgr.config.get("hotkey", "<cmd>+<space>")

        # Background Icon Loader
        self.icon_loader = IconLoaderWorker(self)
        self.icon_loader.icon_ready.connect(self._on_icon_ready)

        # Embedded Headless YouTube / Local Audio Player
        self.yt_player = YouTubeAudioPlayer(self)
        self.yt_player.search_started.connect(self._on_yt_search_started)
        self.yt_player.track_loaded.connect(self._on_yt_track_loaded)
        self.yt_player.playback_error.connect(self._on_yt_error)
        self.yt_player.progress_updated.connect(self._on_yt_progress)
        self.yt_player.state_changed.connect(self._on_yt_state)

        # Window Flags & Attributes
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.Tool |
            (Qt.WindowType.WindowStaysOnTopHint if self._current_always_on_top else Qt.WindowType.Widget)
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        screen = QApplication.primaryScreen().geometry()
        x = (screen.width() - WINDOW_WIDTH) // 2
        y = (screen.height() - WINDOW_HEIGHT) // 3
        self.setGeometry(x, y, WINDOW_WIDTH, WINDOW_HEIGHT)

        # Central Widget & Styling
        self.central_widget = QWidget(self)
        self.central_widget.setObjectName("CentralWidget")
        self.setCentralWidget(self.central_widget)

        self.main_layout = QVBoxLayout(self.central_widget)
        self.main_layout.setContentsMargins(18, 16, 18, 12)
        self.main_layout.setSpacing(10)

        # Build UI
        self._build_header()
        self._build_tabs()
        self._build_youtube_bar()
        self._build_footer()
        self._apply_theme()

        # Global app-level event filter for instant Ctrl+Tab / Escape without QTabWidget conflicts
        QApplication.instance().installEventFilter(self)

        # Initial data load & populate active tab immediately
        self.reload_application()

        # Pre-create native HWND so first Win+Space show is instantaneous (< 20 ms)
        self.winId()
        self.ensurePolished()

        # System Tray
        self._setup_system_tray()

        # Single-Instance IPC Server
        self._setup_ipc_server()

        # Global Win32 Hotkey Listener
        self.hotkey_worker = HotkeyWorker(self._current_hotkey)
        self.hotkey_worker.hotkey_pressed.connect(self.toggle_visibility)
        self.hotkey_worker.start()

        QApplication.instance().aboutToQuit.connect(self._cleanup)

    def _build_header(self):
        header_layout = QHBoxLayout()
        header_layout.setSpacing(8)

        self.search_bar = QLineEdit()
        self.search_bar.setPlaceholderText("🔍  Rechercher des applications, jeux, musiques, notes...")
        self.search_bar.textChanged.connect(self._on_search_text_changed)
        self.search_bar.returnPressed.connect(self._on_return_pressed)
        self.search_bar.installEventFilter(self)
        header_layout.addWidget(self.search_bar, 1)

        self.artist_badge = QPushButton()
        self.artist_badge.setObjectName("ArtistBadge")
        self.artist_badge.setFixedHeight(34)
        self.artist_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.artist_badge.setToolTip("Cliquer pour retirer le filtre d'artiste")
        self.artist_badge.clicked.connect(self._clear_artist_lock)
        self.artist_badge.hide()
        header_layout.addWidget(self.artist_badge)

        self.yt_fallback_btn = QPushButton("▶ YouTube")
        self.yt_fallback_btn.setObjectName("ArtistBadge")
        self.yt_fallback_btn.setFixedHeight(34)
        self.yt_fallback_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.yt_fallback_btn.setToolTip("Lancer la recherche audio YouTube sans pub")
        self.yt_fallback_btn.clicked.connect(lambda: self.yt_player.play_youtube_search(self.search_bar.text().strip()))
        self.yt_fallback_btn.hide()
        header_layout.addWidget(self.yt_fallback_btn)

        self.add_btn = QPushButton("+")
        self.add_btn.setObjectName("HeaderActionBtn")
        self.add_btn.setFixedSize(36, 36)
        self.add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_btn.setToolTip("Ajouter une application ou découverte")
        self.add_btn.clicked.connect(self._open_add_app)
        header_layout.addWidget(self.add_btn)

        self.settings_btn = QPushButton("⚙")
        self.settings_btn.setObjectName("HeaderActionBtn")
        self.settings_btn.setFixedSize(36, 36)
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.setToolTip("Paramètres et personnalisation")
        self.settings_btn.clicked.connect(self._open_settings)
        header_layout.addWidget(self.settings_btn)

        self.main_layout.addLayout(header_layout)

    def _build_tabs(self):
        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.main_layout.addWidget(self.tabs, 1)

    def _build_youtube_bar(self):
        self.yt_bar = QFrame()
        self.yt_bar.setObjectName("YouTubePlayerBar")
        self.yt_bar.setFixedHeight(44)
        bar_layout = QHBoxLayout(self.yt_bar)
        bar_layout.setContentsMargins(12, 4, 12, 4)
        bar_layout.setSpacing(10)

        self.yt_play_btn = QPushButton("⏸")
        self.yt_play_btn.setObjectName("YtControlBtn")
        self.yt_play_btn.setFixedSize(32, 30)
        self.yt_play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.yt_play_btn.clicked.connect(self.yt_player.toggle_pause)
        bar_layout.addWidget(self.yt_play_btn)

        self.yt_title_lbl = QLabel("Lecture audio...")
        self.yt_title_lbl.setObjectName("YtTitleLabel")
        self.yt_title_lbl.setMinimumWidth(180)
        self.yt_title_lbl.setMaximumWidth(320)
        bar_layout.addWidget(self.yt_title_lbl)

        self.yt_slider = QSlider(Qt.Orientation.Horizontal)
        self.yt_slider.setObjectName("YtSlider")
        self.yt_slider.setRange(0, 0)
        self._yt_seeking = False
        self.yt_slider.sliderPressed.connect(lambda: setattr(self, "_yt_seeking", True))
        self.yt_slider.sliderReleased.connect(self._on_yt_seek_released)
        bar_layout.addWidget(self.yt_slider, 1)

        self.yt_dur_lbl = QLabel("00:00 / 00:00")
        self.yt_dur_lbl.setObjectName("YtDurationLabel")
        self.yt_dur_lbl.setFixedWidth(105)
        self.yt_dur_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        bar_layout.addWidget(self.yt_dur_lbl)

        self.yt_stop_btn = QPushButton("⏹")
        self.yt_stop_btn.setObjectName("YtControlBtn")
        self.yt_stop_btn.setFixedSize(32, 30)
        self.yt_stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.yt_stop_btn.setToolTip("Arrêter la lecture")
        self.yt_stop_btn.clicked.connect(self.yt_player.stop)
        bar_layout.addWidget(self.yt_stop_btn)

        self.yt_bar.hide()
        self.main_layout.addWidget(self.yt_bar)

    def _build_footer(self):
        footer_layout = QHBoxLayout()
        footer_layout.setContentsMargins(6, 0, 6, 0)

        self.count_label = QLabel("0 éléments")
        self.count_label.setObjectName("FooterCountLabel")

        self.hint_label = QLabel("Entrée pour lancer  ·  Ctrl+Tab onglets  ·  Échap pour fermer")
        self.hint_label.setObjectName("FooterHintLabel")

        footer_layout.addWidget(self.count_label)
        footer_layout.addStretch()
        footer_layout.addWidget(self.hint_label)
        self.main_layout.addLayout(footer_layout)

    def _apply_theme(self):
        self.palette = get_palette(self.config_mgr.config.get("theme", "dark"))
        QApplication.instance().setPalette(build_qt_palette(self.palette))
        self.central_widget.setStyleSheet(build_app_stylesheet(self.palette))
        self.setWindowOpacity(self.config_mgr.config.get("opacity", 0.98))
        if hasattr(self, "tray_menu") and self.tray_menu:
            self.tray_menu.setStyleSheet(build_menu_stylesheet(self.palette))

    def _setup_system_tray(self):
        self.tray_icon = QSystemTrayIcon(self)
        icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico")
        if os.path.exists(icon_path):
            self.tray_icon.setIcon(QIcon(icon_path))
        else:
            self.tray_icon.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))

        self.tray_menu = QMenu()
        self.tray_menu.setStyleSheet(build_menu_stylesheet(self.palette))
        show_action = self.tray_menu.addAction("Afficher le Launcher")
        show_action.triggered.connect(self.show_launcher)
        settings_action = self.tray_menu.addAction("Paramètres")
        settings_action.triggered.connect(self._open_settings)
        self.tray_menu.addSeparator()
        quit_action = self.tray_menu.addAction("Quitter")
        quit_action.triggered.connect(QApplication.instance().quit)

        self.tray_icon.setContextMenu(self.tray_menu)
        self.tray_icon.activated.connect(
            lambda reason: self.toggle_visibility() if reason == QSystemTrayIcon.ActivationReason.Trigger else None
        )
        self.tray_icon.show()

    def _setup_ipc_server(self):
        QLocalServer.removeServer(IPC_SERVER_NAME)
        self._ipc_server = QLocalServer(self)
        self._ipc_server.newConnection.connect(self._on_ipc_connection)
        self._ipc_server.listen(IPC_SERVER_NAME)

    def _on_ipc_connection(self):
        while self._ipc_server.hasPendingConnections():
            sock = self._ipc_server.nextPendingConnection()
            if sock:
                sock.readyRead.connect(lambda s=sock: self._read_ipc_socket(s))

    def _read_ipc_socket(self, sock: QLocalSocket):
        data = bytes(sock.readAll()).decode("utf-8", errors="ignore")
        sock.close()
        sock.deleteLater()
        if "SHOW" in data:
            self.show_launcher()

    def register_icon_waiter(self, cache_key: str, card: AppCard):
        self._icon_waiters.setdefault(cache_key, []).append(card)

    def _on_icon_ready(self, cache_key: str, qimage: QImage):
        if qimage is None or qimage.isNull():
            self._icon_waiters.pop(cache_key, None)
            return
        pix = QPixmap.fromImage(qimage)
        _PIXMAP_CACHE[cache_key] = pix
        waiters = self._icon_waiters.pop(cache_key, [])
        for card in waiters:
            card.apply_loaded_pixmap(pix)

    def reload_application(self):
        self._apply_theme()

        # Check runtime flag/hotkey updates from Settings
        want_top = bool(self.config_mgr.config.get("always_on_top", True))
        if want_top != self._current_always_on_top:
            was_visible = self.isVisible()
            self._current_always_on_top = want_top
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, want_top)
            if was_visible:
                self.show_launcher()

        new_hk = self.config_mgr.config.get("hotkey", "<cmd>+<space>")
        if hasattr(self, "hotkey_worker") and new_hk != self._current_hotkey:
            self._current_hotkey = new_hk
            self.hotkey_worker.update_hotkey(new_hk)

        # Clear stale widget pointers BEFORE clearing tabs
        for card in self._all_cards:
            card.mark_deleted()
        self._all_cards = []
        self._active_card = None
        self._active_card_idx = -1
        self._icon_waiters.clear()
        self._populated_tabs.clear()
        self._tab_filter_state.clear()
        self._lazy_tab_queue.clear()

        self._artist_lock = None
        self._artist_lock_display = ""
        self.artist_badge.hide()
        self.yt_fallback_btn.hide()
        self.search_bar.blockSignals(True)
        self.search_bar.clear()
        self.search_bar.blockSignals(False)

        roots = self.config_mgr.roots
        data = self.config_mgr.data

        # 1. Games
        data["games"] = [item for item in data.get("games", []) if not item.get("is_scanned", False)]
        if roots.get("games") and os.path.exists(roots["games"]):
            for g in scanner.scan_games(roots["games"]):
                g["is_scanned"] = True
                data["games"].append(g)

        # 2. Portable
        data["portable"] = [item for item in data.get("portable", []) if not item.get("is_scanned", False)]
        if roots.get("portable") and os.path.exists(roots["portable"]):
            for p in scanner.scan_portable_apps(roots["portable"]):
                p["is_scanned"] = True
                data["portable"].append(p)

        # 3. Local
        data["local"] = [item for item in data.get("local", []) if not item.get("is_scanned", False)]
        for l_item in scanner.scan_local():
            l_item["is_scanned"] = True
            data["local"].append(l_item)

        # 4. Discover (Markdown categories)
        notes_dir = roots.get("doc_notes") or roots.get("notes", "")
        if notes_dir and os.path.isfile(notes_dir):
            notes_dir = os.path.dirname(notes_dir)
        discover_path = resolve_discover_file(roots.get("discover", ""), notes_dir)
        if discover_path and os.path.exists(discover_path):
            nm = NoteManager(discover_path)
            data["discover"] = nm.read_notes()
            for a in data["discover"]:
                a["is_scanned"] = True
        else:
            data["discover"] = []

        # 5. Music (Differential cache scan)
        if roots.get("music") and os.path.exists(roots["music"]):
            cache_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache")
            data["music"] = scanner.scan_music(roots["music"], cache_dir=cache_dir)
            for m in data["music"]:
                m["is_scanned"] = True
        else:
            data["music"] = []

        # 6. Notes files
        if notes_dir and os.path.exists(notes_dir) and os.path.isdir(notes_dir):
            data["notes"] = scanner.scan_notes_files(notes_dir)
            for d in data["notes"]:
                d["is_scanned"] = True
        else:
            data["notes"] = []

        self._setup_tab_pages()

    def _setup_tab_pages(self):
        current_idx = self.tabs.currentIndex()

        self.tabs.blockSignals(True)
        while self.tabs.count() > 0:
            old_w = self.tabs.widget(0)
            self.tabs.removeTab(0)
            if old_w:
                for card in old_w.findChildren(AppCard):
                    card.mark_deleted()
                old_w.deleteLater()

        self.tab_map = {}

        order = self.config_mgr.tab_order
        disabled = self.config_mgr.disabled_tabs
        label_map = {t["key"]: f"{t['icon']} {t['label']}" for t in DEFAULT_TABS}
        active_keys = [k for k in order if k not in disabled and k in label_map]

        for key in active_keys:
            page = QWidget()
            page.setProperty("tab_key", key)
            page.setStyleSheet("background: transparent;")
            page_layout = QVBoxLayout(page)
            page_layout.setContentsMargins(0, 0, 0, 0)

            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setStyleSheet("background: transparent; border: none;")

            content = QWidget()
            content.setStyleSheet("background: transparent;")
            grid = QVBoxLayout(content)
            grid.setContentsMargins(0, 4, 6, 4)
            grid.setSpacing(6)

            scroll.setWidget(content)
            page_layout.addWidget(scroll)

            self.tabs.addTab(page, label_map[key])
            self.tab_map[key] = {
                "page": page,
                "content": content,
                "grid": grid,
                "cards": [],
                "cat_groups": [],
            }

        self.tabs.blockSignals(False)

        target_idx = current_idx if (0 <= current_idx < self.tabs.count()) else 0
        if self.tabs.count() > 0:
            self.tabs.setCurrentIndex(target_idx)
            first_key = self._get_current_tab_key()
            if first_key:
                self._populate_tab(first_key)
                self._lazy_tab_queue = [k for k in active_keys if k != first_key]
                QTimer.singleShot(25, self._populate_next_lazy_tab)
            self._update_active_tab_state()
            self._filter_current_tab()

    def _populate_next_lazy_tab(self):
        if not self._lazy_tab_queue:
            return
        next_key = self._lazy_tab_queue.pop(0)
        if next_key in self.tab_map and next_key not in self._populated_tabs:
            self._populate_tab(next_key)
        if self._lazy_tab_queue:
            QTimer.singleShot(20, self._populate_next_lazy_tab)

    def _populate_tab(self, key: str):
        if key in self._populated_tabs or key not in self.tab_map:
            return

        tab_info = self.tab_map[key]
        content = tab_info["content"]
        grid = tab_info["grid"]
        roots = self.config_mgr.roots
        hidden_apps = set(self.config_mgr.config.get("hidden_apps", []))

        items = [item for item in self.config_mgr.data.get(key, []) if item.get("name") not in hidden_apps]
        content.setUpdatesEnabled(False)
        try:
            cards, cat_groups = self._create_categorized_cards(grid, items, mode=key, roots=roots)
        finally:
            content.setUpdatesEnabled(True)

        tab_info["cards"] = cards
        tab_info["cat_groups"] = cat_groups
        self._populated_tabs.add(key)

    def _create_categorized_cards(self, layout: QVBoxLayout, items: list, mode: str, roots: dict) -> tuple[list[AppCard], list[tuple]]:
        cards = []
        cat_groups = []
        categories = {}
        cat_order = {}
        for item in items:
            cat = item.get("category", "Général")
            categories.setdefault(cat, []).append(item)
            if cat not in cat_order:
                cat_order[cat] = item.get("category_index", len(cat_order))

        if mode == "discover":
            sorted_cats = sorted(categories.keys(), key=lambda k: cat_order.get(k, 9999))
        else:
            sorted_cats = sorted(categories.keys(), key=lambda k: (0 if k in ["Système (Admin)", "Local", "Autres Apps"] else 1, k.lower()))

        for cat_name in sorted_cats:
            cat_header = QLabel(cat_name)
            cat_header.setObjectName("CategoryHeader")
            layout.addWidget(cat_header)

            row_container = QWidget()
            row_container.setStyleSheet("background: transparent;")
            grid = QGridLayout(row_container)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(8)

            row, col = 0, 0
            group_cards = []
            for app in sorted(categories[cat_name], key=lambda x: x.get("name", "").lower()):
                card = AppCard(
                    app, mode,
                    roots=roots,
                    network_manager=self.network_manager,
                    icon_loader=self.icon_loader,
                )
                grid.addWidget(card, row, col)
                cards.append(card)
                group_cards.append(card)
                col += 1
                if col > 2:
                    col = 0
                    row += 1

            layout.addWidget(row_container)
            cat_groups.append((cat_header, row_container, group_cards))

        layout.addStretch()
        return cards, cat_groups

    def _on_tab_changed(self, idx: int):
        self._clear_artist_lock(refilter=False)
        curr_key = self._get_current_tab_key()
        if curr_key and curr_key not in self._populated_tabs:
            self._populate_tab(curr_key)
        self._update_active_tab_state()

        # Skip heavy DOM relayout if search is empty and tab was already unfiltered
        query = self.search_bar.text().strip().lower()
        desired_state = (query, self._artist_lock)
        if self._tab_filter_state.get(curr_key) != desired_state:
            self._filter_current_tab()
        else:
            visible_count = sum(1 for c in self._all_cards if not c.isHidden())
            self.count_label.setText(f"{visible_count} élément{'s' if visible_count > 1 else ''}")
            self.yt_fallback_btn.setVisible(curr_key == "music" and bool(query) and visible_count == 0)

    def _update_active_tab_state(self):
        curr_key = self._get_current_tab_key()
        tab_info = self.tab_map.get(curr_key, {})
        self._all_cards = tab_info.get("cards", [])
        self._set_active_card(-1)
        visible_count = sum(1 for c in self._all_cards if not c.isHidden())
        self.count_label.setText(f"{visible_count} élément{'s' if visible_count > 1 else ''}")

        if curr_key == "music":
            self.hint_label.setText("Tab verrouille l'artiste  ·  Entrée sur vide = YouTube sans pub")
            if not self._artist_lock:
                self.search_bar.setPlaceholderText("🎵  Titre, album ou artiste (Tab pour verrouiller l'artiste)...")
        elif curr_key == "notes":
            self.hint_label.setText("Préfixez par '.' (.mot) pour chercher dans le contenu des notes")
            self.search_bar.setPlaceholderText("📝  Rechercher un fichier note ou .texte pour chercher dedans...")
        else:
            self.hint_label.setText("Entrée pour lancer  ·  Ctrl+Tab onglets  ·  Échap pour fermer")
            self.search_bar.setPlaceholderText("🔍  Rechercher des applications, jeux, musiques, notes...")

    def _get_current_tab_key(self) -> str:
        current_widget = self.tabs.currentWidget()
        if current_widget:
            key = current_widget.property("tab_key")
            if key:
                return key
        idx = self.tabs.currentIndex()
        if idx < 0:
            return ""
        active_keys = [k for k in self.config_mgr.tab_order if k not in self.config_mgr.disabled_tabs and k in self.tab_map]
        return active_keys[idx] if idx < len(active_keys) else ""

    # ==================================================================
    # Search, Notes In-File Search & Music Tabulation Locking
    # ==================================================================
    def _on_search_text_changed(self, _text: str):
        self._filter_current_tab()

    def _get_note_content(self, file_path: str) -> str:
        if not file_path or not os.path.isfile(file_path):
            return ""
        try:
            st = os.stat(file_path)
            cached = self._note_text_cache.get(file_path)
            if cached and cached[0] == st.st_mtime and cached[1] == st.st_size:
                return cached[2]
            raw = scanner.extract_note_text(file_path)
            self._note_text_cache[file_path] = (st.st_mtime, st.st_size, raw)
            return raw
        except OSError:
            return ""

    def _filter_current_tab(self):
        raw_text = self.search_bar.text().strip()
        text = raw_text.lower()
        tokens = text.split()
        curr_key = self._get_current_tab_key()
        tab_info = self.tab_map.get(curr_key, {})
        content = tab_info.get("content")
        visible_count = 0

        if content:
            content.setUpdatesEnabled(False)
        try:
            is_note_content_search = (curr_key == "notes" and text.startswith("."))
            note_query = text[1:].strip() if is_note_content_search else ""

            for card in self._all_cards:
                match = False

                if curr_key == "music":
                    if self._artist_lock and card._search_cat != self._artist_lock:
                        if not card.isHidden():
                            card.setVisible(False)
                        continue
                    if not tokens:
                        match = True
                    else:
                        match = all(tok in card._search_blob for tok in tokens)

                elif is_note_content_search:
                    if not note_query:
                        card.set_temp_snippet(None)
                        match = True
                    else:
                        file_path = card._resolve_path()
                        full_raw = self._get_note_content(file_path)
                        low_raw = full_raw.lower()
                        pos = low_raw.find(note_query)
                        if pos != -1:
                            match = True
                            start = max(0, pos - 22)
                            end = min(len(full_raw), pos + 65)
                            snippet = full_raw[start:end].replace("\n", " ").replace("\r", "").strip()
                            card.set_temp_snippet(f"↳ …{snippet}…")
                        else:
                            card.set_temp_snippet(None)
                            match = False
                else:
                    if curr_key == "notes":
                        card.set_temp_snippet(None)
                    if not tokens:
                        match = True
                    else:
                        match = all(tok in card._search_blob for tok in tokens)

                if card.isHidden() == match:
                    card.setVisible(match)
                if match:
                    visible_count += 1

            for cat_header, row_container, group_cards in tab_info.get("cat_groups", []):
                has_visible = any(not c.isHidden() for c in group_cards)
                if cat_header.isHidden() == has_visible:
                    cat_header.setVisible(has_visible)
                    row_container.setVisible(has_visible)
        finally:
            if content:
                content.setUpdatesEnabled(True)

        self._tab_filter_state[curr_key] = (text, self._artist_lock)

        if curr_key == "notes" and text.startswith(".") and text[1:].strip():
            self.count_label.setText(f"{visible_count} note{'s' if visible_count > 1 else ''} contenant \"{text[1:].strip()}\"")
        else:
            self.count_label.setText(f"{visible_count} élément{'s' if visible_count > 1 else ''}")

        self.yt_fallback_btn.setVisible(curr_key == "music" and bool(raw_text) and visible_count == 0)
        self._set_active_card(-1)

    def _handle_tab_key(self) -> bool:
        curr_key = self._get_current_tab_key()
        if curr_key != "music":
            return False

        for card in self._all_cards:
            if not card.isHidden():
                artist = card.app_data.get("category", "")
                if artist:
                    if self._artist_lock == artist.lower():
                        # Already locked on this artist: keep current search text intact
                        self.search_bar.setFocus()
                        return True
                    self._lock_artist(artist)
                    return True
        return False

    def _lock_artist(self, artist: str):
        self._artist_lock = artist.lower()
        self._artist_lock_display = artist
        self.artist_badge.setText(f"🎤 {artist}  ✕")
        self.artist_badge.show()
        self.search_bar.blockSignals(True)
        self.search_bar.clear()
        self.search_bar.blockSignals(False)
        self.search_bar.setPlaceholderText(f"🎵  Rechercher dans les titres de {artist}...")
        self.search_bar.setFocus()
        self._filter_current_tab()

    def _clear_artist_lock(self, refilter: bool = True):
        if self._artist_lock:
            self._artist_lock = None
            self._artist_lock_display = ""
            self.artist_badge.hide()
            if self._get_current_tab_key() == "music":
                self.search_bar.setPlaceholderText("🎵  Titre, album ou artiste (Tab pour verrouiller l'artiste)...")
            if refilter:
                self._filter_current_tab()

    # ==================================================================
    # YouTube Headless Audio Player Callbacks (Main GUI Thread)
    # ==================================================================
    def _on_yt_search_started(self, query: str):
        self.yt_bar.show()
        self.yt_title_lbl.setText(f"⏳ Recherche YouTube : {query}…")
        self.yt_dur_lbl.setText("--:-- / --:--")
        self.yt_slider.setRange(0, 0)
        self.yt_play_btn.setText("⏳")

    def _on_yt_track_loaded(self, track: dict):
        self.yt_bar.show()
        title = track.get("title", "Audio")
        self.yt_title_lbl.setText(f"▶ {title}")
        self.yt_title_lbl.setToolTip(f"{title}\n{track.get('uploader', '')}")
        dur_ms = int(float(track.get("duration") or 0) * 1000)
        if dur_ms > 0:
            self.yt_slider.setRange(0, dur_ms)
            self.yt_dur_lbl.setText(f"00:00 / {format_duration(dur_ms / 1000.0)}")
        self.yt_play_btn.setText("⏸")

    def _on_yt_progress(self, pos_ms: int, dur_ms: int):
        if dur_ms > 0 and self.yt_slider.maximum() != dur_ms:
            self.yt_slider.setRange(0, dur_ms)
        if not self._yt_seeking:
            self.yt_slider.setValue(max(0, pos_ms))
        pos_str = format_duration(pos_ms / 1000.0)
        dur_str = format_duration(dur_ms / 1000.0) if dur_ms > 0 else "--:--"
        self.yt_dur_lbl.setText(f"{pos_str} / {dur_str}")

    def _on_yt_state(self, state: str):
        if state == "playing":
            self.yt_play_btn.setText("⏸")
            self.yt_bar.show()
        elif state == "paused":
            self.yt_play_btn.setText("▶")
        elif state == "stopped":
            self.yt_play_btn.setText("▶")

    def _on_yt_error(self, message: str):
        self.show_toast(message)
        if not self.yt_player.is_active():
            self.yt_bar.hide()

    def _on_yt_seek_released(self):
        self._yt_seeking = False
        self.yt_player.seek_ms(self.yt_slider.value())

    def _on_return_pressed(self):
        curr_key = self._get_current_tab_key()
        query = self.search_bar.text().strip()

        if curr_key == "music" and query.lower().startswith("yt:"):
            yt_q = query[3:].strip()
            if yt_q:
                self.yt_player.play_youtube_search(yt_q)
            return

        visible_cards = [c for c in self._all_cards if not c.isHidden()]
        if not visible_cards:
            if curr_key == "music" and query:
                self.yt_player.play_youtube_search(query)
            return

        if 0 <= self._active_card_idx < len(visible_cards):
            visible_cards[self._active_card_idx].launch()
        else:
            visible_cards[0].launch()

    # ==================================================================
    # Keyboard Navigation between Cards & Instant Ctrl+Tab
    # ==================================================================
    def _set_active_card(self, idx: int):
        if self._active_card is not None:
            self._active_card.set_active(False)
            self._active_card = None

        visible_cards = [c for c in self._all_cards if not c.isHidden()]
        if 0 <= idx < len(visible_cards):
            card = visible_cards[idx]
            card.set_active(True)
            self._active_card = card
            self._active_card_idx = idx
            # Ensure active card is visible inside scroll area
            curr_key = self._get_current_tab_key()
            page = self.tab_map.get(curr_key, {}).get("page")
            if page:
                scroll = page.findChild(QScrollArea)
                if scroll:
                    scroll.ensureWidgetVisible(card, 10, 20)
        else:
            self._active_card_idx = -1

    def _next_tab(self):
        count = self.tabs.count()
        if count > 1:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + 1) % count)
            self.search_bar.setFocus()

    def _prev_tab(self):
        count = self.tabs.count()
        if count > 1:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() - 1) % count)
            self.search_bar.setFocus()

    def eventFilter(self, source, event):
        if event.type() == QEvent.Type.KeyPress and self.isVisible() and not self._modal_open:
            key = event.key()
            mods = event.modifiers()

            # Ctrl+Tab / Ctrl+Shift+Tab anywhere inside launcher
            if (mods & Qt.KeyboardModifier.ControlModifier) and key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                if key == Qt.Key.Key_Backtab or (mods & Qt.KeyboardModifier.ShiftModifier):
                    self._prev_tab()
                else:
                    self._next_tab()
                return True

            if key == Qt.Key.Key_Escape:
                self.hide_launcher()
                return True

            # Search-bar specific keys
            if source is self.search_bar:
                if key == Qt.Key.Key_Tab and not (mods & Qt.KeyboardModifier.ControlModifier):
                    if self._handle_tab_key():
                        return True

                if key == Qt.Key.Key_Backspace and not self.search_bar.text() and self._artist_lock:
                    self._clear_artist_lock()
                    return True

                visible_cards = [c for c in self._all_cards if not c.isHidden()]
                if visible_cards:
                    if key == Qt.Key.Key_Down:
                        new_idx = min(self._active_card_idx + 3, len(visible_cards) - 1) if self._active_card_idx >= 0 else 0
                        self._set_active_card(new_idx)
                        return True
                    elif key == Qt.Key.Key_Up:
                        if self._active_card_idx > 0:
                            self._set_active_card(max(self._active_card_idx - 3, 0))
                        else:
                            self._set_active_card(-1)
                            self.search_bar.setFocus()
                        return True
                    elif key == Qt.Key.Key_Right and self._active_card_idx >= 0:
                        new_idx = min(self._active_card_idx + 1, len(visible_cards) - 1)
                        self._set_active_card(new_idx)
                        return True
                    elif key == Qt.Key.Key_Left and self._active_card_idx >= 0:
                        if self._active_card_idx > 0:
                            self._set_active_card(self._active_card_idx - 1)
                            return True

        return super().eventFilter(source, event)

    # ==================================================================
    # Window Actions, Foreground Activation & Visibility
    # ==================================================================
    def toggle_visibility(self):
        try:
            fg_hwnd = ctypes.windll.user32.GetForegroundWindow()
            my_hwnd = int(self.winId())
        except Exception:
            fg_hwnd, my_hwnd = 0, -1

        if self.isVisible() and (self.isActiveWindow() or fg_hwnd == my_hwnd):
            self.hide_launcher()
        else:
            self.show_launcher()

    def show_launcher(self):
        self._last_show_ts = time.monotonic()
        self.show()
        self.raise_()
        force_foreground_window(int(self.winId()))
        self.activateWindow()
        self.search_bar.setFocus()
        self.search_bar.selectAll()

    def hide_launcher(self):
        if self._modal_open:
            return
        self.hide()
        self._clear_artist_lock(refilter=True)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.ActivationChange:
            if not self.isActiveWindow() and self.isVisible():
                if (
                    not self._modal_open
                    and QApplication.activePopupWidget() is None
                    and QApplication.activeModalWidget() is None
                    and (time.monotonic() - self._last_show_ts) > 0.18
                ):
                    QTimer.singleShot(35, self._hide_if_still_inactive)
        super().changeEvent(event)

    def _hide_if_still_inactive(self):
        if (
            self.isVisible()
            and not self.isActiveWindow()
            and not self._modal_open
            and QApplication.activePopupWidget() is None
            and QApplication.activeModalWidget() is None
        ):
            self.hide_launcher()

    def run_modal_dialog(self, dlg: QDialog):
        self._modal_open = True
        try:
            dlg.setWindowFlag(
                Qt.WindowType.WindowStaysOnTopHint,
                self._current_always_on_top,
            )
            dlg.setWindowModality(Qt.WindowModality.ApplicationModal)
            dlg.exec()
        finally:
            self._modal_open = False
            self._last_show_ts = time.monotonic()

    # Window Dragging (frameless support)
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton and hasattr(self, "_drag_pos"):
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def show_toast(self, message: str):
        self.count_label.setText(f"✨ {message}")

    def hide_app(self, app_name: str):
        hidden = self.config_mgr.config.setdefault("hidden_apps", [])
        if app_name not in hidden:
            hidden.append(app_name)
            self.config_mgr.save()
            self.reload_application()
            self.show_toast(f"'{app_name}' masqué !")

    def _open_settings(self):
        dlg = SettingsDialog(self.config_mgr, self.palette, self)
        self.run_modal_dialog(dlg)

    def _open_add_app(self):
        dlg = AddAppDialog(self.config_mgr, self.palette, self)
        self.run_modal_dialog(dlg)

    def _cleanup(self):
        try:
            if hasattr(self, "hotkey_worker"):
                self.hotkey_worker.stop()
            if hasattr(self, "icon_loader"):
                self.icon_loader.stop()
            if hasattr(self, "yt_player"):
                self.yt_player.cleanup()
            if hasattr(self, "_ipc_server") and self._ipc_server:
                self._ipc_server.close()
        except Exception:
            pass


# ======================================================================
# Single-Instance Client Wakeup Helper
# ======================================================================
def _wake_existing_instance() -> bool:
    sock = QLocalSocket()
    sock.connectToServer(IPC_SERVER_NAME)
    if sock.waitForConnected(150):
        sock.write(b"SHOW")
        sock.flush()
        sock.waitForBytesWritten(150)
        sock.disconnectFromServer()
        return True
    return False


# ======================================================================
# Entry Point
# ======================================================================
if __name__ == "__main__":
    app = QApplication(sys.argv)
    default_font = QFont("Segoe UI", 10)
    default_font.setPointSize(10)
    app.setFont(default_font)
    app.setQuitOnLastWindowClosed(False)

    if _wake_existing_instance():
        sys.exit(0)

    launcher = SearchLauncher()
    print("🚀 Launcher démarré avec succès. Raccourci global prêt (Win+Espace).")

    sys.exit(app.exec())
