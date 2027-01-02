# -*- coding: utf-8 -*-
"""
Suite de tests unitaires et d'intégration pour Launcher app.
"""
import ctypes
import json
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from config import ConfigManager, resolve_discover_file
from note_manager import NoteManager
import scanner
import styles
import youtube_player


class TestConfigAndDiscover(unittest.TestCase):
    def test_config_save_and_db_path_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            cm = ConfigManager(base_dir=tmp)
            sub_dir = os.path.join(tmp, "subdb")
            os.makedirs(sub_dir, exist_ok=True)
            cm.set_db_path(sub_dir)
            self.assertEqual(cm.get_db_path(), os.path.join(sub_dir, "apps.json"))
            cm.data["portable"] = [{"name": "TestApp", "path": "C:\\app.exe", "is_scanned": False}]
            cm.save()
            self.assertTrue(os.path.exists(os.path.join(sub_dir, "apps.json")))

            cm2 = ConfigManager(base_dir=tmp)
            self.assertEqual(len(cm2.data["portable"]), 1)
            self.assertEqual(cm2.data["portable"][0]["name"], "TestApp")

    def test_db_path_stays_relative_and_old_folder_is_not_recreated(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = os.path.join(tmp, "new", "app")
            old = os.path.join(tmp, "old", "app")
            os.makedirs(app)
            local = os.path.join(app, "apps.json")
            with open(local, "w", encoding="utf-8") as f:
                json.dump({"config": {"db_path": os.path.join(old, "apps.json"), "opacity": 0.5}}, f)

            cm = ConfigManager(base_dir=app)
            self.assertEqual(cm.get_db_path(), local)
            cm.save()
            self.assertFalse(os.path.exists(old))
            with open(local, encoding="utf-8") as f:
                saved = json.load(f)["config"]
            self.assertEqual(saved["db_path"], "")
            self.assertEqual(saved["opacity"], 0.5)

            # What the settings dialog sends back
            for same in ("apps.json", local, app):
                cm.set_db_path(same)
                self.assertEqual(cm.config["db_path"], "")

            # Inside the app directory: relative, and still found after a move
            os.makedirs(os.path.join(app, "data"))
            cm.set_db_path(os.path.join(app, "data"))
            self.assertEqual(cm.config["db_path"], os.path.join("data", "apps.json"))
            cm.save()
            moved = os.path.join(tmp, "moved")
            os.rename(app, moved)
            cm2 = ConfigManager(base_dir=moved)
            self.assertEqual(cm2.get_db_path(), os.path.join(moved, "data", "apps.json"))
            self.assertEqual(cm2.config["opacity"], 0.5)
            self.assertFalse(os.path.exists(app))

    def test_resolve_discover_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "Applications & Logithèque.md")
            with open(target, "w", encoding="utf-8") as f:
                f.write("## Cat\n- **App1** `[Win]` — Desc\n")
            missing = os.path.join(tmp, "Autres apps.md")
            resolved = resolve_discover_file(missing, tmp)
            self.assertEqual(resolved, target)

    def test_note_manager_categories_tags_and_add_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            md_path = os.path.join(tmp, "Discover.md")
            with open(md_path, "w", encoding="utf-8") as f:
                f.write(
                    "# Titre\n\n"
                    "## 🎙️ Audio\n\n"
                    "- **Voicemeeter** `[Windows]` — Table de mixage virtuelle.\n"
                    "- **Guide** `[Web]` — Lien utile : https://example.com/app\n\n"
                    "## 🤖 IA\n\n"
                    "- **LM Studio** `[Multiplateforme]` — Modèles locaux.\n"
                )
            nm = NoteManager(md_path)
            items = nm.read_notes()
            self.assertEqual(len(items), 3)
            self.assertEqual(items[0]["category"], "🎙️ Audio")
            self.assertEqual(items[0]["tag"], "[Windows]")
            self.assertEqual(items[1]["url"], "https://example.com/app")
            self.assertEqual(items[2]["category_index"], 1)

            ok = nm.add_note("MonOutil", "Super description", category="🤖 IA", tag="Windows")
            self.assertTrue(ok)
            items_after = NoteManager(md_path).read_notes()
            self.assertEqual(len(items_after), 4)
            ia_names = [x["name"] for x in items_after if x["category"] == "🤖 IA"]
            self.assertIn("MonOutil", ia_names)


