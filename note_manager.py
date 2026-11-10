# -*- coding: utf-8 -*-
import os
import re


class NoteManager:
    """
    Gestionnaire universel et structuré du fichier Discover.
    Supporte à la fois :
    1. Le format Markdown structuré par sections (## Catégorie, - **Nom** `[Tag]` — Description).
    2. Le format par blocs séparés par une ligne vide (Ligne 1 = Catégorie, Ligne 2 = Nom, Ligne 3 = Description).
    Conserve 100% des données, catégories et descriptions détaillées.
    """

    def __init__(self, path: str):
        if path and os.path.isdir(path):
            candidate = os.path.join(path, "Autres apps.md")
            if os.path.exists(candidate):
                self.file_path = candidate
            else:
                md_files = [f for f in os.listdir(path) if f.lower().endswith((".md", ".txt"))]
                self.file_path = os.path.join(path, md_files[0]) if md_files else path
        else:
            self.file_path = path

    def read_notes(self) -> list[dict]:
        if not self.file_path or not os.path.exists(self.file_path) or os.path.isdir(self.file_path):
            return []

        try:
            with open(self.file_path, "r", encoding="utf-8", errors="replace") as fh:
                content = fh.read()
        except Exception as e:
            print(f"Erreur lecture fichier discover {self.file_path}: {e}")
            return []

        apps = []

        # Détection du format Markdown avec titres ##
        if "\n## " in content or content.startswith("## "):
            current_cat = "Découverte"
            for line in content.splitlines():
                line = line.strip()
                if not line or line.startswith(">") or line == "---" or line.startswith("# ") or re.match(r"^\d+\.", line):
                    continue
                if line.startswith("## "):
                    current_cat = line[3:].strip()
                    continue

                if line.startswith(("- ", "* ")):
                    line_clean = line[2:].strip()
                    m = re.match(r"^\*\*([^*]+)\*\*\s*(.*)$", line_clean)
                    if m:
                        name = m.group(1).strip()
                        rest = m.group(2).strip()
                        parts = re.split(r"\s+[—–-]\s+", rest, maxsplit=1)
                        desc = parts[-1].strip()
                        tag = parts[0].strip().replace("`", "") if len(parts) > 1 else ""
                        full_desc = f"{tag} {desc}".strip() if tag else desc
                        apps.append(self._create_entry(name, full_desc, current_cat))
            if apps:
                return apps

        # Format alternatif par blocs séparés par ligne vide
        raw_sections = [s.strip() for s in re.split(r"\n\s*\n+", content) if s.strip()]
        for sec in raw_sections:
            lines = [l.strip() for l in sec.split("\n") if l.strip()]
            if not lines:
                continue

            raw_cat = lines[0]
            category = re.sub(r"^#+\s*", "", raw_cat).strip()

            items = lines[1:]
            idx = 0
            while idx < len(items):
                app_name = items[idx]
                app_desc = ""
                if idx + 1 < len(items):
                    app_desc = items[idx + 1]
                    idx += 2
                else:
                    idx += 1

                if app_name:
                    clean_name = re.sub(r"^\*\*([^*]+)\*\*.*$", r"\1", app_name)
                    apps.append(self._create_entry(clean_name, app_desc, category))

        return apps

    def _create_entry(self, name: str, description: str, category: str) -> dict:
        url_match = re.search(r"https?://\S+", description)
        target_url = url_match.group(0).rstrip(").,;") if url_match else ""

        return {
            "name": name,
            "path": target_url,
            "url": target_url,
            "category": category if category else "Découverte",
            "description": description,
            "type": "discover"
        }
