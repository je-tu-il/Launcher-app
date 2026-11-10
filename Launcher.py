import sys
import os
import subprocess
import webbrowser
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QTabWidget, QLabel, QPushButton, QSystemTrayIcon,
    QMenu, QDialog, QFormLayout, QComboBox, QMessageBox, QFrame,
    QGridLayout, QScrollArea, QFileIconProvider, QSlider, QCheckBox,
    QFileDialog, QInputDialog, QListWidget, QListWidgetItem, QSizePolicy, QStyle
)
from PyQt6.QtCore import (
    Qt, QSize, pyqtSignal, QObject, QEvent, QFileInfo, QUrl,
    QThread, QTimer
)
from PyQt6.QtGui import (
    QIcon, QFont, QPixmap, QCursor, QKeySequence, QShortcut,
    QImage
)
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply
from pynput import keyboard

import scanner
import lnk_resolver
from config import ConfigManager, DEFAULT_TABS

_ICON_PROVIDER = None
_PIXMAP_CACHE = {}
from note_manager import NoteManager
from styles import get_palette, build_app_stylesheet, build_dialog_stylesheet

WINDOW_WIDTH = 840
WINDOW_HEIGHT = 640


# ======================================================================
# Background Hotkey Worker
# ======================================================================
class HotkeyWorker(QObject):
    hotkey_pressed = pyqtSignal()

    def __init__(self, hotkey_str: str):
        super().__init__()
        self.hotkey_str = hotkey_str
        self.listener = None

    def start(self):
        try:
            self.listener = keyboard.GlobalHotKeys({
                self.hotkey_str: self._on_activate
            })
            self.listener.daemon = True
            self.listener.start()
        except Exception as e:
            print(f"Global Hotkey Error ({self.hotkey_str}): {e}")

    def _on_activate(self):
        self.hotkey_pressed.emit()

    def stop(self):
        if self.listener:
            try:
                self.listener.stop()
            except Exception:
                pass


