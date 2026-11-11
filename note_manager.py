# -*- coding: utf-8 -*-
import os
import re


class NoteManager:
    """
    Gestionnaire universel et structuré du fichier Discover (Autres apps.md /
    Applications & Logithèque.md).
    Supporte à la fois :
    1. Le format Markdown structuré par sections (## Catégorie, - **Nom** `[Tag]` — Description).
    2. Le format par blocs séparés par une ligne vide.
    Conserve 100% des données, catégories, tags, liens et descriptions détaillées.
    """

    def __init__(self, path: str):
        self.file_path = self._resolve_path(path)

    @staticmethod
    def _resolve_path(path: str) -> str:
        if not path:
            return ""
        if os.path.isfile(path):
            return path
        if os.path.isdir(path):
            for cand_name in (
                "Autres apps.md",
                "Applications & Logithèque.md",
                os.path.join("_Archives_Anciennes_Notes", "Autres apps.md"),
            ):
                cand = os.path.join(path, cand_name)
                if os.path.isfile(cand):
                    return cand
            try:
                md_files = [f for f in os.listdir(path) if f.lower().endswith((".md", ".txt"))]
                if md_files:
                    return os.path.join(path, md_files[0])
            except OSError:
                pass
            return path

        # Fallback if explicit file path no longer exists (e.g. moved to Applications & Logithèque.md)
        parent = os.path.dirname(path)
        if parent and os.path.isdir(parent):
            for cand_name in (
                "Applications & Logithèque.md",
                "Autres apps.md",
                os.path.join("_Archives_Anciennes_Notes", "Autres apps.md"),
            ):
                cand = os.path.join(parent, cand_name)
                if os.path.isfile(cand):
                    return cand
        return path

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
        cat_order = {}

        # Détection du format Markdown avec titres ##
        if "\n## " in content or content.startswith("## "):
            current_cat = "Découverte"
            for line in content.splitlines():
                line = line.strip()
                if not line or line.startswith(">") or line == "---" or line.startswith("# ") or re.match(r"^\d+\.", line):
                    continue
                if line.startswith("## "):
                    heading = line[3:].strip()
                    # Ignore summary section headings if empty of items later
                    current_cat = heading
                    if current_cat not in cat_order:
                        cat_order[current_cat] = len(cat_order)
                    continue

                if line.startswith(("- ", "* ")):
                    line_clean = line[2:].strip()
                    m = re.match(r"^\*\*([^*]+)\*\*\s*(.*)$", line_clean)
                    if m:
                        name = m.group(1).strip()
                        rest = m.group(2).strip()
                        parts = re.split(r"\s+[—–-]\s+", rest, maxsplit=1)
                        if len(parts) > 1:
                            tag = parts[0].strip().replace("`", "")
                            desc = parts[1].strip()
                        else:
                            tag = ""
                            desc = rest
                        full_desc = f"{tag} — {desc}".strip(" —") if tag and desc else (tag or desc)
                        if current_cat not in cat_order:
                            cat_order[current_cat] = len(cat_order)
                        apps.append(self._create_entry(
                            name=name,
                            description=full_desc,
                            category=current_cat,
                            tag=tag,
                            cat_index=cat_order[current_cat],
                        ))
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
            if category not in cat_order:
                cat_order[category] = len(cat_order)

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
                    apps.append(self._create_entry(
                        name=clean_name,
                        description=app_desc,
                        category=category,
                        cat_index=cat_order[category],
                    ))

        return apps

    def add_note(self, name: str, description: str, category: str = "Découverte", tag: str = "") -> bool:
        """Ajoute une nouvelle entrée structurée dans le fichier Discover sous sa catégorie."""
        if not self.file_path:
            return False

        name = (name or "").strip()
        if not name:
            return False
        description = (description or "").strip()
        category = (category or "Découverte").strip()
        tag_part = f" `[{tag.strip('[] ')}]`" if tag else ""
        desc_part = f" — {description}" if description else ""
        new_line = f"- **{name}**{tag_part}{desc_part}"

        try:
            parent_dir = os.path.dirname(self.file_path)
            if parent_dir:
                os.makedirs(parent_dir, exist_ok=True)

            if os.path.exists(self.file_path):
                with open(self.file_path, "r", encoding="utf-8", errors="replace") as fh:
                    lines = fh.read().splitlines()
            else:
                lines = ["# 📦 Applications & Découvertes", ""]

            target_header = f"## {category}"
            insert_idx = None
            for i, ln in enumerate(lines):
                if ln.strip().lower() == target_header.lower():
                    insert_idx = i + 1
                    while insert_idx < len(lines) and not lines[insert_idx].strip().startswith("## ") and lines[insert_idx].strip() != "---":
                        insert_idx += 1
                    break

            if insert_idx is not None:
                while insert_idx > 0 and not lines[insert_idx - 1].strip():
                    insert_idx -= 1
                lines.insert(insert_idx, new_line)
            else:
                if lines and lines[-1].strip():
                    lines.append("")
                lines.extend(["---", "", target_header, "", new_line])

            with open(self.file_path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
            return True
        except Exception as e:
            print(f"Erreur ajout note discover {self.file_path}: {e}")
            return False

    def _create_entry(self, name: str, description: str, category: str, tag: str = "", cat_index: int = 0) -> dict:
        url_match = re.search(r"https?://[^\s\)\]>]+", description)
        target_url = url_match.group(0).rstrip(").,;") if url_match else ""

        return {
            "name": name,
            "path": target_url,
            "url": target_url,
            "tag": tag,
            "category": category if category else "Découverte",
            "category_index": cat_index,
            "description": description,
            "type": "discover"
        }
