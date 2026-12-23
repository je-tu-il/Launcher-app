# -*- coding: utf-8 -*-
# --- Color Palettes, Qt Palette Builder & Stylesheets ---

from PyQt6.QtGui import QPalette, QColor

PALETTES = {
    # --- Signature theme: "Braise" (ink + ember amber, unique to the Launcher) ---
    "braise": {
        "is_dark":       True,
        "bg_window":     "#100e0c",
        "bg_surface":    "#171411",
        "bg_card":       "#1c1916",
        "bg_card_hover": "#26211b",
        "bg_card_active":"#2f2619",
        "bg_input":      "#0c0a09",
        "border":        "#2b2620",
        "border_hover":  "#4a3f32",
        "border_focus":  "#f59e0b",
        "text_primary":  "#f7f1e8",
        "text_secondary":"#cdbfad",
        "text_muted":    "#8f8272",
        "accent":        "#f59e0b",
        "accent_soft":   "#2e2312",
        "accent_hover":  "#fbbf24",
        "accent_fg":     "#1a1208",
        "danger":        "#f87171",
        "tab_active_bg": "#2e2312",
        "tab_active_fg": "#fbbf24",
        "badge_bg":      "#33260f",
        "badge_fg":      "#fcd34d",
        "scrollbar":     "#3a3229",
        "scrollbar_hover":"#5c4f3f",
    },
    # --- Signature light theme: "Papier" (warm paper, high-contrast ink) ---
    "papier": {
        "is_dark":       False,
        "bg_window":     "#f4efe6",
        "bg_surface":    "#fbf8f2",
        "bg_card":       "#fffdf9",
        "bg_card_hover": "#f1e7d6",
        "bg_card_active":"#fde9c8",
        "bg_input":      "#ffffff",
        "border":        "#d9ccb8",
        "border_hover":  "#9c8a70",
        "border_focus":  "#c2410c",
        "text_primary":  "#1c1712",
        "text_secondary":"#3a3128",
        "text_muted":    "#6b5d4d",
        "accent":        "#c2410c",
        "accent_soft":   "#fde9c8",
        "accent_hover":  "#9a3412",
        "accent_fg":     "#ffffff",
        "danger":        "#b91c1c",
        "tab_active_bg": "#1c1712",
        "tab_active_fg": "#fbf8f2",
        "badge_bg":      "#fde9c8",
        "badge_fg":      "#7c2d12",
        "scrollbar":     "#c9b89e",
        "scrollbar_hover":"#8a7860",
    },
    "dark": {
        "is_dark":       True,
        "bg_window":     "#11131a",
        "bg_surface":    "#181b24",
        "bg_card":       "#1d202d",
        "bg_card_hover": "#282c3e",
        "bg_card_active":"#31374e",
        "bg_input":      "#161821",
        "border":        "#2c3144",
        "border_hover":  "#464e6b",
        "border_focus":  "#638cff",
        "text_primary":  "#f0f3fa",
        "text_secondary":"#a6b0c5",
        "text_muted":    "#7c869e",
        "accent":        "#638cff",
        "accent_soft":   "#202a45",
        "accent_hover":  "#7a9eff",
        "accent_fg":     "#ffffff",
        "danger":        "#ff526c",
        "tab_active_bg": "#222c48",
        "tab_active_fg": "#7ea3ff",
        "badge_bg":      "#253150",
        "badge_fg":      "#8fb0ff",
        "scrollbar":     "#33394e",
        "scrollbar_hover":"#4f5774",
    },
    "oled": {
        "is_dark":       True,
        "bg_window":     "#050508",
        "bg_surface":    "#0a0a10",
        "bg_card":       "#12121c",
        "bg_card_hover": "#1c1c2b",
        "bg_card_active":"#26263b",
        "bg_input":      "#0d0d15",
        "border":        "#222233",
        "border_hover":  "#3d3d5c",
        "border_focus":  "#7088ff",
        "text_primary":  "#ffffff",
        "text_secondary":"#b4bac6",
        "text_muted":    "#7d8398",
        "accent":        "#7088ff",
        "accent_soft":   "#181b33",
        "accent_hover":  "#8ca0ff",
        "accent_fg":     "#ffffff",
        "danger":        "#f43f5e",
        "tab_active_bg": "#1c2242",
        "tab_active_fg": "#8ea2ff",
        "badge_bg":      "#20264d",
        "badge_fg":      "#9ab0ff",
        "scrollbar":     "#29293d",
        "scrollbar_hover":"#424263",
    },
    "light": {
        "is_dark":       False,
        "bg_window":     "#eef2f6",
        "bg_surface":    "#ffffff",
        "bg_card":       "#ffffff",
        "bg_card_hover": "#e2e8f0",
        "bg_card_active":"#dbeafe",
        "bg_input":      "#ffffff",
        "border":        "#cbd5e1",
        "border_hover":  "#64748b",
        "border_focus":  "#2563eb",
        "text_primary":  "#0f172a",
        "text_secondary":"#1e293b",
        "text_muted":    "#475569",
        "accent":        "#1d4ed8",
        "accent_soft":   "#dbeafe",
        "accent_hover":  "#1e40af",
        "accent_fg":     "#ffffff",
        "danger":        "#dc2626",
        "tab_active_bg": "#dbeafe",
        "tab_active_fg": "#1e40af",
        "badge_bg":      "#dbeafe",
        "badge_fg":      "#1e3a8a",
        "scrollbar":     "#94a3b8",
        "scrollbar_hover":"#475569",
    },
    # --- Variantes clair / sombre de chaque thème ---
    "braise_clair": {
        "is_dark":       False,
        "bg_window":     "#f6efe4",
        "bg_surface":    "#fcf7ef",
        "bg_card":       "#fffaf2",
        "bg_card_hover": "#f5e6cc",
        "bg_card_active":"#fde4b0",
        "bg_input":      "#ffffff",
        "border":        "#e2d2b8",
        "border_hover":  "#b08a52",
        "border_focus":  "#b45309",
        "text_primary":  "#1f160b",
        "text_secondary":"#3d2f1e",
        "text_muted":    "#6e5a40",
        "accent":        "#b45309",
        "accent_soft":   "#fde4b0",
        "accent_hover":  "#92400e",
        "accent_fg":     "#ffffff",
        "danger":        "#b91c1c",
        "tab_active_bg": "#fde4b0",
        "tab_active_fg": "#7c2d12",
        "badge_bg":      "#fde4b0",
        "badge_fg":      "#7c2d12",
        "scrollbar":     "#d2bb94",
        "scrollbar_hover":"#a0814f",
    },
    "papier_nuit": {
        "is_dark":       True,
        "bg_window":     "#1b1814",
        "bg_surface":    "#221e19",
        "bg_card":       "#29241e",
        "bg_card_hover": "#352e26",
        "bg_card_active":"#3f2a1c",
        "bg_input":      "#15120f",
        "border":        "#3a3229",
        "border_hover":  "#5f5243",
        "border_focus":  "#ea7a45",
        "text_primary":  "#f3ece0",
        "text_secondary":"#d6cab8",
        "text_muted":    "#9c8e7b",
        "accent":        "#ea7a45",
        "accent_soft":   "#3f2a1c",
        "accent_hover":  "#f39466",
        "accent_fg":     "#1b1209",
        "danger":        "#f87171",
        "tab_active_bg": "#f3ece0",
        "tab_active_fg": "#1b1814",
        "badge_bg":      "#3f2a1c",
        "badge_fg":      "#f6b48f",
        "scrollbar":     "#4a4036",
        "scrollbar_hover":"#6d604f",
    },
    "oled_clair": {
        "is_dark":       False,
        "bg_window":     "#ffffff",
        "bg_surface":    "#ffffff",
        "bg_card":       "#f7f7fb",
        "bg_card_hover": "#ececf6",
        "bg_card_active":"#e3e7ff",
        "bg_input":      "#ffffff",
        "border":        "#d4d4e2",
        "border_hover":  "#6b6b8a",
        "border_focus":  "#4054d6",
        "text_primary":  "#000000",
        "text_secondary":"#1d1d2b",
        "text_muted":    "#50506a",
        "accent":        "#4054d6",
        "accent_soft":   "#e3e7ff",
        "accent_hover":  "#2f3fb0",
        "accent_fg":     "#ffffff",
        "danger":        "#d6213f",
        "tab_active_bg": "#e3e7ff",
        "tab_active_fg": "#24318f",
        "badge_bg":      "#e3e7ff",
        "badge_fg":      "#24318f",
        "scrollbar":     "#a8a8c0",
        "scrollbar_hover":"#6b6b8a",
    },
}

