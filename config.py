import os
import json
import copy

DEFAULT_CONFIG = {
    "hotkey": "<cmd>+<space>",
    "theme": "braise",
    "opacity": 0.98,
    "always_on_top": True,
    "db_path": "",  # Empty means default apps.json in app directory
    "roots": {
        "games": "D:/Jeux",
        "portable": "e:\\App\\All",
        "notes": "e:\\Reste\\Docs\\Notes",            # Directory for Notes tab
        "doc_notes": "e:\\Reste\\Docs\\Notes",        # Directory for Notes tab
        "discover": "e:\\Reste\\Docs\\Notes\\Applications & Logithèque.md",
        "music": "e:\\Musique",
    },
    "app_list_file": "",
    "hidden_apps": [],
    "tabs": {
        "order": ["portable", "games", "local", "discover", "music", "notes"],
        "disabled": []
    }
}

DEFAULT_TABS = [
    {"key": "portable", "label": "Portable", "icon": "📦"},
    {"key": "games",    "label": "Jeux",     "icon": "🎮"},
    {"key": "local",    "label": "Local",    "icon": "💻"},
    {"key": "discover", "label": "Discover", "icon": "💡"},
    {"key": "music",    "label": "Musique",  "icon": "🎵"},
    {"key": "notes",    "label": "Notes",    "icon": "📝"},
]


def resolve_discover_file(discover_path: str, notes_dir: str = "") -> str:
    """
    Resolves the Discover Markdown file cleanly.
    If the configured path (e.g. legacy 'Autres apps.md') is missing, looks in
    notes_dir (or parent dir) for 'Autres apps.md', 'Applications & Logithèque.md',
    or '_Archives_Anciennes_Notes/Autres apps.md'.
    """
    if discover_path and os.path.isfile(discover_path):
        return discover_path

    search_dirs = []
    if discover_path and os.path.isdir(discover_path):
        search_dirs.append(discover_path)
    if notes_dir and os.path.isdir(notes_dir):
        search_dirs.append(notes_dir)
    if discover_path:
        parent = os.path.dirname(discover_path)
        if parent and os.path.isdir(parent) and parent not in search_dirs:
            search_dirs.append(parent)

    candidates = (
        "Autres apps.md",
        "Applications & Logithèque.md",
        os.path.join("_Archives_Anciennes_Notes", "Autres apps.md"),
    )
    for base in search_dirs:
        for rel in candidates:
            cand = os.path.join(base, rel)
            if os.path.isfile(cand):
                return cand
    return discover_path or ""