class TestScannerAndNotesSearch(unittest.TestCase):
    def test_scan_portable_apps_ignores_nested_category_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            category = os.path.join(tmp, "Outils")
            nested = os.path.join(category, "ChatGPT")
            os.makedirs(nested)
            root_shortcut = os.path.join(category, "Raccourci.lnk")
            nested_shortcut = os.path.join(nested, "ChatGPT.lnk")
            exe_path = os.path.join(category, "ExecutableSeul.exe")
            with open(exe_path, "w", encoding="utf-8") as f:
                f.write("")
            with open(root_shortcut, "w", encoding="utf-8") as f:
                f.write("")
            with open(nested_shortcut, "w", encoding="utf-8") as f:
                f.write("")

            apps = scanner.scan_portable_apps(tmp)

            self.assertEqual(len(apps), 1)
            self.assertEqual(apps[0]["name"], "Raccourci")
            self.assertEqual(apps[0]["category"], "Outils")
            self.assertEqual(apps[0]["path"], root_shortcut)

    def test_parse_store_apps_uses_apps_folder_identifier(self):
        with mock.patch.object(scanner.os, "name", "nt"):
            with mock.patch.object(
                scanner.subprocess,
                "run",
                return_value=mock.Mock(
                    returncode=0,
                    stdout='{"Name":"ChatGPT","AppID":"OpenAI.ChatGPT_123!App"}',
                ),
            ):
                apps = scanner._scan_store_apps()

        self.assertEqual(len(apps), 1)
        self.assertEqual(apps[0]["name"], "ChatGPT")
        self.assertEqual(apps[0]["category"], "Microsoft Store")
        self.assertEqual(apps[0]["path"], "shell:AppsFolder\\OpenAI.ChatGPT_123!App")

    def test_scan_local_includes_admin_tools(self):
        items = scanner.scan_local()
        admin_items = [i for i in items if i.get("is_admin")]
        names = {i["name"] for i in admin_items}
        self.assertIn("Invite de commandes (Admin)", names)
        self.assertIn("PowerShell (Admin)", names)
        if os.name == "nt":
            for it in admin_items:
                self.assertTrue(os.path.exists(it["path"]), f"Missing admin exe: {it['path']}")

    def test_extract_note_text_txt_and_docx(self):
        with tempfile.TemporaryDirectory() as tmp:
            txt_p = os.path.join(tmp, "memo.md")
            with open(txt_p, "w", encoding="utf-8") as f:
                f.write("MotSecretDansNote\nDeuxieme ligne")
            self.assertIn("MotSecretDansNote", scanner.extract_note_text(txt_p))

            docx_p = os.path.join(tmp, "doc.docx")
            with zipfile.ZipFile(docx_p, "w") as zf:
                zf.writestr(
                    "word/document.xml",
                    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                    '<w:body><w:p><w:r><w:t>ContenuDocxUnique</w:t></w:r></w:p></w:body></w:document>',
                )
            self.assertIn("ContenuDocxUnique", scanner.extract_note_text(docx_p))


class TestStylesAndYouTubeHelpers(unittest.TestCase):
    def test_styles_palettes_and_qss(self):
        for name in ("dark", "oled", "light"):
            pal = styles.get_palette(name)
            app_qss = styles.build_app_stylesheet(pal)
            dlg_qss = styles.build_dialog_stylesheet(pal)
            self.assertIn("#CentralWidget", app_qss)
            self.assertIn("#SettingsCard", dlg_qss)
        light = styles.get_palette("light")
        self.assertFalse(light["is_dark"])
        self.assertEqual(light["text_primary"], "#0f172a")

    def test_format_duration(self):
        self.assertEqual(youtube_player.format_duration(0), "00:00")
        self.assertEqual(youtube_player.format_duration(213), "03:33")
        self.assertEqual(youtube_player.format_duration(3665), "1:01:05")

    def test_parse_search_results(self):
        song = {"videoId": "abc", "title": {"runs": [{"text": "Ti"}, {"text": "tre"}]}, "lengthText": {"simpleText": "1:02:03"},
                "ownerText": {"runs": [{"text": "Artiste"}]}, "viewCountText": {"simpleText": "1,234,567 views"}}
        live = {"videoId": "live", "title": {"runs": [{"text": "Direct"}]}, "viewCountText": {"runs": [{"text": "12 watching"}]}}
        self.assertEqual(youtube_player.parse_search_results({"a": [{"videoRenderer": song}, {"b": {"videoRenderer": live}}]}), [
            {"id": "abc", "title": "Titre", "channel": "Artiste", "duration": 3723, "view_count": 1234567}])


@unittest.skipUnless(sys.platform == "win32", "Windows-only Win32 hook & icon tests")
class TestWindowsHotkeyAndIcons(unittest.TestCase):
    def test_parse_hotkey_variants(self):
        import hotkey_manager as hm
        self.assertEqual(hm.parse_hotkey("<cmd>+<space>"), (hm.MOD_WIN, hm.VK_SPACE))
        self.assertEqual(hm.parse_hotkey("<ctrl>+<alt>+k"), (hm.MOD_CONTROL | hm.MOD_ALT, ord("K")))
        self.assertEqual(hm.parse_hotkey("<shift>+f12"), (hm.MOD_SHIFT, 0x7B))
        self.assertEqual(hm.parse_hotkey(""), (hm.MOD_WIN, hm.VK_SPACE))

    def test_win32_struct_sizes_and_worker_lifecycle(self):
        import hotkey_manager as hm
        self.assertEqual(ctypes.sizeof(hm.KBDLLHOOKSTRUCT), 24)
        if ctypes.sizeof(ctypes.c_void_p) == 8:
            self.assertEqual(ctypes.sizeof(hm.INPUT), 40)

        worker = hm.HotkeyWorker("<cmd>+<space>")
        worker.start()
        worker.stop()

    def test_url_parsing_and_icon_extraction(self):
        import lnk_resolver
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])

        with tempfile.TemporaryDirectory() as tmp:
            url_file = os.path.join(tmp, "game.url")
            with open(url_file, "w", encoding="utf-8") as f:
                f.write("[InternetShortcut]\nURL=steam://rungameid/123\nIconFile=C:\\Windows\\System32\\cmd.exe\nIconIndex=0\n")
            details = lnk_resolver.resolve_lnk_details(url_file)
            self.assertEqual(details["target"], "steam://rungameid/123")
            self.assertTrue(details["icon_path"].lower().endswith("cmd.exe"))

        img = lnk_resolver.extract_icon_image(sys.executable, size=38)
        self.assertIsNotNone(img)
        self.assertFalse(img.isNull())
        self.assertEqual(img.width(), 38)