# Familles de thèmes : chacune a une version claire et une version sombre.
THEME_FAMILIES = {
    "braise": {"clair": "braise_clair", "sombre": "braise"},
    "papier": {"clair": "papier", "sombre": "papier_nuit"},
    "bleu":   {"clair": "light", "sombre": "dark"},
    "oled":   {"clair": "oled_clair", "sombre": "oled"},
}


def theme_family_of(theme_name: str) -> tuple[str, str]:
    """Returns (family, mode) for a palette key, e.g. 'papier_nuit' -> ('papier', 'sombre')."""
    for fam, modes in THEME_FAMILIES.items():
        for mode, key in modes.items():
            if key == theme_name:
                return fam, mode
    return "braise", "sombre"

def get_palette(theme_name: str = "braise") -> dict:
    return PALETTES.get((theme_name or "braise").lower(), PALETTES["braise"])


def build_qt_palette(palette: dict) -> QPalette:
    """
    Synchronizes Qt's native QPalette with the selected theme so native widgets,
    placeholders, menus, and system dialogs never inherit dark-on-dark or white-on-white.
    """
    qp = QPalette()
    bg_win = QColor(palette["bg_window"])
    bg_surf = QColor(palette["bg_surface"])
    bg_inp = QColor(palette["bg_input"])
    fg_prim = QColor(palette["text_primary"])
    fg_muted = QColor(palette["text_muted"])
    accent = QColor(palette["accent"])
    accent_fg = QColor(palette.get("accent_fg", "#ffffff"))

    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        qp.setColor(group, QPalette.ColorRole.Window, bg_win)
        qp.setColor(group, QPalette.ColorRole.WindowText, fg_prim)
        qp.setColor(group, QPalette.ColorRole.Base, bg_inp)
        qp.setColor(group, QPalette.ColorRole.AlternateBase, bg_surf)
        qp.setColor(group, QPalette.ColorRole.ToolTipBase, bg_surf)
        qp.setColor(group, QPalette.ColorRole.ToolTipText, fg_prim)
        qp.setColor(group, QPalette.ColorRole.Text, fg_prim)
        qp.setColor(group, QPalette.ColorRole.Button, bg_surf)
        qp.setColor(group, QPalette.ColorRole.ButtonText, fg_prim)
        qp.setColor(group, QPalette.ColorRole.Highlight, accent)
        qp.setColor(group, QPalette.ColorRole.HighlightedText, accent_fg)
        qp.setColor(group, QPalette.ColorRole.PlaceholderText, fg_muted)

    qp.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, fg_muted)
    qp.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, fg_muted)
    qp.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, fg_muted)
    return qp