class ConfigManager:
    """
    Manages loading, validating, portable drive remapping,
    and saving of the application configuration and items.
    """

    def __init__(self, base_dir: str = None):
        if base_dir is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
        self.base_dir = base_dir
        self.default_db_file = os.path.join(self.base_dir, "apps.json")
        self.db_file = self.default_db_file
        self.data = self._load()

    def _resolve_db_path(self, path: str) -> str:
        """Absolute location of a stored db_path. Relative paths start from the app directory."""
        path = (path or "").strip()
        if not path:
            return self.default_db_file
        full = os.path.normpath(os.path.join(self.base_dir, path))
        return os.path.join(full, "apps.json") if os.path.isdir(full) else full

    def _storable_db_path(self, path: str) -> str:
        """
        Form of db_path written to disk: "" for the default file, relative inside
        the app directory, so moving the app never leaves a path to its old folder.
        Only a file chosen outside the app directory stays absolute.
        """
        full = self._resolve_db_path(path)
        if os.path.normcase(full) == os.path.normcase(os.path.normpath(self.default_db_file)):
            return ""
        try:
            rel = os.path.relpath(full, self.base_dir)
        except ValueError:  # other drive
            return full
        return full if rel.split(os.sep)[0] == os.pardir else rel

    def get_db_path(self) -> str:
        return self._resolve_db_path(self.data.get("config", {}).get("db_path", ""))

    def set_db_path(self, new_path: str):
        self.data.setdefault("config", {})["db_path"] = self._storable_db_path(new_path)
        self.db_file = self.get_db_path()

    def _load(self) -> dict:
        db_path = self.default_db_file
        if os.path.exists(self.default_db_file):
            try:
                with open(self.default_db_file, "r", encoding="utf-8") as f:
                    tmp = json.load(f)
                    custom = tmp.get("config", {}).get("db_path", "").strip()
                    if custom and os.path.isfile(self._resolve_db_path(custom)):
                        db_path = self._resolve_db_path(custom)
            except Exception:
                pass

        self.db_file = db_path

        data = {
            "config": copy.deepcopy(DEFAULT_CONFIG),
            "portable": [],
            "local": [],
            "discover": [],
            "games": [],
            "music": [],
            "notes": []
        }

        if os.path.exists(self.db_file):
            try:
                with open(self.db_file, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    if isinstance(loaded, dict):
                        cfg = loaded.get("config", {})
                        for k, v in DEFAULT_CONFIG.items():
                            if k not in cfg:
                                cfg[k] = copy.deepcopy(v)
                        data["config"] = cfg
                        for k in ["portable", "local", "discover", "games", "music", "notes"]:
                            if k in loaded and isinstance(loaded[k], list):
                                data[k] = loaded[k]
            except Exception as e:
                print(f"Error loading {self.db_file}: {e}")

        # The file really loaded wins over the path written in it: a missing or
        # moved location must not be recreated by the next save.
        data["config"]["db_path"] = self._storable_db_path(self.db_file)

        # One-shot migration to the signature themes (Braise / Papier)
        cfg = data["config"]
        if cfg.get("style_version", 0) < 2:
            cfg["theme"] = {"light": "papier"}.get(cfg.get("theme", "dark"), "braise")
            cfg["style_version"] = 2

        # Portable USB drive letter adaptation
        self._remap_portable_drives(data)

        # Smart migration of roots for notes folder vs discover file
        roots = data.get("config", {}).get("roots", {})
        notes_val = roots.get("notes", "")

        if notes_val and os.path.isfile(notes_val):
            if not roots.get("discover"):
                roots["discover"] = notes_val
            parent_dir = os.path.dirname(notes_val)
            roots["notes"] = parent_dir
            roots["doc_notes"] = parent_dir
        elif notes_val and os.path.isdir(notes_val):
            if not roots.get("doc_notes"):
                roots["doc_notes"] = notes_val
        elif not roots.get("doc_notes"):
            if roots.get("notes") and os.path.isdir(roots.get("notes")):
                roots["doc_notes"] = roots["notes"]

        notes_dir = roots.get("doc_notes") or roots.get("notes", "")
        resolved_discover = resolve_discover_file(roots.get("discover", ""), notes_dir)
        if resolved_discover:
            roots["discover"] = resolved_discover

        return data

    def _remap_portable_drives(self, data: dict):
        current_drive = os.path.splitdrive(self.base_dir)[0]
        if not current_drive:
            return

        roots = data.get("config", {}).get("roots", {})
        for key, path in list(roots.items()):
            if path and len(path) > 1 and path[1] == ":":
                if os.path.exists(path):
                    continue
                if not path.lower().startswith(current_drive.lower()):
                    new_path = current_drive + path[2:]
                    if os.path.exists(new_path):
                        roots[key] = new_path

        app_list_file = data.get("config", {}).get("app_list_file", "")
        if app_list_file and len(app_list_file) > 1 and app_list_file[1] == ":":
            if not app_list_file.lower().startswith(current_drive.lower()):
                new_list = current_drive + app_list_file[2:]
                if os.path.exists(os.path.dirname(new_list)):
                    data["config"]["app_list_file"] = new_list

    def save(self):
        target_path = self.get_db_path()
        target_dir = os.path.dirname(target_path)
        try:
            if target_dir:
                os.makedirs(target_dir, exist_ok=True)
        except OSError as e:
            print(f"Error creating directory {target_dir}: {e}")
            return

        save_dict = {
            "config": self.data.get("config", DEFAULT_CONFIG),
            "portable": [],
            "local": [],
            "discover": [],
            "games": []
        }

        # Persist non-scanned custom items
        for key in ["portable", "local", "discover", "games"]:
            for item in self.data.get(key, []):
                if not item.get("is_scanned", False):
                    save_dict[key].append(item)

        try:
            with open(target_path, "w", encoding="utf-8") as f:
                json.dump(save_dict, f, indent=4, ensure_ascii=False)

            if os.path.normcase(os.path.abspath(target_path)) != os.path.normcase(os.path.abspath(self.default_db_file)):
                with open(self.default_db_file, "w", encoding="utf-8") as f:
                    json.dump({"config": {"db_path": self._storable_db_path(target_path)}}, f, indent=4)
        except Exception as e:
            print(f"Error saving data to {target_path}: {e}")

    @property
    def config(self) -> dict:
        return self.data.get("config", DEFAULT_CONFIG)

    @property
    def roots(self) -> dict:
        return self.config.get("roots", {})

    @property
    def tab_order(self) -> list:
        return self.config.get("tabs", {}).get("order", [t["key"] for t in DEFAULT_TABS])

    @property
    def disabled_tabs(self) -> set:
        return set(self.config.get("tabs", {}).get("disabled", []))
