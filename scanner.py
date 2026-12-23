import os
import json
import shutil
import subprocess
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from tinytag import TinyTag

AUDIO_EXTS = ('.mp3', '.flac', '.wav', '.ogg', '.m4a', '.wma', '.aac', '.opus')
IMAGE_EXTS = ('.jpg', '.jpeg', '.png', '.bmp', '.gif', '.webp')
COVER_KEYWORDS = ('cover', 'folder', 'front', 'album', 'artwork')

BLACKLIST_DIRS = [
    "Administrative Tools", "System Tools", "Windows PowerShell",
    "Windows Ease of Access", "Accessibility", "Maintenance"
]
BLACKLIST_NAMES = [
    "uninstall", "désinstaller", "help", "readme", "website",
    "homepage", "configuration", "settings", "setup", "install"
]


def scan_games(games_path: str) -> list[dict]:
    """
    Scans for shortcuts (.lnk, .url) in the given games directory.
    Returns a list of dictionaries with 'name', 'path', 'category', 'type'.
    """
    games = []
    if not games_path or not os.path.exists(games_path):
        return games

    try:
        # Top-level shortcuts
        for entry in os.scandir(games_path):
            if entry.is_file() and entry.name.lower().endswith(('.lnk', '.url')):
                name = os.path.splitext(entry.name)[0]
                games.append({
                    "name": name,
                    "path": entry.path,
                    "category": "Jeux",
                    "description": "Jeu détecté",
                    "type": "game"
                })

        # Subdirectories (Category / Game folders)
        for entry in os.scandir(games_path):
            if entry.is_dir():
                genre = entry.name
                for sub in os.scandir(entry.path):
                    if sub.is_file() and sub.name.lower().endswith(('.lnk', '.url')):
                        name = os.path.splitext(sub.name)[0]
                        games.append({
                            "name": name,
                            "path": sub.path,
                            "category": genre,
                            "description": genre,
                            "type": "game"
                        })
                    elif sub.is_dir():
                        for deep in os.scandir(sub.path):
                            if deep.is_file() and deep.name.lower().endswith(('.lnk', '.url')):
                                name = os.path.splitext(deep.name)[0]
                                games.append({
                                    "name": name,
                                    "path": deep.path,
                                    "category": genre,
                                    "description": genre,
                                    "type": "game"
                                })
    except Exception as e:
        print(f"Error scanning games: {e}")

    return sorted(games, key=lambda x: x["name"].lower())


def scan_portable_apps(portable_path: str) -> list[dict]:
    """
    Scans for portable apps in subdirectories (categories).
    Deduplicates .lnk vs .exe so shortcuts are preferred over raw executables.
    """
    apps = []
    if not portable_path or not os.path.exists(portable_path):
        return apps

    try:
        for cat_entry in os.scandir(portable_path):
            if not cat_entry.is_dir():
                continue
            category = cat_entry.name

            candidates = []
            for entry in os.scandir(cat_entry.path):
                if not entry.is_file() or not entry.name.lower().endswith(".lnk"):
                    continue
                if "uninstall" in entry.name.lower():
                    continue
                candidates.append((entry.name, entry.path))

            for filename, path in candidates:
                name = filename[:-4]
                if name.lower().endswith(".exe"):
                    name = name[:-4]
                apps.append({
                    "name": name,
                    "path": path,
                    "category": category,
                    "description": "",
                    "type": "portable"
                })
    except Exception as e:
        print(f"Error scanning portable apps: {e}")

    return sorted(apps, key=lambda x: (x["category"].lower(), x["name"].lower()))


def _resolve_system_exe(exe_name: str, fallback_rel: str) -> str:
    found = shutil.which(exe_name)
    if found and os.path.exists(found):
        return found
    sys_root = os.environ.get("SystemRoot", r"C:\Windows")
    cand = os.path.join(sys_root, fallback_rel)
    return cand if os.path.exists(cand) else exe_name


def _scan_store_apps() -> list[dict]:
    if os.name != "nt":
        return []

    try:
        result = subprocess.run(
            [
                "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
                "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            creationflags=0x08000000,
            check=False,
        )
        if result.returncode != 0 or not result.stdout.strip():
            return []

        entries = json.loads(result.stdout)
        if isinstance(entries, dict):
            entries = [entries]
        if not isinstance(entries, list):
            return []

        apps = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("Name") or "").strip()
            app_id = str(entry.get("AppID") or "").strip()
            if not name or not app_id:
                continue
            apps.append({
                "name": name,
                "path": f"shell:AppsFolder\\{app_id}",
                "category": "Microsoft Store",
                "description": "Application Microsoft Store",
                "type": "local",
            })
        return apps
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return []


