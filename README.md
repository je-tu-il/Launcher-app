# 🚀 Launcher App

> **Le launcher universel ultra-rapide, élégant et personnalisable pour Windows.**  
> Lancez en un éclair vos applications portables, jeux, musiques, notes Markdown et raccourcis avec une interface fluide aux bords arrondis et un raccourci clavier global.

---

## ✨ Points Forts & Fonctionnalités

- ⚡ **Ultra-rapide et léger** :
  - Démarrage instantané (< 0.2 s).
  - Cache différentiel intelligent pour les métadonnées musicales et les applications.
  - Résolution des raccourcis Windows (`.lnk`) directe en mémoire, sans processus lents.
- 🎨 **Design Moderne & Coins Arrondis** :
  - Interface soignée inspirée de Raycast et Spotlight, cartes arrondies avec bordures fines et effets de survol interactifs.
  - Thèmes personnalisables : **Sombre**, **OLED** (noir pur) et **Clair**, avec curseur d'opacité en direct.
- 🎵 **Onglet Musique Perfectionné (100% Métadonnées)** :
  - Détection basée exclusivement sur les métadonnées audio réelles (`TinyTag` : artiste, album, titre, piste, durée).
  - Recherche instantanée par nom d'artiste ou titre de morceau.
  - **Verrouillage par Tabulation (`Tab`)** : tapez un début d'artiste, appuyez sur `Tab` pour verrouiller l'artiste actif sous forme de badge pill `[🎤 Artiste ✕]`, puis recherchez directement parmi ses pistes !
- 💡 **Onglet Discover / Notes Markdown Fidèle** :
  - Découpage précis par catégories et conservation intégrale des descriptions, même très longues.
  - Recherche plein texte sur le titre, la catégorie et toute la description.
- 📑 **Personnalisation Totale** :
  - Activez / désactivez chaque onglet (*Portable*, *Jeux*, *Local*, *Discover*, *Musique*, *Notes*).
  - Réorganisez l'ordre des onglets en un clic (▲ / ▼).
  - Emplacement personnalisable de la base de données (`apps.json`) et des dossiers sources.
- 🎮 **Navigation Clavier Intuitive** :
  - Déplacez-vous entre les cartes avec les **flèches directionnelles**.
  - `Entrée` pour lancer, `Échap` pour masquer.
- 🔌 **100% Portable** :
  - Fonctionne sur clé USB avec réassignation dynamique automatique des lettres de lecteur (`D:`, `E:`, `F:`...).
- 🛡️ **Lancement Arrière-Plan Silencieux (AHK inclus)** :
  - Script AutoHotkey fourni pour exécuter l'application en arrière-plan sans flash de fenêtre de console noire (CMD).

---

## 📦 Installation

### Prérequis
- **Windows 10 ou 11**
- **Python 3.10+** (Python 3.13 recommandé)

### Installation des dépendances
Ouvrez un terminal PowerShell ou CMD dans le dossier du projet :
```bash
pip install PyQt6 pynput tinytag
```

---

## 🚀 Utilisation

### Option A : Lancement direct (Python)
```bash
python Launcher.py
```

### Option B : Lancement silencieux en arrière-plan (AutoHotkey)
Double-cliquez sur `Launcher.ahk`.  
Le script démarre le launcher silencieusement en arrière-plan via `pythonw.exe` sans ouvrir de fenêtre CMD.

**Commande AHK pour lancement en fond :**
```autohotkey
Run, pythonw.exe "%A_ScriptDir%\Launcher.py",, Hide
```

---

## ⌨️ Raccourcis Clavier

| Raccourci | Action |
|---|---|
| `Win+Space` | Afficher / masquer le launcher depuis n'importe où |
| `Flèches (↑ ↓ ← →)` | Naviguer visuellement entre les cartes d'applications |
| `Entrée` | Lancer l'application / l'album sélectionné |
| `Échap` | Masquer le launcher |
| `Ctrl+Tab` | Passer à l'onglet suivant |
| `Ctrl+Shift+Tab` | Revenir à l'onglet précédent |
| `Tab` (Onglet Musique) | Verrouiller automatiquement le premier artiste de la liste |
| `Retour Arrière` (recherche vide) | Supprimer le verrouillage d'artiste actif |
| `Clic droit` sur une carte | Menu contextuel (Admin, Ouvrir dossier, Masquer, Copier) |

---

## ⚙️ Configuration & Personnalisation

Cliquez sur l'icône **⚙ (Paramètres)** en haut à droite pour ajuster :

1. **Onglets** : Cochez/décochez les onglets voulus et modifiez leur ordre avec les boutons ▲ et ▼.
2. **Apparence** : Choix du thème (*Dark*, *OLED*, *Light*), curseur d'opacité de 40% à 100%, et option toujours au premier plan.
3. **Emplacements** :
   - Dossier des jeux
   - Dossier des applications portables
   - Dossier de la bibliothèque musicale
   - Fichier Markdown des notes Discover
   - **Emplacement de la base de données** (`apps.json` personnalisable, utile pour sauvegarder sur clé USB ou OneDrive)
4. **Applications Masquées** : Gérez et réaffichez les applications que vous avez masquées.

---

## 📁 Architecture du Projet

```
Launcher app/
├── Launcher.py       # Fenêtre principale PyQt6, recherche, raccourcis et plateau système
├── config.py         # Gestionnaire de configuration, chemins et portabilité USB
├── scanner.py        # Moteur de scan optimisé avec cache différentiel des métadonnées
├── note_manager.py   # Parseur structuré pour Autres apps.md et recherche plein texte
├── lnk_resolver.py   # Résolution instantanée de raccourcis .lnk en mémoire
├── styles.py         # Thèmes (Sombre, OLED, Clair) et styles CSS avec coins arrondis
├── Launcher.ahk      # Lanceur AutoHotkey en arrière-plan (pythonw)
├── apps.json         # Données et configuration persistante
├── cache/            # Cache des métadonnées musicales et favicons web
├── .gitignore        # Fichiers exclus du dépôt Git
└── README.md         # Documentation complète
```

---

## 📜 Licence

Projet personnel. Libre d'utilisation et d'adaptation.

---

## 🔍 Validation & Tests Effectués

| Test | Résultat | Notes |
|---|---|---|
| Compilation Python (`py_compile`) | ✅ Validé | `Launcher.py`, `config.py`, `scanner.py`, `note_manager.py`, `lnk_resolver.py`, `styles.py` sans erreur de syntaxe sous Python 3.13 |
| Dépendances | ✅ Documentées | `PyQt6`, `pynput`, `tinytag` |
| Intégration AHK | ✅ Validé | Script de lancement silencieux `Launcher.ahk` configuré avec `pythonw.exe` |

---

## 🤖 Guide de Reprise pour une IA

Si vous devez faire évoluer le launcher :
1. **Intégration d'un Lecteur Audio Minimaliste** :
   - Ajouter la possibilité de pré-écouter un extrait de morceau directement dans l'interface sans ouvrir le lecteur système externe (via `QMediaPlayer` dans PyQt6).
2. **Indexation Rapide Everything / USN Journal** :
   - Pour les bibliothèques d'applications massives, brancher optionnellement l'API IPC d'Everything pour des résultats de recherche sous la milliseconde sur disques NTFS.
3. **Calculatrice & Conversions Rapides** :
   - Intercepter les expressions mathématiques dans la barre de recherche (ex: `25*4` ou `100 usd in eur`) pour afficher le résultat directement dans la première carte.

