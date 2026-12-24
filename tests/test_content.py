"""Chargement des listes : lecture en arrière-plan, fenêtre qui répond, onglet redessiné seulement s'il change."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtWidgets import QApplication

import config
import Launcher
import scanner


def touch(*parts):
    path = os.path.join(*parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").close()


class TestContent(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.games = os.path.join(self.tmp.name, "jeux")
        for i in range(600):
            touch(self.games, f"Genre {i % 6}", f"Jeu {i:03}.exe.lnk")
        touch(self.games, "archive.zip")
        cfg = config.ConfigManager(self.tmp.name)
        cfg.config["roots"] = {"games": self.games}
        cfg.config["tabs"] = {"order": ["games", "local", "portable"], "disabled": []}
        self.local = [{"name": "Bloc-notes", "path": "x", "category": "Local", "type": "local"}]
        self.scans = []

        def slow_local():
            self.scans.append(time.perf_counter())
            time.sleep(1.5)  # comme Get-StartApps
            return [dict(i) for i in self.local]

        real_scanner = Launcher.ContentScanner
        for patch in (
            mock.patch.object(Launcher, "ConfigManager", lambda: cfg),
            mock.patch.object(Launcher, "ContentScanner", lambda _dir, parent: real_scanner(os.path.join(self.tmp.name, "cache"), parent)),
            mock.patch.object(Launcher, "IPC_SERVER_NAME", "UniversalLauncher_Test"),
            mock.patch.object(Launcher, "HotkeyWorker"), mock.patch.object(Launcher, "MediaKeyWorker"),
            mock.patch.object(Launcher, "VlcBridge"), mock.patch.object(Launcher, "YouTubeAudioPlayer", mock.MagicMock()),
            mock.patch.object(Launcher, "refresh_startup_shortcut"), mock.patch.object(Launcher, "force_foreground_window"),
            mock.patch.object(Launcher.SearchLauncher, "_watched_app_dirs", lambda s: [self.games]),
            mock.patch.object(scanner, "scan_local", slow_local),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def open(self):
        self.win = Launcher.SearchLauncher()
        self.addCleanup(self.win.close)
        self.addCleanup(self.win._cleanup)
        return self.win

    def run_until(self, cond, sec=8):
        """Fait tourner la fenêtre et renvoie le plus long blocage, en ms."""
        worst, end = 0, time.perf_counter() + sec
        while time.perf_counter() < end:
            a = time.perf_counter()
            self.app.processEvents()
            worst = max(worst, (time.perf_counter() - a) * 1000)
            if cond():
                return worst
            time.sleep(0.001)
        self.fail("délai dépassé")

    def cards(self, key):
        return self.win.tab_map[key]["cards"]

    def ready(self):
        return len(self.cards("games")) == 600 and len(self.cards("local")) == 1 and not self.win._builders

    def test_start_does_not_wait_for_slow_folders(self):
        a = time.perf_counter()
        self.open()
        self.assertLess(time.perf_counter() - a, 1.2)
        worst = self.run_until(self.ready)
        self.assertLess(worst, 400)
        self.assertEqual(self.cards("games")[0].app_data["name"], "Jeu 000")

    def test_download_in_games_folder_redraws_nothing(self):
        self.open(); self.run_until(self.ready)
        first = self.cards("games")[0]
        n = len(self.scans)
        for i in range(5):
            touch(self.games, f"telechargement{i}.part")
            self.win._on_apps_dir_changed(self.games)
        self.assertEqual(self.win._dirty_keys, {"games"})
        self.win._auto_rescan(); self.run_until(lambda: self.win.content_scanner._queue.empty()); time.sleep(0.3); self.app.processEvents()
        self.assertIs(self.cards("games")[0], first)
        self.assertEqual(len(self.scans), n)  # les autres dossiers ne sont pas relus

    def test_new_game_appears_and_search_is_respected(self):
        self.open(); self.run_until(self.ready); self.win.show()
        self.win.search_bar.setText("jeu 01"); first = self.cards("games")[0]
        touch(self.games, "Nouveau.lnk")
        self.win._on_apps_dir_changed(self.games); self.win._auto_rescan()
        self.run_until(lambda: "games" in self.win._held)
        self.assertIs(self.cards("games")[0], first)
        self.win.hide_launcher(reset_search=True)
        self.run_until(lambda: len(self.cards("games")) == 601)

    def test_changing_folder_drops_old_games_at_once(self):
        self.open(); self.run_until(self.ready)
        other = os.path.join(self.tmp.name, "autres"); touch(other, "Seul.lnk")
        self.win.config_mgr.config["roots"] = {"games": other}
        a = time.perf_counter(); self.win.reload_application()
        self.assertLess(time.perf_counter() - a, 0.5)
        self.assertEqual(self.cards("games"), [])
        self.run_until(lambda: [c.app_data["name"] for c in self.cards("games")] == ["Seul"])

    def test_second_start_is_filled_immediately(self):
        self.open(); self.run_until(self.ready)
        self.run_until(lambda: self.win.content_scanner._queue.empty()); time.sleep(0.3)
        self.open()
        self.assertGreater(len(self.cards("games")), 0)
        self.win.search_bar.setText("jeu 599")  # la recherche attend toutes les cartes
        self.assertEqual(sum(not c.isHidden() for c in self.cards("games")), 1)

    def test_games_come_from_the_root_and_one_level_only(self):
        with tempfile.TemporaryDirectory() as root:
            touch(root, "Racine.lnk")
            touch(root, "Course", "Rapide.url")
            touch(root, "Course", "Jeu dézippé", "Trop profond.lnk")
            self.assertEqual([(g["name"], g["category"]) for g in scanner.scan_games(root)], [("Racine", "Jeux"), ("Rapide", "Course")])

    def test_keyboard_reaches_the_window_from_anywhere(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        self.open(); self.run_until(self.ready); self.win.show(); self.win.activateWindow(); self.app.processEvents()
        for target in (self.win.search_bar, self.win.tabs):
            before = self.win.tabs.currentIndex(); target.setFocus()
            QTest.keyClick(target, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
            self.assertEqual(self.win.tabs.currentIndex(), (before + 1) % 3)
            QTest.keyClick(target, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
            self.assertEqual(self.win.tabs.currentIndex(), before)
        QTest.keyClick(self.win.tabs, Qt.Key.Key_Escape)
        self.assertFalse(self.win.isVisible())


if __name__ == "__main__":
    unittest.main()
