# --- Color Palettes & Stylesheets ---

PALETTES = {
    "dark": {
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
        "text_secondary":"#98a2b8",
        "text_muted":    "#616b82",
        "accent":        "#638cff",
        "accent_soft":   "#202a45",
        "accent_hover":  "#7a9eff",
        "danger":        "#ff526c",
        "tab_active_bg": "#222c48",
        "tab_active_fg": "#638cff",
        "badge_bg":      "#253150",
        "badge_fg":      "#7ea3ff",
        "scrollbar":     "#33394e",
        "scrollbar_hover":"#4f5774",
    },
    "oled": {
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
        "text_secondary":"#9ca3af",
        "text_muted":    "#55596b",
        "accent":        "#7088ff",
        "accent_soft":   "#181b33",
        "accent_hover":  "#8ca0ff",
        "danger":        "#f43f5e",
        "tab_active_bg": "#1c2242",
        "tab_active_fg": "#8297ff",
        "badge_bg":      "#20264d",
        "badge_fg":      "#8ca0ff",
        "scrollbar":     "#29293d",
        "scrollbar_hover":"#424263",
    },
    "light": {
        "bg_window":     "#f8fafc",
        "bg_surface":    "#ffffff",
        "bg_card":       "#ffffff",
        "bg_card_hover": "#f1f5f9",
        "bg_card_active":"#e2e8f0",
        "bg_input":      "#ffffff",
        "border":        "#cbd5e1",
        "border_hover":  "#94a3b8",
        "border_focus":  "#2563eb",
        "text_primary":  "#0f172a",
        "text_secondary":"#334155",
        "text_muted":    "#64748b",
        "accent":        "#2563eb",
        "accent_soft":   "#dbeafe",
        "accent_hover":  "#1d4ed8",
        "danger":        "#dc2626",
        "tab_active_bg": "#dbeafe",
        "tab_active_fg": "#1d4ed8",
        "badge_bg":      "#e2e8f0",
        "badge_fg":      "#1e293b",
        "scrollbar":     "#94a3b8",
        "scrollbar_hover":"#64748b",
    }
}


def get_palette(theme_name: str = "dark") -> dict:
    return PALETTES.get(theme_name.lower(), PALETTES["dark"])


def build_app_stylesheet(palette: dict) -> str:
    """Generates the primary application stylesheet with modern rounded design."""
    return f"""
        #CentralWidget {{
            background-color: {palette['bg_window']};
            border-radius: 18px;
            border: 1px solid {palette['border']};
        }}
        QLineEdit {{
            background-color: {palette['bg_input']};
            color: {palette['text_primary']};
            border: 1.5px solid {palette['border']};
            border-radius: 12px;
            padding: 10px 14px;
            font-size: 15px;
            font-weight: 500;
            selection-background-color: {palette['accent']};
        }}
        QLineEdit:focus {{
            border: 1.5px solid {palette['border_focus']};
        }}
        QTabWidget::pane {{
            border: none;
            margin-top: 4px;
            background: transparent;
        }}
        QTabBar::tab {{
            background: transparent;
            color: {palette['text_secondary']};
            padding: 7px 16px;
            font-size: 13px;
            font-weight: 600;
            border-radius: 14px;
            margin-right: 4px;
            margin-bottom: 4px;
        }}
        QTabBar::tab:selected {{
            background-color: {palette['tab_active_bg']};
            color: {palette['tab_active_fg']};
        }}
        QTabBar::tab:hover:!selected {{
            color: {palette['text_primary']};
            background-color: {palette['bg_card_hover']};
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
            border-radius: 3.5px;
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
            background-color: {palette['bg_card']};
            color: {palette['text_primary']};
            border: 1px solid {palette['border']};
            border-radius: 8px;
            padding: 6px 10px;
            font-size: 12px;
        }}

        /* --- AppCard Styles --- */
        #AppCard {{
            background-color: {palette['bg_card']};
            border-radius: 14px;
            border: 1.5px solid {palette['border']};
        }}
        #AppCard:hover {{
            background-color: {palette['bg_card_hover']};
            border: 1.5px solid {palette['border_hover']};
        }}
        #AppCard[active="true"] {{
            background-color: {palette['bg_card_active']};
            border: 1.5px solid {palette['border_focus']};
        }}
    """