def build_app_stylesheet(palette: dict) -> str:
    """Generates the primary application stylesheet with centralized card & bar rules."""
    return f"""
        #CentralWidget {{
            background-color: {palette['bg_window']};
            border-radius: 10px;
            border: 1px solid {palette['border']};
            border-top: 3px solid {palette['accent']};
        }}
        QLabel {{
            color: {palette['text_primary']};
            background: transparent;
        }}
        QLineEdit {{
            background-color: {palette['bg_input']};
            color: {palette['text_primary']};
            border: 1.5px solid {palette['border']};
            border-radius: 12px;
            padding: 9px 14px;
            font-size: 11pt;
            font-weight: 500;
            selection-background-color: {palette['accent']};
            selection-color: {palette.get('accent_fg', '#ffffff')};
        }}
        QLineEdit:focus {{
            border: 1.5px solid {palette['border_focus']};
        }}
        #HeaderActionBtn {{
            background-color: {palette['bg_surface']};
            color: {palette['text_secondary']};
            border: 1.5px solid {palette['border']};
            border-radius: 10px;
            font-size: 13pt;
            font-weight: 700;
        }}
        #HeaderActionBtn:hover, #HeaderActionBtn:focus {{
            background-color: {palette['bg_card_hover']};
            border-color: {palette['border_focus']};
            color: {palette['text_primary']};
        }}
        #ArtistBadge {{
            background-color: {palette['badge_bg']};
            color: {palette['badge_fg']};
            border: 1.5px solid {palette['border_focus']};
            border-radius: 10px;
            padding: 4px 12px;
            font-size: 10pt;
            font-weight: 600;
        }}
        QTabWidget::pane {{
            border: none;
            margin-top: 4px;
            background: transparent;
        }}
        QTabBar::tab {{
            background: transparent;
            color: {palette['text_muted']};
            padding: 8px 14px 6px 14px;
            font-size: 9.5pt;
            font-weight: 700;
            border: none;
            border-bottom: 2px solid transparent;
            border-radius: 0px;
            margin-right: 2px;
            margin-bottom: 4px;
        }}
        QTabBar::tab:selected {{
            background: transparent;
            color: {palette['accent']};
            border-bottom: 2px solid {palette['accent']};
        }}
        QTabBar::tab:hover:!selected, QTabBar::tab:focus {{
            color: {palette['text_primary']};
            background: transparent;
            border-bottom: 2px solid {palette['border_hover']};
        }}
        QScrollBar:vertical {{
            border: none;
            background: transparent;
            width: 7px;
            margin: 4px 2px;
        }}
        QScrollBar::handle:vertical {{
            background-color: {palette['scrollbar']};
            min-height: 32px;
            border-radius: 3px;
        }}
        QScrollBar::handle:vertical:hover {{
            background-color: {palette['scrollbar_hover']};
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            border: none;
            background: none;
            height: 0px;
        }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
            background: none;
        }}
        QScrollArea {{
            background: transparent;
            border: none;
        }}
        QToolTip {{
            background-color: {palette['bg_surface']};
            color: {palette['text_primary']};
            border: 1px solid {palette['border']};
            border-radius: 8px;
            padding: 6px 10px;
            font-size: 9pt;
        }}

        /* --- Centralized AppCard Styles (Zero per-card stylesheet overhead) --- */
        #AppCard {{
            background-color: {palette['bg_card']};
            border-radius: 6px;
            border: 1px solid {palette['border']};
            border-left: 3px solid {palette['border']};
        }}
        #AppCard:hover {{
            background-color: {palette['bg_card_hover']};
            border: 1px solid {palette['border_hover']};
            border-left: 3px solid {palette['accent']};
        }}
        #AppCard[active="true"] {{
            background-color: {palette['bg_card_active']};
            border: 1px solid {palette['border_focus']};
            border-left: 3px solid {palette['accent']};
        }}
        #ArtistViewTitle {{
            font-size: 26pt;
            font-weight: 800;
            color: {palette['text_primary']};
            padding-top: 4px;
        }}
        #ArtistTracks {{
            background-color: transparent;
            border: none;
            color: {palette['text_primary']};
            font-size: 10.5pt;
            outline: none;
        }}
        #ArtistTracks::item {{
            padding: 7px 4px;
            border-bottom: 1px solid {palette['border']};
        }}
        #ArtistTracks::item:hover {{
            background-color: {palette['bg_card_hover']};
        }}
        #ArtistTracks::item:selected {{
            background-color: {palette['accent']};
            color: {palette['accent_fg']};
        }}
        #ArtistTracks QHeaderView::section {{
            background-color: transparent;
            color: {palette['text_muted']};
            border: none;
            border-bottom: 1.5px solid {palette['border']};
            padding: 4px;
            font-size: 9pt;
            font-weight: 700;
        }}
        #CardIcon {{
            border-radius: 10px;
            background-color: {palette['bg_window']};
            border: 1px solid {palette['border']};
            color: {palette['accent']};
            font-size: 13pt;
            font-weight: 700;
        }}
        #CardTitle {{
            color: {palette['text_primary']};
            font-weight: 600;
            font-size: 10pt;
            background: transparent;
            border: none;
        }}
        #CardCategory {{
            color: {palette['accent']};
            font-size: 8pt;
            font-weight: 600;
            background: transparent;
            border: none;
        }}
        #CardDesc {{
            color: {palette['text_secondary']};
            font-size: 8.5pt;
            background: transparent;
            border: none;
        }}
        #CategoryHeader {{
            color: {palette['text_muted']};
            font-size: 8.5pt;
            font-weight: 800;
            border-bottom: 1px solid {palette['border']};
            padding-bottom: 3px;
            margin-top: 6px;
            margin-left: 4px;
            background: transparent;
            border: none;
        }}

        /* --- Footer & Headless YouTube Audio Bar --- */
        #FooterCountLabel {{
            color: {palette['text_secondary']};
            font-size: 9pt;
            font-weight: 600;
        }}
        #FooterHintLabel {{
            color: {palette['text_muted']};
            font-size: 8.5pt;
        }}
        #YouTubePlayerBar {{
            background-color: {palette['bg_surface']};
            border: 1.5px solid {palette['border_focus']};
            border-radius: 12px;
        }}
        #YtTitleLabel {{
            color: {palette['text_primary']};
            font-size: 9.5pt;
            font-weight: 600;
        }}
        #YtDurationLabel {{
            color: {palette['accent']};
            font-size: 9pt;
            font-weight: 700;
        }}
        #YtControlBtn {{
            background-color: {palette['bg_card']};
            color: {palette['text_primary']};
            border: 1px solid {palette['border']};
            border-radius: 8px;
            padding: 4px 8px;
            font-size: 9.5pt;
            font-weight: 600;
        }}
        #YtControlBtn:hover {{
            background-color: {palette['accent_soft']};
            border-color: {palette['border_focus']};
            color: {palette['accent']};
        }}
        #YtSlider::groove:horizontal {{
            border: none;
            height: 5px;
            background: {palette['border']};
            border-radius: 2px;
        }}
        #YtSlider::sub-page:horizontal {{
            background: {palette['accent']};
            border-radius: 2px;
        }}
        #YtSlider::handle:horizontal {{
            background: {palette['accent']};
            width: 12px;
            height: 12px;
            margin: -4px 0;
            border-radius: 6px;
        }}
    """


