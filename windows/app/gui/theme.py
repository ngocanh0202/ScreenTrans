"""Shared Windows interface palette."""
from string import Template

COLORS = {
    "primary": "#FF9800",
    "secondary": "#CC5500",
    "accent_hover": "#FF5722",
    "bg_glow": "rgba(255, 152, 0, 38)",
    "bg_page": "#121212",
    "bg_surface": "#212121",
    "bg_surface_elevated": "#2C2C2C",
    "border": "#424242",
    "text_primary": "#E0E0E0",
    "text_secondary": "#9E9E9E",
    "text_on_primary": "#121212",
    "success": "#2E7D32",
    "warning": "#FBC02D",
    "error": "#D32F2F",
}

MENU_STYLE = Template("""
    QMenu { background: $bg_surface; color: $text_primary; border: 1px solid $border; padding: 4px; }
    QMenu::item { padding: 6px 24px; border-radius: 4px; }
    QMenu::item:selected { background: $primary; color: $text_on_primary; }
    QMenu::item:disabled { color: $text_secondary; }
    QMenu::separator { height: 1px; background: $border; margin: 3px 7px; }
""").substitute(COLORS)