# ======================================================================
# Album Dialog (Music Details & Playback)
# ======================================================================
class AlbumDialog(QDialog):
    def __init__(self, album_data: dict, palette: dict, parent=None):
        super().__init__(parent)
        self.album_data = album_data
        self.palette = palette
        self.setWindowTitle(album_data.get("name", "Album"))
        self.setFixedSize(540, 620)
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
        title_lbl.setStyleSheet(f"font-size: 20px; font-weight: bold; color: {palette['text_primary']}; border: none;")
        title_lbl.setWordWrap(True)

        artist_lbl = QLabel(album_data.get("category", "Artiste Inconnu"))
        artist_lbl.setStyleSheet(f"font-size: 15px; color: {palette['accent']}; font-weight: 600; border: none;")

        desc_lbl = QLabel(album_data.get("description", ""))
        desc_lbl.setStyleSheet(f"font-size: 12px; color: {palette['text_muted']}; border: none;")

        info_layout.addWidget(title_lbl)
        info_layout.addWidget(artist_lbl)
        info_layout.addWidget(desc_lbl)
        info_layout.addStretch()
        header.addLayout(info_layout)
        layout.addLayout(header)

        # Tracks List
        tracks_title = QLabel("Pistes (Double-cliquez pour écouter) :")
        tracks_title.setStyleSheet(f"font-size: 12px; font-weight: bold; color: {palette['text_secondary']};")
        layout.addWidget(tracks_title)

        self.tracks_list = QListWidget()
        self.tracks_list.itemDoubleClicked.connect(self._play_track)

        tracks = album_data.get("tracks", [])
        for track in tracks:
            num = track.get("track_num")
            num_str = f"{num:02d}." if num else "  • "
            dur = track.get("duration", 0)
            dur_str = f"{int(dur)//60}:{int(dur)%60:02d}" if dur > 0 else ""
            title = track.get("name", "Piste")

            item = QListWidgetItem(f"{num_str}  {title}   {f'[{dur_str}]' if dur_str else ''}")
            item.setData(Qt.ItemDataRole.UserRole, track.get("path"))
            self.tracks_list.addItem(item)

        layout.addWidget(self.tracks_list)

        # Action Buttons
        btn_layout = QHBoxLayout()
        open_folder_btn = QPushButton("📂  Ouvrir le dossier")
        open_folder_btn.clicked.connect(self._open_folder)
        close_btn = QPushButton("Fermer")
        close_btn.clicked.connect(self.accept)

        btn_layout.addWidget(open_folder_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(close_btn)
        layout.addLayout(btn_layout)

    def _play_track(self, item):
        path = item.data(Qt.ItemDataRole.UserRole)
        if path and os.path.exists(path):
            try:
                os.startfile(path)
            except Exception as e:
                print(f"Error playing track: {e}")

    def _open_folder(self):
        path = self.album_data.get("path")
        if path and os.path.exists(path):
            subprocess.Popen(f'explorer "{path}"')


# ======================================================================
# AppCard (Modern Rounded Card Component)
# ======================================================================
class AppCard(QFrame):
    def __init__(self, app_data: dict, mode: str, palette: dict, roots: dict = None, network_manager=None, parent=None):
        super().__init__(parent)
        self.app_data = app_data
        self.mode = mode
        self.palette = palette
        self.roots = roots or {}
        self.network_manager = network_manager
        self._icon_loaded = False
        self._is_active = False

        # Search fields pre-calculation
        self._search_name = app_data.get("name", "").lower()
        self._search_desc = app_data.get("description", "").lower()
        self._search_cat = app_data.get("category", "").lower()

        self.setObjectName("AppCard")
        self.setProperty("active", "false")
        self.setFixedSize(242, 106)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        # Header: Icon + Name
        top_layout = QHBoxLayout()
        top_layout.setSpacing(10)

        self.icon_label = QLabel()
        self.icon_label.setFixedSize(40, 40)
        self.icon_label.setStyleSheet(f"""
            border-radius: 10px;
            background-color: {palette['bg_input']};
            border: 1px solid {palette['border']};
        """)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top_layout.addWidget(self.icon_label)

        name_layout = QVBoxLayout()
        name_layout.setSpacing(2)

        self.name_label = QLabel(app_data.get("name", "Inconnu"))
        self.name_label.setStyleSheet(f"""
            color: {palette['text_primary']};
            font-weight: 600;
            font-size: 13.5px;
            background: transparent;
            border: none;
        """)
        self.name_label.setWordWrap(True)
        name_layout.addWidget(self.name_label)

        cat_text = app_data.get("category", "")
        if cat_text:
            self.cat_label = QLabel(cat_text)
            self.cat_label.setStyleSheet(f"""
                color: {palette['accent']};
                font-size: 10.5px;
                font-weight: 500;
                background: transparent;
                border: none;
            """)
            name_layout.addWidget(self.cat_label)

        top_layout.addLayout(name_layout, 1)
        layout.addLayout(top_layout)

        # Description
        desc_text = app_data.get("description", "")
        self.desc_label = QLabel(desc_text[:65] + "..." if len(desc_text) > 65 else desc_text)
        self.desc_label.setStyleSheet(f"""
            color: {palette['text_secondary']};
            font-size: 11px;
            background: transparent;
            border: none;
        """)
        self.desc_label.setWordWrap(True)
        self.desc_label.setFixedHeight(26)
        layout.addWidget(self.desc_label)

        # Tooltip with full information
        tooltip_lines = [f"<b>{app_data.get('name', '')}</b>"]
        if cat_text:
            tooltip_lines.append(f"<i>Catégorie: {cat_text}</i>")
        if desc_text:
            tooltip_lines.append(f"<p>{desc_text}</p>")
        path_str = app_data.get("path") or app_data.get("url", "")
        if path_str:
            tooltip_lines.append(f"<small>{path_str}</small>")
        self.setToolTip("<br>".join(tooltip_lines))

    def set_active(self, active: bool):
        if self._is_active != active:
            self._is_active = active
            self.setProperty("active", "true" if active else "false")
            self.style().unpolish(self)
            self.style().polish(self)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._icon_loaded:
            self._icon_loaded = True
            self._load_icon()

    def _resolve_path(self) -> str:
        path = self.app_data.get("path", "")
        if not path:
            return ""
        path = os.path.expandvars(path)
        if os.path.isabs(path):
            return path
        root = self.roots.get(self.mode, "")
        return os.path.join(root, path) if root else path

    def _load_icon(self):
        custom_icon = self.app_data.get("icon")
        if custom_icon and os.path.exists(custom_icon):
            pix = QPixmap(custom_icon)
            self.icon_label.setPixmap(pix.scaled(38, 38, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            return

        if self.mode == "music":
            cover_path = self.app_data.get("cover")
            if cover_path and os.path.exists(cover_path):
                pix = QPixmap(cover_path)
                self.icon_label.setPixmap(pix.scaled(38, 38, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                return
            self.icon_label.setText("🎵")
            self.icon_label.setFont(QFont("Segoe UI", 16))
            return

        if self.mode in ["local", "portable", "games", "notes"]:
            if self.app_data.get("is_admin"):
                cmd_target = self.app_data.get("path")
                try:
                    subprocess.Popen(f'powershell.exe -NoProfile -Command "Start-Process \"{cmd_target}\" -Verb runAs"', shell=True)
                    win.hide_launcher()
                    return
                except Exception as e:
                    QMessageBox.critical(win, "Erreur Élévation", f"Échec du lancement admin : {e}")
                    return

            path = self._resolve_path()
            if path and os.path.exists(path):
                global _ICON_PROVIDER, _PIXMAP_CACHE
                if _ICON_PROVIDER is None:
                    _ICON_PROVIDER = QFileIconProvider()
                target_path = path
                if path.lower().endswith(".lnk"):
                    resolved = lnk_resolver.resolve_lnk(path)
                    if resolved and os.path.exists(resolved):
                        target_path = resolved
                if target_path in _PIXMAP_CACHE:
                    self.icon_label.setPixmap(_PIXMAP_CACHE[target_path])
                    return
                icon = _ICON_PROVIDER.icon(QFileInfo(target_path))
                if not icon.isNull():
                    pix = icon.pixmap(36, 36)
                    _PIXMAP_CACHE[target_path] = pix
                    self.icon_label.setPixmap(pix)
                    return

            name = self.app_data.get("name", "?")
            self.icon_label.setText(name[0].upper() if name else "?")
            self.icon_label.setStyleSheet(self.icon_label.styleSheet() + f"font-size: 16px; font-weight: bold; color: {self.palette['accent']};")

        elif self.mode == "discover" and self.network_manager:
            url = self.app_data.get("url")
            if url:
                domain = QUrl(url).host()
                if domain:
                    cache_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache", "icons")
                    os.makedirs(cache_dir, exist_ok=True)
                    cache_file = os.path.join(cache_dir, f"{domain}.png")
                    if os.path.exists(cache_file):
                        pix = QPixmap(cache_file)
                        self.icon_label.setPixmap(pix.scaled(36, 36, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                        return
                    else:
                        req = QNetworkRequest(QUrl(f"https://www.google.com/s2/favicons?domain={domain}&sz=64"))
                        reply = self.network_manager.get(req)
                        reply.finished.connect(lambda: self._on_favicon(reply, cache_file))
                        return
            self.icon_label.setText("💡")
            self.icon_label.setFont(QFont("Segoe UI", 16))
        else:
            self.icon_label.setText("📝")
            self.icon_label.setFont(QFont("Segoe UI", 16))

    def _on_favicon(self, reply, cache_file):
        if reply.error() == QNetworkReply.NetworkError.NoError:
            img = QImage()
            img.loadFromData(reply.readAll())
            if not img.isNull():
                pix = QPixmap.fromImage(img)
                self.icon_label.setPixmap(pix.scaled(36, 36, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                pix.save(cache_file, "PNG")
        reply.deleteLater()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.launch()
        elif event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.pos())

    def launch(self):
        win = self.window()
        if self.mode == "music":
            dlg = AlbumDialog(self.app_data, self.palette, win)
            dlg.exec()
            return

        if self.mode in ["local", "portable", "games", "notes"]:
            path = self._resolve_path()
            if not path or not os.path.exists(path):
                QMessageBox.warning(win, "Fichier introuvable", f"Chemin introuvable :\n{path}")
                return

            if path.lower().endswith(".lnk"):
                target = lnk_resolver.resolve_lnk(path)
                if target and os.path.exists(target):
                    try:
                        subprocess.Popen(f'"{target}"', shell=True, cwd=os.path.dirname(target))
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
            else:
                # Copy description/name to clipboard
                QApplication.clipboard().setText(f"{self.app_data.get('name')}: {self.app_data.get('description')}")
                win.show_toast(f"Copié : {self.app_data.get('name')}")

    def _show_context_menu(self, pos):
        menu = QMenu(self)
        menu.setStyleSheet(f"""
            QMenu {{
                background-color: {self.palette['bg_surface']};
                color: {self.palette['text_primary']};
                border: 1px solid {self.palette['border']};
                border-radius: 10px;
                padding: 6px;
            }}
            QMenu::item {{
                padding: 6px 18px;
                border-radius: 6px;
            }}
            QMenu::item:selected {{
                background-color: {self.palette['accent_soft']};
                color: {self.palette['accent']};
            }}
        """)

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
            self.window().show_toast("Informations copiées !")
        elif admin_act and act == admin_act:
            path = self._resolve_path()
            if path and os.path.exists(path):
                import ctypes
                ctypes.windll.shell32.ShellExecuteW(None, "runas", path, None, None, 1)
                self.window().hide_launcher()
        elif open_loc_act and act == open_loc_act:
            path = self._resolve_path()
            if path and os.path.exists(path):
                subprocess.Popen(f'explorer /select,"{path}"')
        elif act == hide_act:
            self.window().hide_app(self.app_data.get("name"))


# ======================================================================
# Settings Dialog (Tabs, Paths, DB location, Appearance)
# ======================================================================
class SettingsDialog(QDialog):
    def __init__(self, config_mgr: ConfigManager, palette: dict, parent=None):
        super().__init__(parent)
        self.config_mgr = config_mgr
        self.palette = palette
        self.setWindowTitle("Paramètres du Launcher")
        self.resize(640, 680)
        self.setMinimumSize(560, 520)
        self.setStyleSheet(build_dialog_stylesheet(palette))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # Tab widget inside Settings
        tabs = QTabWidget()
        layout.addWidget(tabs)

        # 1. Onglets
        tab_page = QWidget()
        tab_vbox = QVBoxLayout(tab_page)
        tab_vbox.setContentsMargins(14, 14, 14, 14)
        tab_vbox.setSpacing(8)

        lbl = QLabel("Activez / désactivez les onglets et organisez leur ordre :")
        lbl.setStyleSheet(f"color: {palette['text_secondary']}; font-size: 12px;")
        tab_vbox.addWidget(lbl)

        self.order_keys = list(self.config_mgr.tab_order)
        disabled_set = self.config_mgr.disabled_tabs
        labels = {t["key"]: f"{t['icon']} {t['label']}" for t in DEFAULT_TABS}

        self.tab_container = QWidget()
        self.tab_container_layout = QVBoxLayout(self.tab_container)
        self.tab_container_layout.setContentsMargins(0, 0, 0, 0)
        self.tab_container_layout.setSpacing(4)

        self._refresh_tab_order_ui(disabled_set, labels)
        tab_vbox.addWidget(self.tab_container)
        tab_vbox.addStretch()
        tabs.addTab(self._create_scrollable_page(tab_page), "📑 Onglets")

        # 2. Apparence
        app_page = QWidget()
        app_form = QFormLayout(app_page)
        app_form.setContentsMargins(14, 14, 14, 14)
        app_form.setSpacing(12)

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["dark", "oled", "light"])
        self.theme_combo.setCurrentText(self.config_mgr.config.get("theme", "dark"))
        app_form.addRow("Thème :", self.theme_combo)

        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(40, 100)
        self.opacity_slider.setValue(int(self.config_mgr.config.get("opacity", 0.98) * 100))
        app_form.addRow("Opacité :", self.opacity_slider)

        self.top_check = QCheckBox("Fenêtre toujours au premier plan")
        self.top_check.setChecked(self.config_mgr.config.get("always_on_top", True))
        app_form.addRow("", self.top_check)

        self.hotkey_edit = QLineEdit(self.config_mgr.config.get("hotkey", "<cmd>+<space>"))
        app_form.addRow("Raccourci global (ex: <cmd>+<space>) :", self.hotkey_edit)

        self.startup_check = QCheckBox("Lancer automatiquement au démarrage de Windows")
        self.startup_check.setChecked(self._check_startup())
        app_form.addRow("", self.startup_check)

        tabs.addTab(self._create_scrollable_page(app_page), "🎨 Apparence")

        # 3. Emplacements & Base de données
        path_page = QWidget()
        path_form = QFormLayout(path_page)
        path_form.setContentsMargins(14, 14, 14, 14)
        path_form.setSpacing(12)

        roots = self.config_mgr.roots
        self.games_edit = self._add_path_row(path_form, "Dossier Jeux :", roots.get("games", ""), is_folder=True)
        self.port_edit = self._add_path_row(path_form, "Dossier Portable :", roots.get("portable", ""), is_folder=True)
        self.music_edit = self._add_path_row(path_form, "Dossier Musique :", roots.get("music", ""), is_folder=True)

        # Notes folder & Discover file separated cleanly
        notes_dir = roots.get("doc_notes") or roots.get("notes", "")
        if notes_dir and os.path.isfile(notes_dir):
            notes_dir = os.path.dirname(notes_dir)
        self.notes_dir_edit = self._add_path_row(path_form, "Dossier des Notes (onglet Notes) :", notes_dir, is_folder=True)

        discover_file = roots.get("discover", "")
        if not discover_file and roots.get("notes") and os.path.isfile(roots.get("notes")):
            discover_file = roots.get("notes")
        elif not discover_file and notes_dir and os.path.isdir(notes_dir):
            cand = os.path.join(notes_dir, "Autres apps.md")
            if os.path.exists(cand):
                discover_file = cand
        self.discover_edit = self._add_path_row(path_form, "Fichier Discover (onglet Discover) :", discover_file, is_folder=False)

        self.db_edit = self._add_path_row(path_form, "Base de données (apps.json) :", self.config_mgr.get_db_path(), is_folder=False)

        tabs.addTab(self._create_scrollable_page(path_page), "📂 Emplacements")

        # 4. Applications Masquées
        hidden_page = QWidget()
        hidden_layout = QVBoxLayout(hidden_page)
        hidden_layout.setContentsMargins(14, 14, 14, 14)
        hidden_layout.setSpacing(10)
        self.hidden_list = QListWidget()
        hidden_apps = self.config_mgr.config.get("hidden_apps", [])
        for app in hidden_apps:
            self.hidden_list.addItem(app)
        hidden_layout.addWidget(self.hidden_list)

        unhide_btn = QPushButton("👁️ Réafficher l'application sélectionnée")
        unhide_btn.clicked.connect(self._unhide_selected)
        hidden_layout.addWidget(unhide_btn)

        tabs.addTab(self._create_scrollable_page(hidden_page), "👁️ Masquées")

        # Bottom Buttons
        bottom_layout = QHBoxLayout()
        save_btn = QPushButton("💾  Enregistrer")
        save_btn.setStyleSheet(f"background-color: {palette['accent_soft']}; color: {palette['accent']}; font-weight: bold;")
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
        btn = QPushButton("...")
        btn.setFixedWidth(36)
        if is_folder:
            btn.clicked.connect(lambda: self._browse_dir(line_edit))
        else:
            btn.clicked.connect(lambda: self._browse_file(line_edit))

        row_layout = QHBoxLayout()
        row_layout.addWidget(line_edit)
        row_layout.addWidget(btn)
        form_layout.addRow(label, row_layout)
        return line_edit

    def _browse_dir(self, line_edit):
        d = QFileDialog.getExistingDirectory(self, "Sélectionner un dossier")
        if d:
            line_edit.setText(d)

    def _browse_file(self, line_edit):
        f, _ = QFileDialog.getOpenFileName(self, "Sélectionner un fichier", "", "Fichiers (*.json *.md *.txt);;Tous (*)")
        if f:
            line_edit.setText(f)

    def _refresh_tab_order_ui(self, disabled_set, labels):
        while self.tab_container_layout.count():
            item = self.tab_container_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        self.tab_checkboxes = {}
        for key in self.order_keys:
            if key not in labels:
                continue
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(6, 3, 6, 3)

            cb = QCheckBox(labels[key])
            cb.setChecked(key not in disabled_set)
            self.tab_checkboxes[key] = cb
            h.addWidget(cb)
            h.addStretch()

            up_btn = QPushButton("▲")
            up_btn.setFixedSize(28, 28)
            up_btn.clicked.connect(lambda ch, k=key: self._move_tab(k, -1))
            down_btn = QPushButton("▼")
            down_btn.setFixedSize(28, 28)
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
            labels = {t["key"]: f"{t['icon']} {t['label']}" for t in DEFAULT_TABS}
            self._refresh_tab_order_ui(disabled, labels)

    def _unhide_selected(self):
        row = self.hidden_list.currentRow()
        if row >= 0:
            item = self.hidden_list.takeItem(row)
            hidden = self.config_mgr.config.get("hidden_apps", [])
            if item.text() in hidden:
                hidden.remove(item.text())

    def _check_startup(self) -> bool:
        startup_dir = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")
        return os.path.exists(os.path.join(startup_dir, "Universal-Launcher.bat"))

    def _set_startup(self, enable: bool):
        startup_dir = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")
        target_file = os.path.join(startup_dir, "Universal-Launcher.bat")
        try:
            if enable:
                os.makedirs(startup_dir, exist_ok=True)
                script_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "Launcher.py"))
                pyw = sys.executable.replace("python.exe", "pythonw.exe")
                with open(target_file, "w", encoding="utf-8") as f:
                    f.write(f'@start "" "{pyw}" "{script_path}"\r\n')
            else:
                if os.path.exists(target_file):
                    os.remove(target_file)
        except Exception:
            pass

    def _save(self):
        cfg = self.config_mgr.config
        cfg["theme"] = self.theme_combo.currentText()
        if hasattr(self, "startup_check"):
            self._set_startup(self.startup_check.isChecked())
        cfg["opacity"] = self.opacity_slider.value() / 100.0
        cfg["always_on_top"] = self.top_check.isChecked()
        cfg["hotkey"] = self.hotkey_edit.text()

        roots = cfg.setdefault("roots", {})
        roots["games"] = self.games_edit.text().strip()
        roots["portable"] = self.port_edit.text().strip()
        roots["music"] = self.music_edit.text().strip()
        notes_dir = self.notes_dir_edit.text().strip()
        roots["notes"] = notes_dir
        roots["doc_notes"] = notes_dir
        roots["discover"] = self.discover_edit.text().strip()

        # Database path (Point 15)
        new_db = self.db_edit.text().strip()
        if new_db:
            self.config_mgr.set_db_path(new_db)

        # Tabs config
        disabled = [k for k, cb in self.tab_checkboxes.items() if not cb.isChecked()]
        cfg["tabs"] = {
            "order": self.order_keys,
            "disabled": disabled
        }

        self.config_mgr.save()
        parent_ref = self.parent()
        self.accept()
        if parent_ref and hasattr(parent_ref, "reload_application"):
            QTimer.singleShot(80, parent_ref.reload_application)


# ======================================================================
# Add App Dialog
# ======================================================================
class AddAppDialog(QDialog):
    def __init__(self, config_mgr: ConfigManager, palette: dict, parent=None):
        super().__init__(parent)
        self.config_mgr = config_mgr
        self.palette = palette
        self.setWindowTitle("Ajouter une application ou note")
        self.setFixedSize(440, 380)
        self.setStyleSheet(build_dialog_stylesheet(palette))

        form = QFormLayout(self)
        form.setContentsMargins(20, 20, 20, 20)
        form.setSpacing(12)

        self.type_combo = QComboBox()
        self.type_combo.addItems(["portable", "games", "local", "discover"])
        form.addRow("Type :", self.type_combo)

        self.name_edit = QLineEdit()
        form.addRow("Nom :", self.name_edit)

        path_h = QHBoxLayout()
        self.path_edit = QLineEdit()
        browse_btn = QPushButton("...")
        browse_btn.setFixedWidth(36)
        browse_btn.clicked.connect(self._browse)
        path_h.addWidget(self.path_edit)
        path_h.addWidget(browse_btn)
        form.addRow("Chemin / URL :", path_h)

        self.cat_edit = QLineEdit()
        self.cat_edit.setPlaceholderText("ex: Utilitaires, Audio, etc.")
        form.addRow("Catégorie :", self.cat_edit)

        self.desc_edit = QLineEdit()
        form.addRow("Description :", self.desc_edit)

        btn_layout = QHBoxLayout()
        add_btn = QPushButton("✚  Ajouter")
        add_btn.setStyleSheet(f"background-color: {palette['accent_soft']}; color: {palette['accent']}; font-weight: bold;")
        add_btn.clicked.connect(self._add)
        btn_layout.addStretch()
        btn_layout.addWidget(add_btn)
        form.addRow(btn_layout)

    def _browse(self):
        f, _ = QFileDialog.getOpenFileName(self, "Choisir un exécutable", "", "Exécutables (*.exe *.lnk);;Tous (*)")
        if f:
            self.path_edit.setText(f)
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
            notes_path = self.config_mgr.roots.get("discover") or self.config_mgr.roots.get("notes")
            if notes_path:
                nm = NoteManager(notes_path)
                nm.add_note(name, desc or path, category=cat)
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

        if self.parent():
            self.parent().reload_application()
        self.accept()


# ======================================================================
# Main Search Launcher Window
# ======================================================================
class SearchLauncher(QMainWindow):
    def __init__(self):
        super().__init__()
        self.config_mgr = ConfigManager()
        self.palette = get_palette(self.config_mgr.config.get("theme", "dark"))
        self.network_manager = QNetworkAccessManager(self)

        self._artist_lock = None      # Locked artist for music tab Tab-search
        self._all_cards = []          # List of all AppCard widgets for current tab
        self._active_card_idx = -1
        self._populated_tabs = set()  # Set of already populated tab keys (lazy loading)

        # Window Flags & Attributes
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.Tool |
            (Qt.WindowType.WindowStaysOnTopHint if self.config_mgr.config.get("always_on_top", True) else Qt.WindowType.Widget)
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        # Center Window on primary screen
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
        self._build_footer()
        self._apply_theme()

        # Keyboard shortcuts
        QShortcut(QKeySequence("Ctrl+Tab"), self).activated.connect(self._next_tab)
        QShortcut(QKeySequence("Ctrl+Shift+Tab"), self).activated.connect(self._prev_tab)

        # Load data and populate initial active tab
        self.reload_application()

        # System Tray
        self._setup_system_tray()

        # Global Hotkey Listener
        self.hotkey_worker = HotkeyWorker(self.config_mgr.config.get("hotkey", "<cmd>+<space>"))
        self.hotkey_worker.hotkey_pressed.connect(self.toggle_visibility)
        self.hotkey_worker.start()

    def _build_header(self):
        header_layout = QHBoxLayout()
        header_layout.setSpacing(8)

        # Search Bar
        self.search_bar = QLineEdit()
        self.search_bar.setPlaceholderText("🔍  Rechercher des applications, jeux, musiques, notes...")
        self.search_bar.textChanged.connect(self._on_search_text_changed)
        self.search_bar.returnPressed.connect(self._on_return_pressed)
        self.search_bar.installEventFilter(self)
        header_layout.addWidget(self.search_bar, 1)

        # Artist Badge (Pill) for Music tab Tab-lock
        self.artist_badge = QPushButton()
        self.artist_badge.setFixedHeight(34)
        self.artist_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.artist_badge.setToolTip("Cliquer pour retirer le filtre d'artiste")
        self.artist_badge.clicked.connect(self._clear_artist_lock)
        self.artist_badge.hide()
        header_layout.addWidget(self.artist_badge)

        # Add Button (+)
        add_btn = QPushButton("+")
        add_btn.setFixedSize(36, 36)
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.setToolTip("Ajouter une application ou un lien")
        add_btn.setStyleSheet(f"""
            background-color: {self.palette['bg_input']};
            color: {self.palette['text_secondary']};
            border: 1px solid {self.palette['border']};
            border-radius: 10px;
            font-size: 18px;
            font-weight: bold;
        """)
        add_btn.clicked.connect(self._open_add_app)
        header_layout.addWidget(add_btn)

        # Settings Button (⚙)
        settings_btn = QPushButton("⚙")
        settings_btn.setFixedSize(36, 36)
        settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_btn.setToolTip("Paramètres et personnalisation")
        settings_btn.setStyleSheet(f"""
            background-color: {self.palette['bg_input']};
            color: {self.palette['text_secondary']};
            border: 1px solid {self.palette['border']};
            border-radius: 10px;
            font-size: 16px;
        """)
        settings_btn.clicked.connect(self._open_settings)
        header_layout.addWidget(settings_btn)

        self.main_layout.addLayout(header_layout)

    def _build_tabs(self):
        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.main_layout.addWidget(self.tabs, 1)

    def _build_footer(self):
        footer_layout = QHBoxLayout()
        footer_layout.setContentsMargins(6, 0, 6, 0)

        self.count_label = QLabel("0 éléments")
        self.count_label.setStyleSheet(f"color: {self.palette['text_muted']}; font-size: 11.5px;")

        self.hint_label = QLabel("Entrée pour lancer  ·  Tab pour artiste  ·  Échap pour fermer")
        self.hint_label.setStyleSheet(f"color: {self.palette['text_muted']}; font-size: 11px;")

        footer_layout.addWidget(self.count_label)
        footer_layout.addStretch()
        footer_layout.addWidget(self.hint_label)
        self.main_layout.addLayout(footer_layout)

    def _apply_theme(self):
        self.palette = get_palette(self.config_mgr.config.get("theme", "dark"))
        self.central_widget.setStyleSheet(build_app_stylesheet(self.palette))
        self.setWindowOpacity(self.config_mgr.config.get("opacity", 0.98))

        # Artist Badge styling
        self.artist_badge.setStyleSheet(f"""
            background-color: {self.palette['badge_bg']};
            color: {self.palette['badge_fg']};
            border: 1px solid {self.palette['border_focus']};
            border-radius: 10px;
            padding: 4px 12px;
            font-size: 12px;
            font-weight: 600;
        """)

    def _setup_system_tray(self):
        self.tray_icon = QSystemTrayIcon(self)
        icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico")
        if os.path.exists(icon_path):
            self.tray_icon.setIcon(QIcon(icon_path))
        else:
            self.tray_icon.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))

        menu = QMenu()
        show_action = menu.addAction("Afficher le Launcher")
        show_action.triggered.connect(self.show_launcher)
        settings_action = menu.addAction("Paramètres")
        settings_action.triggered.connect(self._open_settings)
        menu.addSeparator()
        quit_action = menu.addAction("Quitter")
        quit_action.triggered.connect(QApplication.instance().quit)

        self.tray_icon.setContextMenu(menu)
        self.tray_icon.activated.connect(lambda reason: self.toggle_visibility() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray_icon.show()

    def reload_application(self):
        self._apply_theme()
        self._populated_tabs.clear()
        self._clear_artist_lock()
        self.search_bar.clear()

        # Perform scans
        roots = self.config_mgr.roots
        data = self.config_mgr.data

        # 1. Games (retain custom manual items, refresh scanned)
        data["games"] = [item for item in data.get("games", []) if not item.get("is_scanned", False)]
        if "games" in roots and os.path.exists(roots["games"]):
            scanned_games = scanner.scan_games(roots["games"])
            for g in scanned_games:
                g["is_scanned"] = True
                data["games"].append(g)

        # 2. Portable (retain custom manual items, refresh scanned)
        data["portable"] = [item for item in data.get("portable", []) if not item.get("is_scanned", False)]
        if "portable" in roots and os.path.exists(roots["portable"]):
            scanned_portable = scanner.scan_portable_apps(roots["portable"])
            for p in scanned_portable:
                p["is_scanned"] = True
                data["portable"].append(p)

        # 3. Local (Start Menu)
        data["local"] = [item for item in data.get("local", []) if not item.get("is_scanned", False)]
        scanned_local = scanner.scan_local()
        for l in scanned_local:
            l["is_scanned"] = True
            data["local"].append(l)

        # 4. Discover (Notes Markdown)
        discover_path = roots.get("discover", "")
        if not discover_path or not os.path.exists(discover_path):
            cand = roots.get("notes", "")
            if cand and os.path.isfile(cand):
                discover_path = cand
            elif cand and os.path.isdir(cand):
                cand_file = os.path.join(cand, "Autres apps.md")
                if os.path.exists(cand_file):
                    discover_path = cand_file

        if discover_path and os.path.exists(discover_path):
            nm = NoteManager(discover_path)
            notes_apps = nm.read_notes()
            data["discover"] = notes_apps
            for a in data["discover"]:
                a["is_scanned"] = True
        else:
            data["discover"] = []

        # 5. Music (Differential cache scan)
        if "music" in roots and os.path.exists(roots["music"]):
            cache_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache")
            scanned_music = scanner.scan_music(roots["music"], cache_dir=cache_dir)
            data["music"] = scanned_music
            for m in data["music"]:
                m["is_scanned"] = True
        else:
            data["music"] = []

        # 6. Local document notes
        notes_dir = roots.get("doc_notes") or roots.get("notes", "")
        if notes_dir and os.path.isfile(notes_dir):
            notes_dir = os.path.dirname(notes_dir)

        if notes_dir and os.path.exists(notes_dir) and os.path.isdir(notes_dir):
            data["notes"] = scanner.scan_notes_files(notes_dir)
            for d in data["notes"]:
                d["is_scanned"] = True
        else:
            data["notes"] = []

        self._setup_tab_pages()

    def _setup_tab_pages(self):
        """Creates the tab pages, blocks signals during build, and populates all tabs immediately."""
        current_idx = self.tabs.currentIndex()

        self.tabs.blockSignals(True)
        self.tabs.clear()
        self.tab_map = {}

        order = self.config_mgr.tab_order
        disabled = self.config_mgr.disabled_tabs
        label_map = {t["key"]: f"{t['icon']} {t['label']}" for t in DEFAULT_TABS}

        for key in order:
            if key in disabled or key not in label_map:
                continue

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
                "grid": grid,
                "cards": [],
            }
            # Populate tab cards immediately so tabs are never blank
            self._populate_tab(key)

        self.tabs.blockSignals(False)

        # Select initial tab safely
        target_idx = current_idx if (0 <= current_idx < self.tabs.count()) else 0
        if self.tabs.count() > 0:
            self.tabs.setCurrentIndex(target_idx)
            self._update_active_tab_state()
            self._filter_current_tab()

    def _populate_tab(self, key: str):
        if key in self._populated_tabs or key not in self.tab_map:
            return

        tab_info = self.tab_map[key]
        grid = tab_info["grid"]
        roots = self.config_mgr.roots
        hidden_apps = set(self.config_mgr.config.get("hidden_apps", []))

        items = [item for item in self.config_mgr.data.get(key, []) if item.get("name") not in hidden_apps]
        cards, cat_groups = self._create_categorized_cards(grid, items, mode=key, roots=roots)

        tab_info["cards"] = cards
        tab_info["cat_groups"] = cat_groups
        self._populated_tabs.add(key)

    def _create_categorized_cards(self, layout: QVBoxLayout, items: list, mode: str, roots: dict) -> tuple[list[AppCard], list[tuple]]:
        cards = []
        cat_groups = []
        categories = {}
        for item in items:
            cat = item.get("category", "Général")
            categories.setdefault(cat, []).append(item)

        for cat_name in sorted(categories.keys(), key=lambda k: (0 if k in ["Local", "Autres Apps"] else 1, k.lower())):
            cat_header = QLabel(cat_name)
            cat_header.setStyleSheet(f"""
                color: {self.palette['accent']};
                font-size: 13px;
                font-weight: bold;
                margin-top: 6px;
                margin-left: 4px;
                background: transparent;
                border: none;
            """)
            layout.addWidget(cat_header)

            row_container = QWidget()
            row_container.setStyleSheet("background: transparent;")
            grid = QGridLayout(row_container)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(8)

            row, col = 0, 0
            group_cards = []
            for app in sorted(categories[cat_name], key=lambda x: x.get("name", "").lower()):
                card = AppCard(app, mode, self.palette, roots=roots, network_manager=self.network_manager)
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
        self._clear_artist_lock()
        curr_key = self._get_current_tab_key()
        if curr_key and curr_key not in self._populated_tabs:
            self._populate_tab(curr_key)
        self._update_active_tab_state()
        self._filter_current_tab()

    def _update_active_tab_state(self):
        curr_key = self._get_current_tab_key()
        tab_info = self.tab_map.get(curr_key, {})
        self._all_cards = tab_info.get("cards", [])
        self._set_active_card(-1)
        visible_count = sum(1 for c in self._all_cards if not c.isHidden())
        self.count_label.setText(f"{visible_count} élément{'s' if visible_count > 1 else ''}")

        if curr_key == "music":
            self.hint_label.setText("Tapez un nom d'artiste puis Tab pour verrouiller  ·  Entrée pour lancer")
        else:
            self.hint_label.setText("Entrée pour lancer  ·  Flèches pour naviguer  ·  Échap pour fermer")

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
    # Search & Music Tabulation Locking
    # ==================================================================
    def _on_search_text_changed(self, text: str):
        self._filter_current_tab()

    def _filter_current_tab(self):
        text = self.search_bar.text().strip().lower()
        curr_key = self._get_current_tab_key()
        visible_count = 0

        for card in self._all_cards:
            match = False

            if curr_key == "music":
                if self._artist_lock:
                    artist_match = self._artist_lock in card._search_cat
                    if not artist_match:
                        card.setVisible(False)
                        continue

                if not text:
                    match = True
                else:
                    name_match = text in card._search_name
                    cat_match = text in card._search_cat
                    track_match = False
                    for tr in card.app_data.get("tracks", []):
                        if text in tr.get("name", "").lower():
                            track_match = True
                            break
                    match = name_match or cat_match or track_match
            else:
                if curr_key == "notes" and text.startswith("."):
                    query = text[1:].strip().lower()
                    if not query:
                        match = True
                    else:
                        file_path = card._resolve_path()
                        if not hasattr(card, "_cached_file_content"):
                            try:
                                if file_path and os.path.exists(file_path) and file_path.lower().endswith(('.txt', '.md', '.json')):
                                    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                                        card._cached_file_content = f.read().lower()
                                else:
                                    card._cached_file_content = ""
                            except Exception:
                                card._cached_file_content = ""
                        match = query in getattr(card, "_cached_file_content", "")
                elif not text:
                    match = True
                else:
                    match = (text in card._search_name or
                             text in card._search_desc or
                             text in card._search_cat)

            card.setVisible(match)
            if match:
                visible_count += 1

        # Hide empty categories
        tab_info = self.tab_map.get(curr_key, {})
        for cat_header, row_container, group_cards in tab_info.get("cat_groups", []):
            has_visible = any(not c.isHidden() for c in group_cards)
            cat_header.setVisible(has_visible)
            row_container.setVisible(has_visible)

        self.count_label.setText(f"{visible_count} élément{'s' if visible_count > 1 else ''}")
        self._set_active_card(-1)

    def _handle_tab_key(self) -> bool:
        """
        Music Tabulation: Takes the first artist from the visible list,
        locks the artist filter with a pill badge, and clears search for track search.
        """
        curr_key = self._get_current_tab_key()
        if curr_key != "music":
            return False

        # Find first visible card's artist
        for card in self._all_cards:
            if not card.isHidden():
                artist = card.app_data.get("category", "")
                if artist:
                    self._lock_artist(artist)
                    return True
        return False

    def _lock_artist(self, artist: str):
        self._artist_lock = artist.lower()
        self.artist_badge.setText(f"🎤 {artist}  ✕")
        self.artist_badge.show()
        self.search_bar.clear()
        self.search_bar.setPlaceholderText(f"Rechercher dans les morceaux de {artist}...")
        self._filter_current_tab()

    def _clear_artist_lock(self):
        if self._artist_lock:
            self._artist_lock = None
            self.artist_badge.hide()
            self.search_bar.setPlaceholderText("🔍  Rechercher des applications, jeux, musiques, notes...")
            self._filter_current_tab()

    def _play_youtube(self, query: str):
        if not query:
            return
        self.show_toast(f"Recherche YouTube : '{query}'...")

        def _bg_yt():
            try:
                cmd = ["yt-dlp", "--no-warnings", "--print", "%(title)s###%(duration_string)s", "-g", f"ytsearch1:{query}", "--format", "bestaudio/best"]
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=0x08000000)
                out, err = proc.communicate(timeout=15)
                lines = [l.strip() for l in out.splitlines() if l.strip()]
                if not lines:
                    self.show_toast("Aucun résultat YouTube trouvé.")
                    return

                info = lines[0].split("###")
                title = info[0] if len(info) > 0 else query
                duration = info[1] if len(info) > 1 else ""
                stream_url = lines[1] if len(lines) > 1 else lines[0]

                if hasattr(self, "_yt_process") and self._yt_process:
                    try:
                        self._yt_process.terminate()
                    except Exception:
                        pass

                ffplay_cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", stream_url]
                self._yt_process = subprocess.Popen(ffplay_cmd, creationflags=0x08000000)

                dur_str = f" | Durée : {duration}" if duration and duration != "NA" else ""
                self.count_label.setText(f"▶ [YouTube Ad-Block] {title[:36]}{dur_str}")
            except Exception as e:
                self.show_toast(f"Erreur YouTube : {e}")

        import threading
        threading.Thread(target=_bg_yt, daemon=True).start()

    def _on_return_pressed(self):
        visible_cards = [c for c in self._all_cards if not c.isHidden()]
        if not visible_cards:
            curr_key = self._get_current_tab_key()
            query = self.search_bar.text().strip()
            if curr_key == "music" and query:
                self._play_youtube(query)
            return

        if 0 <= self._active_card_idx < len(visible_cards):
            visible_cards[self._active_card_idx].launch()
        else:
            visible_cards[0].launch()

    # ==================================================================
    # Keyboard Navigation between Cards
    # ==================================================================
    def _set_active_card(self, idx: int):
        visible_cards = [c for c in self._all_cards if not c.isHidden()]
        for i, c in enumerate(visible_cards):
            c.set_active(i == idx)
        self._active_card_idx = idx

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
        if event.type() == QEvent.Type.KeyPress:
            # Tab key in Search Bar for Music Tab
            if event.key() == Qt.Key.Key_Tab and not (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
                if self._handle_tab_key():
                    return True

            # Backspace on empty search bar clears artist lock
            if event.key() == Qt.Key.Key_Backspace and not self.search_bar.text() and self._artist_lock:
                self._clear_artist_lock()
                return True

            # Arrow keys for card navigation
            visible_cards = [c for c in self._all_cards if not c.isHidden()]
            if visible_cards:
                if event.key() == Qt.Key.Key_Down:
                    new_idx = min(self._active_card_idx + 3, len(visible_cards) - 1) if self._active_card_idx >= 0 else 0
                    self._set_active_card(new_idx)
                    return True
                elif event.key() == Qt.Key.Key_Up:
                    if self._active_card_idx > 0:
                        new_idx = max(self._active_card_idx - 3, 0)
                        self._set_active_card(new_idx)
                    else:
                        self._set_active_card(-1)
                        self.search_bar.setFocus()
                    return True
                elif event.key() == Qt.Key.Key_Right:
                    new_idx = min(self._active_card_idx + 1, len(visible_cards) - 1) if self._active_card_idx >= 0 else 0
                    self._set_active_card(new_idx)
                    return True
                elif event.key() == Qt.Key.Key_Left:
                    if self._active_card_idx > 0:
                        self._set_active_card(self._active_card_idx - 1)
                        return True

        return super().eventFilter(source, event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.hide_launcher()
        else:
            super().keyPressEvent(event)

    # ==================================================================
    # Window Actions & Visibility
    # ==================================================================
    def toggle_visibility(self):
        if self.isVisible():
            self.hide_launcher()
        else:
            self.show_launcher()

    def show_launcher(self):
        self.show()
        self.raise_()
        self.activateWindow()
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = int(self.winId())
            user32.SetForegroundWindow(hwnd)
            user32.BringWindowToTop(hwnd)
        except Exception:
            pass
        self.search_bar.setFocus()
        self.search_bar.selectAll()

    def hide_launcher(self):
        self.hide()
        self._clear_artist_lock()

    def focusOutEvent(self, event):
        # Ne masque la fenêtre que si une autre application tierce a réellement pris le focus
        if not self.isActiveWindow():
            self.hide_launcher()
        super().focusOutEvent(event)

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
        dlg.exec()

    def _open_add_app(self):
        dlg = AddAppDialog(self.config_mgr, self.palette, self)
        dlg.exec()


# ======================================================================
# Entry Point
# ======================================================================
if __name__ == "__main__":
    app = QApplication(sys.argv)
    default_font = QFont("Segoe UI", 10)
    default_font.setPointSize(10)
    app.setFont(default_font)
    app.setQuitOnLastWindowClosed(False)

    launcher = SearchLauncher()
    print("🚀 Launcher démarré avec succès. Raccourci global prêt (Win+Espace).")

    sys.exit(app.exec())