def build_card_stylesheet(palette: dict, is_active: bool = False) -> str:
    """Card style with rounded corners, subtle border and hover highlight."""
    border_color = palette['border_focus'] if is_active else palette['border']
    bg_color = palette['bg_card_active'] if is_active else palette['bg_card']

    return f"""
        #AppCard {{
            background-color: {bg_color};
            border-radius: 14px;
            border: 1.5px solid {border_color};
        }}
        #AppCard:hover {{
            background-color: {palette['bg_card_hover']};
            border: 1.5px solid {palette['border_hover']};
        }}
    """


def build_dialog_stylesheet(palette: dict) -> str:
    """Stylesheet for modal dialogs (Settings, Add App, Album view) ensuring perfect dark/light rendering."""
    return f"""
        QDialog {{
            background-color: {palette['bg_window']};
            color: {palette['text_primary']};
            border: 1.5px solid {palette['border']};
            border-radius: 18px;
        }}
        QTabWidget {{
            background: transparent;
        }}
        QTabWidget::pane {{
            background-color: {palette['bg_surface']};
            border: 1.5px solid {palette['border']};
            border-radius: 12px;
            margin-top: 4px;
            padding: 8px;
        }}
        QTabBar::tab {{
            background-color: {palette['bg_card']};
            color: {palette['text_secondary']};
            padding: 8px 18px;
            font-size: 13px;
            font-weight: 600;
            border-radius: 10px;
            margin-right: 6px;
            margin-bottom: 2px;
            border: 1px solid {palette['border']};
        }}
        QTabBar::tab:selected {{
            background-color: {palette['tab_active_bg']};
            color: {palette['accent']};
            border: 1.5px solid {palette['border_focus']};
        }}
        QTabBar::tab:hover:!selected {{
            background-color: {palette['bg_card_hover']};
            color: {palette['text_primary']};
        }}
        QLabel {{
            color: {palette['text_primary']};
            font-size: 13px;
            background: transparent;
        }}
        QLineEdit, QComboBox {{
            background-color: {palette['bg_input']};
            color: {palette['text_primary']};
            border: 1.5px solid {palette['border']};
            border-radius: 9px;
            padding: 8px 12px;
            font-size: 13px;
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
            selection-background-color: {palette['accent_soft']};
            selection-color: {palette['accent']};
            outline: none;
        }}
        QPushButton {{
            background-color: {palette['bg_card']};
            color: {palette['text_primary']};
            border: 1.5px solid {palette['border']};
            border-radius: 9px;
            padding: 8px 16px;
            font-size: 13px;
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
        QCheckBox {{
            color: {palette['text_primary']};
            spacing: 8px;
            font-size: 13px;
            background: transparent;
        }}
        QCheckBox::indicator {{
            width: 18px;
            height: 18px;
            border-radius: 5px;
            border: 1.5px solid {palette['border']};
            background-color: {palette['bg_input']};
        }}
        QCheckBox::indicator:checked {{
            background-color: {palette['accent']};
            border-color: {palette['accent']};
        }}
        QSlider::groove:horizontal {{
            border: none;
            height: 6px;
            background: {palette['bg_input']};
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
        }}
        QListWidget::item {{
            padding: 8px 10px;
            border-radius: 6px;
            margin: 2px 4px;
        }}
        QListWidget::item:hover {{
            background-color: {palette['bg_card_hover']};
        }}
        QListWidget::item:selected {{
            background-color: {palette['accent_soft']};
            color: {palette['accent']};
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