def scan_local() -> list[dict]:
    """
    Scans Windows Start Menu for installed applications.
    Includes elevated CMD & PowerShell and filters out uninstallers.
    """
    cmd_path = _resolve_system_exe("cmd.exe", os.path.join("System32", "cmd.exe"))
    ps_path = _resolve_system_exe("powershell.exe", os.path.join("System32", "WindowsPowerShell", "v1.0", "powershell.exe"))

    apps = [
        {
            "name": "Invite de commandes (Admin)",
            "path": cmd_path,
            "category": "Système (Admin)",
            "description": "Invite de commandes Windows avec privilèges administrateur (CMD Admin)",
            "type": "local",
            "is_admin": True
        },
        {
            "name": "PowerShell (Admin)",
            "path": ps_path,
            "category": "Système (Admin)",
            "description": "Console Windows PowerShell avec privilèges administrateur (PowerShell Admin)",
            "type": "local",
            "is_admin": True
        }
    ]
    paths = []
    if "ProgramData" in os.environ:
        paths.append(os.path.join(os.environ["ProgramData"], r"Microsoft\Windows\Start Menu\Programs"))
    if "APPDATA" in os.environ:
        paths.append(os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs"))

    seen_paths = set()
    seen_names = set()

    for path in paths:
        if not os.path.exists(path):
            continue

        for root, _dirs, files in os.walk(path):
            if any(blk in root for blk in BLACKLIST_DIRS):
                continue

            for file in files:
                if not file.lower().endswith(".lnk"):
                    continue
                if any(blk in file.lower() for blk in BLACKLIST_NAMES):
                    continue

                full_path = os.path.join(root, file)
                if full_path in seen_paths:
                    continue
                seen_paths.add(full_path)

                name = os.path.splitext(file)[0]
                if name.lower() in seen_names:
                    continue
                seen_names.add(name.lower())

                lower_root = root.lower()
                category = "Windows" if any(w in lower_root for w in ["accessories", "windows", "system"]) else "Local"

                apps.append({
                    "name": name,
                    "path": full_path,
                    "category": category,
                    "description": "",
                    "type": "local"
                })

    seen_names.update(item["name"].lower() for item in apps)
    for store_app in _scan_store_apps():
        if store_app["name"].lower() not in seen_names:
            seen_names.add(store_app["name"].lower())
            apps.append(store_app)

    return sorted(apps, key=lambda x: x["name"].lower())


def scan_music(music_path: str, cache_dir: str = "cache") -> list[dict]:
    """
    Scans music library relying strictly on audio file metadata (TinyTag).
    Uses a differential cache (mtime + size) for ultra-fast startup (< 50 ms).
    Groups tracks by (artist, album) into albums, with full track indexing.
    """
    if not music_path or not os.path.exists(music_path):
        return []

    os.makedirs(cache_dir, exist_ok=True)
    cache_file = os.path.join(cache_dir, "music_cache.json")

    cache = {}
    if os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cache = json.load(f)
        except Exception:
            cache = {}

    cache_updated = False
    albums_map = defaultdict(lambda: {
        "name": "",
        "category": "",  # Artist
        "path": "",
        "description": "",
        "type": "music",
        "tracks": [],
        "cover": "",
        "_total_duration": 0.0,
        "_folder": "",
    })

    try:
        for root, _dirs, files in os.walk(music_path):
            for fn in files:
                if not fn.lower().endswith(AUDIO_EXTS):
                    continue

                fp = os.path.join(root, fn)
                try:
                    st = os.stat(fp)
                    mtime = st.st_mtime
                    size = st.st_size
                except OSError:
                    continue

                # Check cache first
                entry = cache.get(fp)
                if not (entry and entry.get("mtime") == mtime and entry.get("size") == size):
                    # Read metadata purely from audio tags
                    title = ""
                    artist = ""
                    album_name = ""
                    track_num = None
                    duration = 0.0

                    try:
                        tag = TinyTag.get(fp)
                        artist = (tag.artist or "").strip()
                        album_name = (tag.album or "").strip()
                        title = (tag.title or "").strip()
                        track_num = _parse_track_number(tag.track)
                        duration = tag.duration or 0.0
                    except Exception:
                        pass

                    # Fallbacks if tags are completely missing
                    if not title:
                        title = os.path.splitext(fn)[0]
                    if not artist:
                        artist = "Artiste Inconnu"
                    if not album_name:
                        album_name = "Single / Inconnu"

                    entry = {
                        "path": fp,
                        "mtime": mtime,
                        "size": size,
                        "title": title,
                        "artist": artist,
                        "album": album_name,
                        "track_num": track_num,
                        "duration": duration,
                        "folder": root,
                    }
                    cache[fp] = entry
                    cache_updated = True

                # Group by (artist, album)
                artist = entry.get("artist") or "Artiste Inconnu"
                album_name = entry.get("album") or "Single / Inconnu"
                key = (artist.lower(), album_name.lower())

                album_obj = albums_map[key]
                album_obj["name"] = album_name
                album_obj["category"] = artist
                if not album_obj["path"]:
                    album_obj["path"] = entry.get("folder", root)
                album_obj["_folder"] = entry.get("folder", root)

                album_obj["tracks"].append({
                    "name": entry.get("title", ""),
                    "path": entry.get("path", fp),
                    "artist": artist,
                    "album": album_name,
                    "track_num": entry.get("track_num"),
                    "duration": entry.get("duration", 0.0),
                })
                album_obj["_total_duration"] += entry.get("duration", 0.0)

        # Save cache if new/modified files were found
        if cache_updated:
            try:
                with open(cache_file, "w", encoding="utf-8") as f:
                    json.dump(cache, f, ensure_ascii=False)
            except Exception as e:
                print(f"Error saving music cache: {e}")

        # Post-process albums
        albums = []
        for (artist_key, album_key), album in albums_map.items():
            folder = album.pop("_folder")
            album["cover"] = _find_cover_art(folder) or _extract_embedded_cover(
                album["tracks"], os.path.join(os.path.dirname(cache_file), "covers"))

            # Sort tracks by track number, then by name
            album["tracks"].sort(
                key=lambda t: (
                    t["track_num"] if t["track_num"] is not None else 9999,
                    t["name"].lower()
                )
            )

            total_secs = album.pop("_total_duration")
            n_tracks = len(album["tracks"])
            total_mins = int(total_secs) // 60
            remaining_secs = int(total_secs) % 60
            album["description"] = f"{n_tracks} pistes · {total_mins}:{remaining_secs:02d}"

            albums.append(album)

        # Sort albums primarily by artist, then album name
        return sorted(albums, key=lambda a: (a["category"].lower(), a["name"].lower()))

    except Exception as e:
        print(f"Error scanning music: {e}")
        return []


def _parse_track_number(raw_track) -> int | None:
    if raw_track is None:
        return None
    try:
        s = str(raw_track).split("/")[0].strip()
        return int(s)
    except (ValueError, TypeError):
        return None


def _find_cover_art(folder: str) -> str:
    """Finds album cover art within the folder."""
    if not folder or not os.path.exists(folder):
        return ""
    first_image = ""
    try:
        for entry in os.scandir(folder):
            if not entry.is_file():
                continue
            lower = entry.name.lower()
            if not lower.endswith(IMAGE_EXTS):
                continue
            if any(kw in lower for kw in COVER_KEYWORDS):
                return entry.path
            if not first_image:
                first_image = entry.path
    except OSError:
        pass
    return first_image


def _extract_embedded_cover(tracks: list, covers_dir: str) -> str:
    """Extracts the album art embedded in the audio tags (ID3 APIC, FLAC, MP4...)
    of the first track that has one, cached as an image file on disk."""
    import hashlib
    for t in tracks[:4]:
        fp = t.get("path", "")
        if not fp or not os.path.isfile(fp):
            continue
        try:
            st = os.stat(fp)
            key = hashlib.md5(f"{fp}|{st.st_mtime}|{st.st_size}".encode("utf-8")).hexdigest()
        except OSError:
            continue
        for ext in (".jpg", ".png", ".none"):
            cached = os.path.join(covers_dir, key + ext)
            if os.path.exists(cached):
                if ext == ".none":
                    break
                return cached
        else:
            try:
                tag = TinyTag.get(fp, image=True)
                img = tag.images.any if getattr(tag, "images", None) else None
                data = img.data if img is not None else None
                os.makedirs(covers_dir, exist_ok=True)
                if data:
                    ext = ".png" if data[:8].startswith(b"\x89PNG") else ".jpg"
                    out = os.path.join(covers_dir, key + ext)
                    with open(out, "wb") as f:
                        f.write(data)
                    return out
                open(os.path.join(covers_dir, key + ".none"), "w").close()
            except Exception:
                pass
    return ""


def extract_note_text(file_path: str) -> str:
    """Extracts searchable lowercase text from .txt, .md, .json, .docx, and .odt files."""
    if not file_path or not os.path.isfile(file_path):
        return ""
    low = file_path.lower()
    try:
        if low.endswith(('.txt', '.md', '.json', '.csv', '.log', '.ini', '.py')):
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                return f.read()
        if low.endswith('.docx'):
            with zipfile.ZipFile(file_path, 'r') as zf:
                if 'word/document.xml' in zf.namelist():
                    root = ET.fromstring(zf.read('word/document.xml'))
                    return " ".join(root.itertext())
        if low.endswith('.odt'):
            with zipfile.ZipFile(file_path, 'r') as zf:
                if 'content.xml' in zf.namelist():
                    root = ET.fromstring(zf.read('content.xml'))
                    return " ".join(root.itertext())
    except Exception:
        pass
    return ""


def scan_notes_files(notes_path: str) -> list[dict]:
    """Scans a directory for document files (.txt, .md, .pdf, .docx, .odt)."""
    documents = []
    if not notes_path or not os.path.exists(notes_path):
        return documents

    valid_exts = ('.txt', '.md', '.pdf', '.docx', '.odt')
    try:
        for root, _dirs, files in os.walk(notes_path):
            for file in files:
                if file.lower().endswith(valid_exts):
                    name = os.path.splitext(file)[0]
                    full_path = os.path.join(root, file)
                    rel_dir = os.path.relpath(root, notes_path)
                    category = "Docs" if rel_dir == "." else f"Docs - {rel_dir}"
                    documents.append({
                        "name": name,
                        "path": full_path,
                        "category": category,
                        "description": full_path,
                        "type": "notes"
                    })
    except Exception as e:
        print(f"Error scanning notes files: {e}")

    return sorted(documents, key=lambda x: x["name"].lower())