class FakeVlc:
    """Répond comme l'interface HTTP de VLC."""
    def __init__(self, state):
        self.state, self.commands = state, []

    def __call__(self, command=""):
        if command:
            self.commands.append(command)
            if command == "pl_forcepause":
                self.state = "paused"
        return self.state


class TestVlcBridge(unittest.TestCase):
    def bridge(self, state):
        from vlc_bridge import VlcBridge
        vlc = FakeVlc(state)
        b, taken = VlcBridge(request=vlc), []
        b.vlc_took_over.connect(lambda: taken.append(1))
        return b, vlc, taken

    def test_launcher_pauses_vlc_then_vlc_takes_keys_back(self):
        b, vlc, taken = self.bridge("playing")
        self.assertFalse(b.owns_keys)
        b.launcher_started(); b.step()
        self.assertEqual((vlc.commands, vlc.state, b.owns_keys), (["pl_forcepause"], "paused", True))
        b.step()
        self.assertTrue(b.owns_keys)
        vlc.state = "playing"; b.step()
        self.assertFalse(b.owns_keys); self.assertEqual(taken, [1])

    def test_no_vlc(self):
        b, vlc, taken = self.bridge("")
        b.launcher_started(); b.step(); b.step()
        self.assertTrue(b.owns_keys); self.assertEqual((vlc.commands, taken, b.vlc_state), ([], [], ""))

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_media_keys_routing(self):
        import hotkey_manager as hm
        owns, got = [False], []
        w = hm.MediaKeyWorker(lambda: owns[0]); w.media_key.connect(got.append)
        prev, nxt, play = hm.VK_MEDIA_PREV_TRACK, hm.VK_MEDIA_NEXT_TRACK, hm.VK_MEDIA_PLAY_PAUSE
        self.assertFalse(w.handle_key(play, "play_pause", True)); self.assertFalse(w.handle_key(play, "play_pause", False))
        owns[0] = True
        self.assertTrue(w.handle_key(prev, "previous", True)); self.assertTrue(w.handle_key(prev, "previous", True))
        owns[0] = False  # la touche relâchée suit la touche enfoncée
        self.assertTrue(w.handle_key(prev, "previous", False))
        owns[0] = True
        self.assertFalse(w.handle_key(nxt, "next", True))
        self.assertEqual(got, ["previous", "next"])


@unittest.skipUnless(youtube_player.HAS_QT_MULTIMEDIA, "QtMultimedia requis")
class TestPlayback(unittest.TestCase):
    """Lecture réelle, volume à zéro."""
    def setUp(self):
        import wave
        from PyQt6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.path = os.path.join(self.tmp.name, "son.wav")
        with wave.open(self.path, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\0\0" * 8000 * 30)
        self.p = youtube_player.YouTubeAudioPlayer(); self.p.set_volume(0)

    def tearDown(self):
        from PyQt6.QtCore import QUrl
        self.p.stop(); self.p._player.setSource(QUrl()); self.tmp.cleanup()

    def wait(self, cond, sec=6):
        import time
        end = time.monotonic() + sec
        while time.monotonic() < end:
            self.app.processEvents()
            if cond():
                return
            time.sleep(0.01)
        self.fail(f"délai dépassé, position {self.p._player.position()}")

    def test_stop_then_play_resumes_and_previous_restarts(self):
        pos = lambda: self.p._player.position()
        self.p.play_local_file(self.path, title="Son", duration=30)
        self.wait(lambda: self.p.is_playing() and pos() > 0)
        self.p.seek_ms(12000); self.wait(lambda: pos() >= 12000)
        self.p.stop(); self.wait(lambda: not self.p.is_active())
        self.p.toggle_pause()
        self.wait(lambda: self.p.is_playing() and 11900 <= pos() < 15000)
        self.p.restart(); self.wait(lambda: self.p.is_playing() and pos() < 3000)
        self.p.seek_ms(9000); self.wait(lambda: pos() >= 9000)
        self.p.toggle_pause(); self.wait(lambda: not self.p.is_playing())
        self.p.restart(); self.wait(lambda: self.p.is_playing() and pos() < 3000)


if __name__ == "__main__":
    unittest.main()