def build_menu_stylesheet(palette: dict) -> str:
    return f"""
        QMenu {{
            background-color: {palette['bg_surface']};
            color: {palette['text_primary']};
            border: 1.5px solid {palette['border']};
            border-radius: 10px;
            padding: 6px;
        }}
        QMenu::item {{
            padding: 7px 18px;
            border-radius: 6px;
            color: {palette['text_primary']};
        }}
        QMenu::item:selected {{
            background-color: {palette['accent_soft']};
            color: {palette['accent']};
        }}
        QMenu::separator {{
            height: 1px;
            background: {palette['border']};
            margin: 4px 8px;
        }}
    """


def build_dialog_stylesheet(palette: dict) -> str:
    """Modernized stylesheet for Settings, Add App, Discover Detail, and Album dialogs."""
    return f"""
        QDialog {{
            background-color: {palette['bg_window']};
            color: {palette['text_primary']};
            border: 1.5px solid {palette['border']};
            border-radius: 16px;
        }}
        #SettingsHeaderTitle {{
            color: {palette['text_primary']};
            font-size: 14pt;
            font-weight: 700;
        }}
        #SettingsHeaderSubtitle {{
            color: {palette['text_muted']};
            font-size: 9pt;
        }}
        #SettingsCard {{
            background-color: {palette['bg_card']};
            border: 1px solid {palette['border']};
            border-radius: 12px;
        }}
        #SettingsSectionTitle {{
            color: {palette['accent']};
            font-size: 10pt;
            font-weight: 700;
        }}
        #TabOrderRow {{
            background-color: {palette['bg_surface']};
            border: 1px solid {palette['border']};
            border-radius: 10px;
        }}
        #AccentBadge {{
            background-color: {palette['badge_bg']};
            color: {palette['badge_fg']};
            border-radius: 8px;
            padding: 3px 10px;
            font-size: 9pt;
            font-weight: 700;
        }}
        QTabWidget {{
            background: transparent;
        }}
        QTabWidget::pane {{
            background-color: {palette['bg_surface']};
            border: 1.5px solid {palette['border']};
            border-radius: 14px;
            margin-top: 6px;
            padding: 6px;
        }}
        QTabBar::tab {{
            background-color: {palette['bg_card']};
            color: {palette['text_secondary']};
            padding: 8px 16px;
            font-size: 9.5pt;
            font-weight: 600;
            border-radius: 10px;
            margin-right: 6px;
            margin-bottom: 2px;
            border: 1px solid {palette['border']};
        }}
        QTabBar::tab:selected {{
            background-color: {palette['tab_active_bg']};
            color: {palette['tab_active_fg']};
            border: 1.5px solid {palette['border_focus']};
        }}
        QTabBar::tab:hover:!selected {{
            background-color: {palette['bg_card_hover']};
            color: {palette['text_primary']};
        }}
        QLabel {{
            color: {palette['text_primary']};
            font-size: 9.5pt;
            background: transparent;
        }}
        QLineEdit, QComboBox {{
            background-color: {palette['bg_input']};
            color: {palette['text_primary']};
            border: 1.5px solid {palette['border']};
            border-radius: 9px;
            padding: 7px 12px;
            font-size: 10pt;
        }}
        QLineEdit:focus, QComboBox:focus {{
            border: 1.5px solid {palette['border_focus']};
        }}
        QComboBox::drop-down {{
            border: none;
            width: 24px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {palette['bg_surface']};
            color: {palette['text_primary']};
            border: 1px solid {palette['border']};
            border-radius: 8px;
            padding: 4px;
            font-size: 10pt;
            selection-background-color: {palette['accent']};
            selection-color: {palette['accent_fg']};
            outline: none;
        }}
        QComboBox QAbstractItemView::item {{
            background-color: transparent;
            color: {palette['text_primary']};
            min-height: 30px;
            padding: 4px 10px;
            border-radius: 6px;
        }}
        QComboBox QAbstractItemView::item:hover {{
            background-color: {palette['bg_card_hover']};
            color: {palette['text_primary']};
        }}
        QComboBox QAbstractItemView::item:selected {{
            background-color: {palette['accent']};
            color: {palette['accent_fg']};
        }}
        QPushButton {{
            background-color: {palette['bg_card']};
            color: {palette['text_primary']};
            border: 1.5px solid {palette['border']};
            border-radius: 9px;
            padding: 7px 14px;
            font-size: 9.5pt;
            font-weight: 600;
        }}
        QPushButton:hover {{
            background-color: {palette['bg_card_hover']};
            border-color: {palette['border_hover']};
            color: {palette['text_primary']};
        }}
        QPushButton:pressed {{
            background-color: {palette['bg_card_active']};
        }}
        #PrimaryActionBtn {{
            background-color: {palette['accent']};
            color: {palette.get('accent_fg', '#ffffff')};
            border: none;
            border-radius: 9px;
            padding: 8px 18px;
            font-size: 10pt;
            font-weight: 700;
        }}
        #PrimaryActionBtn:hover {{
            background-color: {palette['accent_hover']};
        }}
        QCheckBox {{
            color: {palette['text_primary']};
            spacing: 10px;
            font-size: 9.5pt;
            font-weight: 500;
            background: transparent;
        }}
        QCheckBox::indicator {{
            width: 18px;
            height: 18px;
            border-radius: 5px;
            border: 1.5px solid {palette['border_hover']};
            background-color: {palette['bg_input']};
        }}
        QCheckBox::indicator:checked {{
            background-color: {palette['accent']};
            border: 3px solid {palette['bg_input']};
            outline: 1.5px solid {palette['accent']};
        }}
        QSlider::groove:horizontal {{
            border: none;
            height: 6px;
            background: {palette['border']};
            border-radius: 3px;
        }}
        QSlider::sub-page:horizontal {{
            background: {palette['accent']};
            border-radius: 3px;
        }}
        QSlider::handle:horizontal {{
            background: {palette['accent']};
            width: 16px;
            height: 16px;
            margin: -5px 0;
            border-radius: 8px;
        }}
        QListWidget {{
            background-color: {palette['bg_input']};
            border: 1.5px solid {palette['border']};
            border-radius: 10px;
            color: {palette['text_primary']};
            outline: none;
            font-size: 9.5pt;
        }}
        QListWidget::item {{
            padding: 8px 10px;
            border-radius: 6px;
            margin: 2px 4px;
            color: {palette['text_primary']};
        }}
        QListWidget::item:hover {{
            background-color: {palette['bg_card_hover']};
        }}
        QListWidget::item:selected, QListWidget::item:selected:!active {{
            background-color: {palette['accent']};
            color: {palette['accent_fg']};
            font-weight: 600;
        }}
        QScrollArea {{
            background: transparent;
            border: none;
        }}
        QScrollBar:vertical {{
            border: none;
            background: transparent;
            width: 6px;
            margin: 2px;
        }}
        QScrollBar::handle:vertical {{
            background-color: {palette['scrollbar']};
            min-height: 24px;
            border-radius: 3px;
        }}
        QScrollBar::handle:vertical:hover {{
            background-color: {palette['scrollbar_hover']};
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            border: none;
            background: none;
            height: 0px;
        }}
    """
