"""
theme_manager.py - System Dark/Light Mode synchronization for KOverlay.

On Linux:
  Keeps the native desktop environment theme (KDE Breeze, GNOME, etc.) untouched.

On Windows:
  Detects Windows 10/11 Dark/Light mode from the Windows Registry (AppsUseLightTheme),
  sets Qt Fusion style with a tailored dark or light palette, enables native immersive
  dark titlebars via DWM API, and monitors for live system theme changes.
"""

import sys
import ctypes
from PyQt6.QtWidgets import QApplication, QStyleFactory
from PyQt6.QtGui import QPalette, QColor
from PyQt6.QtCore import Qt

_last_windows_dark_state = None

def is_windows_dark_mode() -> bool:
    """Check if Windows 10/11 app theme is set to Dark Mode."""
    if sys.platform != "win32":
        return False
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        )
        val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        winreg.CloseKey(key)
        return val == 0
    except Exception:
        return False

def get_dark_palette() -> QPalette:
    """Generate a clean, high-contrast modern dark palette for Qt Fusion."""
    palette = QPalette()
    dark_bg = QColor(32, 32, 32)
    input_bg = QColor(24, 24, 24)
    button_bg = QColor(48, 48, 48)
    text_color = QColor(240, 240, 240)
    accent_blue = QColor(0, 120, 212)
    accent_link = QColor(59, 130, 246)
    disabled_text = QColor(130, 130, 130)

    # Active / Inactive states
    palette.setColor(QPalette.ColorRole.Window, dark_bg)
    palette.setColor(QPalette.ColorRole.WindowText, text_color)
    palette.setColor(QPalette.ColorRole.Base, input_bg)
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(40, 40, 40))
    palette.setColor(QPalette.ColorRole.ToolTipBase, dark_bg)
    palette.setColor(QPalette.ColorRole.ToolTipText, text_color)
    palette.setColor(QPalette.ColorRole.Text, text_color)
    palette.setColor(QPalette.ColorRole.Button, button_bg)
    palette.setColor(QPalette.ColorRole.ButtonText, text_color)
    palette.setColor(QPalette.ColorRole.BrightText, Qt.GlobalColor.red)
    palette.setColor(QPalette.ColorRole.Link, accent_link)
    palette.setColor(QPalette.ColorRole.Highlight, accent_blue)
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))

    # Disabled state
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, disabled_text)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, disabled_text)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, disabled_text)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Highlight, QColor(50, 50, 50))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.HighlightedText, disabled_text)

    return palette

def set_windows_dark_titlebar(window, is_dark: bool):
    """Enable or disable native immersive dark titlebar on Windows 10/11."""
    if sys.platform != "win32" or window is None:
        return
    try:
        hwnd = int(window.winId())
        val = ctypes.c_int(1 if is_dark else 0)
        # DWMWA_USE_IMMERSIVE_DARK_MODE: 20 on Win11 & Win10 20H1+, 19 on older Win10
        DWMWA_USE_IMMERSIVE_DARK_MODE = 20
        res = ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(val), ctypes.sizeof(val)
        )
        if res != 0:
            DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, ctypes.byref(val), ctypes.sizeof(val)
            )
    except Exception:
        pass

def apply_app_theme(app: QApplication, windows=None):
    """
    Applies appropriate theme to the application.
    Does nothing on Linux (preserves native desktop theme).
    On Windows, applies Dark or Light mode according to Windows personalization settings.
    """
    global _last_windows_dark_state
    if sys.platform != "win32":
        return

    is_dark = is_windows_dark_mode()
    _last_windows_dark_state = is_dark

    if is_dark:
        app.setStyle("Fusion")
        app.setPalette(get_dark_palette())
        app.setStyleSheet("""
            QMenu {
                background-color: #252526;
                color: #f0f0f0;
                border: 1px solid #3f3f46;
                padding: 4px;
            }
            QMenu::item {
                padding: 6px 26px 6px 14px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #0078d4;
                color: #ffffff;
            }
            QMenu::item:disabled {
                color: #71717a;
            }
            QMenu::separator {
                height: 1px;
                background-color: #3f3f46;
                margin: 4px 8px;
            }
        """)
    else:
        # Restore standard Windows style and light palette
        styles = QStyleFactory.keys()
        if "windowsvista" in styles:
            app.setStyle("windowsvista")
        elif "Windows" in styles:
            app.setStyle("Windows")
        else:
            app.setStyle("Fusion")
        app.setPalette(app.style().standardPalette())
        app.setStyleSheet("")

    if windows:
        for w in windows:
            if w is not None:
                apply_window_theme(w)

def apply_window_theme(window):
    """Apply titlebar and banner styling to an active window on Windows."""
    if sys.platform != "win32" or window is None:
        return
    is_dark = True if window.objectName() == "SettingsRoot" else is_windows_dark_mode()
    set_windows_dark_titlebar(window, is_dark)
    if hasattr(window, "_update_banner_style"):
        window._update_banner_style()

def check_and_update_theme(app: QApplication, windows=None) -> bool:
    """
    Periodic check for Windows theme change.
    Returns True if theme changed and was reapplied.
    """
    global _last_windows_dark_state
    if sys.platform != "win32":
        return False

    current_state = is_windows_dark_mode()
    if _last_windows_dark_state is None or current_state != _last_windows_dark_state:
        apply_app_theme(app, windows)
        return True
    return False


# =============================================================================
# OpenJBL-inspired Obsidian Dark Theme for KOverlay Settings Windows
# =============================================================================

UI_BG = "#0D0D10"
UI_PANEL = "#16161B"
UI_CARD = "#1D1D24"
UI_CARD_HOVER = "#25252F"
UI_BORDER = "#2C2C38"
UI_BORDER_HOVER = "#464658"

UI_ACCENT = "#3B82F6"
UI_ACCENT_HOVER = "#60A5FA"
UI_ACCENT_BTN = "#2563EB"
UI_ACCENT_BTN_HOVER = "#3B82F6"
UI_ACCENT_DIM = "#14233C"

UI_TEXT = "#F5F5F7"
UI_TEXT_MUTED = "#9A9AA8"
UI_TEXT_DIM = "#6A6A78"

UI_SUCCESS = "#4ADE80"
UI_WARN = "#FBBF24"
UI_ERROR = "#FCA5A5"

SETTINGS_QSS = f"""
QWidget#SettingsRoot, QDialog#SettingsRoot {{
    background-color: {UI_BG};
    color: {UI_TEXT};
    font-family: "Inter", "Noto Sans", "DejaVu Sans", sans-serif;
    font-size: 13px;
}}

QScrollArea, QWidget#ScrollBody {{
    background-color: transparent;
    border: none;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 4px 0px 4px 0px;
}}

QScrollBar::handle:vertical {{
    background: {UI_BORDER};
    min-height: 28px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical:hover {{
    background: {UI_BORDER_HOVER};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
    height: 0px;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 0px 4px 0px 4px;
}}

QScrollBar::handle:horizontal {{
    background: {UI_BORDER};
    min-width: 28px;
    border-radius: 4px;
}}

QScrollBar::handle:horizontal:hover {{
    background: {UI_BORDER_HOVER};
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
    width: 0px;
}}

QFrame#HeaderBar, QFrame#PanelCard {{
    background-color: {UI_PANEL};
    border: 1px solid {UI_BORDER};
    border-radius: 16px;
}}

QFrame#SubCard {{
    background-color: {UI_CARD};
    border: 1px solid {UI_BORDER};
    border-radius: 12px;
}}

QFrame#InfoBanner {{
    background-color: rgba(59, 130, 246, 0.10);
    border: 1px solid rgba(59, 130, 246, 0.42);
    border-radius: 14px;
}}

QLabel {{
    color: {UI_TEXT};
    background: transparent;
}}

QLabel:disabled {{
    color: {UI_TEXT_DIM};
}}

QLabel#SectionTitle {{
    color: {UI_TEXT_MUTED};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1.4px;
}}

QLabel#SectionMeta {{
    color: {UI_TEXT_DIM};
    font-size: 11px;
    font-weight: 600;
}}

QLabel#SectionAccent {{
    color: {UI_ACCENT_HOVER};
    font-size: 12px;
    font-weight: 700;
}}

QLabel#ProductTitle {{
    color: {UI_TEXT};
    font-size: 18px;
    font-weight: 800;
    letter-spacing: 0.4px;
}}

QLabel#ProductSub {{
    color: {UI_TEXT_MUTED};
    font-size: 12px;
}}

QLabel#MutedNote {{
    color: {UI_TEXT_MUTED};
    font-size: 11px;
}}

QLabel#DimNote {{
    color: {UI_TEXT_DIM};
    font-size: 11px;
}}

QLabel#ValueBadge {{
    color: {UI_TEXT};
    font-size: 12px;
    font-weight: 700;
}}

QLabel#VersionLabel {{
    color: {UI_TEXT_DIM};
    font-size: 11px;
    font-weight: 600;
    padding: 0 4px;
}}

QLabel#RepoLinkLabel {{
    color: {UI_TEXT_MUTED};
    font-size: 11px;
    font-weight: 600;
    padding: 0 2px;
}}

QLabel#StatusPill {{
    background-color: {UI_CARD};
    border: 1px solid {UI_BORDER};
    border-radius: 12px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 600;
    color: {UI_TEXT_MUTED};
}}

QLabel#StatusPill[state="connected"] {{
    background-color: rgba(34, 197, 94, 0.14);
    border-color: rgba(34, 197, 94, 0.45);
    color: {UI_SUCCESS};
}}

QLabel#StatusPill[state="warn"] {{
    background-color: rgba(245, 158, 11, 0.16);
    border-color: rgba(245, 158, 11, 0.50);
    color: {UI_WARN};
}}

QLabel#StatusPill[state="error"] {{
    background-color: rgba(239, 68, 68, 0.16);
    border-color: rgba(239, 68, 68, 0.50);
    color: {UI_ERROR};
}}

QLabel#StatusPill[state="info"] {{
    background-color: rgba(59, 130, 246, 0.16);
    border-color: rgba(59, 130, 246, 0.50);
    color: {UI_ACCENT_HOVER};
}}

QRadioButton {{
    background-color: {UI_CARD};
    border: 1px solid {UI_BORDER};
    border-radius: 12px;
    padding: 9px 16px;
    color: {UI_TEXT};
    font-size: 13px;
    font-weight: 700;
    spacing: 10px;
}}

QRadioButton:hover {{
    background-color: {UI_CARD_HOVER};
    border-color: {UI_BORDER_HOVER};
}}

QRadioButton:checked {{
    background-color: {UI_ACCENT_DIM};
    border: 2px solid {UI_ACCENT};
    color: #FFFFFF;
}}

QRadioButton:disabled {{
    background-color: #15151B;
    border-color: #22222C;
    color: {UI_TEXT_DIM};
}}

QRadioButton::indicator {{
    width: 14px;
    height: 14px;
    border-radius: 8px;
    border: 2px solid #4A4A5C;
    background-color: {UI_PANEL};
}}

QRadioButton::indicator:hover {{
    border-color: {UI_ACCENT_HOVER};
}}

QRadioButton::indicator:checked {{
    background-color: {UI_ACCENT};
    border: 3px solid #FFFFFF;
}}

QPushButton, QPushButton#ActionBtn, QPushButton#AccentBtn {{
    background-color: rgba(59, 130, 246, 0.18);
    border: 1px solid {UI_ACCENT};
    border-radius: 10px;
    padding: 7px 15px;
    color: #EFF6FF;
    font-weight: 700;
}}

QPushButton:hover, QPushButton#ActionBtn:hover, QPushButton#AccentBtn:hover {{
    background-color: rgba(59, 130, 246, 0.32);
    border-color: {UI_ACCENT_HOVER};
    color: #FFFFFF;
}}

QPushButton:pressed, QPushButton#ActionBtn:pressed, QPushButton#AccentBtn:pressed {{
    background-color: rgba(37, 99, 235, 0.42);
    border-color: {UI_ACCENT_HOVER};
}}

QPushButton:disabled, QPushButton#ActionBtn:disabled, QPushButton#AccentBtn:disabled {{
    background-color: #15151B;
    border-color: #22222C;
    color: {UI_TEXT_DIM};
}}

QPushButton#PrimaryBtn {{
    background-color: {UI_ACCENT_BTN};
    border: 1px solid {UI_ACCENT};
    border-radius: 10px;
    padding: 7px 16px;
    color: #FFFFFF;
    font-weight: 700;
}}

QPushButton#PrimaryBtn:hover {{
    background-color: {UI_ACCENT_BTN_HOVER};
    border-color: {UI_ACCENT_HOVER};
}}

QPushButton#PrimaryBtn:pressed {{
    background-color: #1D4ED8;
}}

QPushButton#PrimaryBtn:disabled {{
    background-color: #1E293B;
    border-color: #2C3A50;
    color: {UI_TEXT_DIM};
}}

QPushButton#DangerBtn {{
    background-color: rgba(239, 68, 68, 0.14);
    border: 1px solid rgba(239, 68, 68, 0.45);
    border-radius: 10px;
    padding: 7px 14px;
    color: {UI_ERROR};
    font-weight: 600;
}}

QPushButton#DangerBtn:hover {{
    background-color: rgba(239, 68, 68, 0.24);
    border-color: rgba(239, 68, 68, 0.72);
    color: #FECACA;
}}

QPushButton#DangerBtn:disabled {{
    background-color: #15151B;
    border-color: #22222C;
    color: {UI_TEXT_DIM};
}}

QSlider::groove:horizontal {{
    height: 6px;
    background: #2B2B36;
    border-radius: 3px;
}}

QSlider::sub-page:horizontal {{
    background: {UI_ACCENT};
    border-radius: 3px;
}}

QSlider::sub-page:horizontal:disabled {{
    background: #353545;
}}

QSlider::handle:horizontal {{
    background: #FFFFFF;
    border: 2px solid {UI_ACCENT};
    width: 16px;
    height: 16px;
    margin: -6px 0;
    border-radius: 9px;
}}

QSlider::handle:horizontal:hover {{
    border-color: {UI_ACCENT_HOVER};
}}

QSlider::handle:horizontal:disabled {{
    background: #6A6A78;
    border-color: #464658;
}}

QCheckBox {{
    color: {UI_TEXT};
    spacing: 8px;
    font-size: 12px;
    font-weight: 600;
    background: transparent;
}}

QCheckBox:disabled {{
    color: {UI_TEXT_DIM};
}}

QCheckBox::indicator {{
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1px solid #3A3A4A;
    background-color: {UI_CARD};
}}

QCheckBox::indicator:hover {{
    border-color: {UI_ACCENT_HOVER};
}}

QCheckBox::indicator:checked {{
    background-color: {UI_ACCENT};
    border-color: {UI_ACCENT};
}}

QCheckBox::indicator:disabled {{
    background-color: #15151B;
    border-color: #252530;
}}

QCheckBox::indicator:checked:disabled {{
    background-color: #263B5E;
    border-color: #263B5E;
}}

QLineEdit {{
    background-color: {UI_CARD};
    border: 1px solid {UI_BORDER};
    border-radius: 10px;
    padding: 6px 10px;
    color: {UI_TEXT};
    selection-background-color: {UI_ACCENT_BTN};
    selection-color: #FFFFFF;
}}

QLineEdit:focus {{
    border-color: {UI_ACCENT};
}}

QLineEdit:disabled {{
    background-color: #141419;
    border-color: #22222C;
    color: {UI_TEXT_DIM};
}}

QSpinBox {{
    background-color: {UI_CARD};
    border: 1px solid {UI_BORDER};
    border-radius: 10px;
    padding: 5px 26px 5px 10px;
    color: {UI_TEXT};
    selection-background-color: {UI_ACCENT_BTN};
    selection-color: #FFFFFF;
}}

QSpinBox:focus {{
    border-color: {UI_ACCENT};
}}

QSpinBox:disabled {{
    background-color: #141419;
    border-color: #22222C;
    color: {UI_TEXT_DIM};
}}

QSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 20px;
    border-left: 1px solid {UI_BORDER};
    border-top-right-radius: 10px;
    background: transparent;
}}

QSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 20px;
    border-left: 1px solid {UI_BORDER};
    border-bottom-right-radius: 10px;
    background: transparent;
}}

QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background-color: {UI_CARD_HOVER};
}}

QSpinBox::up-arrow {{
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-bottom: 5px solid {UI_TEXT_MUTED};
}}

QSpinBox::down-arrow {{
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {UI_TEXT_MUTED};
}}

QSpinBox::up-arrow:disabled {{
    border-bottom-color: {UI_TEXT_DIM};
}}

QSpinBox::down-arrow:disabled {{
    border-top-color: {UI_TEXT_DIM};
}}

QComboBox, QFontComboBox {{
    background-color: {UI_CARD};
    border: 1px solid {UI_BORDER};
    border-radius: 10px;
    padding: 6px 28px 6px 12px;
    color: {UI_TEXT};
}}

QComboBox:hover, QFontComboBox:hover {{
    background-color: {UI_CARD_HOVER};
    border-color: {UI_BORDER_HOVER};
}}

QComboBox:focus, QFontComboBox:focus {{
    border-color: {UI_ACCENT};
}}

QComboBox:disabled, QFontComboBox:disabled {{
    background-color: #141419;
    border-color: #22222C;
    color: {UI_TEXT_DIM};
}}

QComboBox#LangSelector {{
    background-color: {UI_CARD};
    border: 1px solid {UI_BORDER};
    border-radius: 10px;
    padding: 6px 28px 6px 12px;
    color: {UI_TEXT};
    font-size: 12px;
    font-weight: 700;
    min-width: 110px;
}}

QComboBox::drop-down, QFontComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    border: none;
    width: 24px;
}}

QComboBox::down-arrow, QFontComboBox::down-arrow {{
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {UI_TEXT_MUTED};
}}

QComboBox::down-arrow:disabled, QFontComboBox::down-arrow:disabled {{
    border-top-color: {UI_TEXT_DIM};
}}

QComboBox QAbstractItemView, QFontComboBox QAbstractItemView {{
    background-color: {UI_PANEL};
    border: 1px solid {UI_BORDER};
    border-radius: 8px;
    color: {UI_TEXT};
    selection-background-color: {UI_ACCENT_BTN};
    selection-color: #FFFFFF;
    outline: 0;
    padding: 4px;
}}

QTableWidget, QListWidget {{
    background-color: {UI_PANEL};
    border: 1px solid {UI_BORDER};
    border-radius: 12px;
    color: {UI_TEXT};
    gridline-color: {UI_BORDER};
    selection-background-color: {UI_ACCENT_DIM};
    selection-color: #FFFFFF;
    outline: 0;
    padding: 4px;
}}

QListWidget::item {{
    padding: 6px 8px;
    border-radius: 6px;
}}

QListWidget::item:selected {{
    background-color: {UI_ACCENT_DIM};
    color: {UI_TEXT};
}}

QHeaderView::section {{
    background-color: {UI_CARD};
    color: {UI_TEXT_MUTED};
    border: none;
    border-bottom: 1px solid {UI_BORDER};
    border-right: 1px solid {UI_BORDER};
    padding: 6px 8px;
    font-size: 11px;
    font-weight: 700;
}}

QTableCornerButton::section {{
    background-color: {UI_CARD};
    border: none;
    border-bottom: 1px solid {UI_BORDER};
    border-right: 1px solid {UI_BORDER};
}}

QGroupBox {{
    background-color: {UI_PANEL};
    border: 1px solid {UI_BORDER};
    border-radius: 16px;
    margin-top: 0px;
    padding: 34px 16px 14px 16px;
    color: {UI_TEXT};
}}

QGroupBox::title {{
    subcontrol-origin: padding;
    subcontrol-position: top left;
    left: 16px;
    top: 12px;
    padding: 0 2px;
    color: {UI_TEXT_MUTED};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1.2px;
}}

QMessageBox {{
    background-color: {UI_PANEL};
    color: {UI_TEXT};
}}

QToolTip {{
    background-color: {UI_CARD};
    color: {UI_TEXT};
    border: 1px solid {UI_BORDER_HOVER};
    border-radius: 8px;
    padding: 6px 10px;
}}
"""


def get_openjbl_palette() -> QPalette:
    """Return a dark QPalette aligned with the OpenJBL obsidian surface tokens."""
    palette = get_dark_palette()
    bg = QColor(UI_BG)
    panel = QColor(UI_PANEL)
    card = QColor(UI_CARD)
    text = QColor(UI_TEXT)
    dim = QColor(UI_TEXT_DIM)
    accent = QColor(UI_ACCENT_BTN)

    palette.setColor(QPalette.ColorRole.Window, bg)
    palette.setColor(QPalette.ColorRole.WindowText, text)
    palette.setColor(QPalette.ColorRole.Base, card)
    palette.setColor(QPalette.ColorRole.AlternateBase, panel)
    palette.setColor(QPalette.ColorRole.ToolTipBase, card)
    palette.setColor(QPalette.ColorRole.ToolTipText, text)
    palette.setColor(QPalette.ColorRole.Text, text)
    palette.setColor(QPalette.ColorRole.Button, card)
    palette.setColor(QPalette.ColorRole.ButtonText, text)
    palette.setColor(QPalette.ColorRole.Link, QColor(UI_ACCENT_HOVER))
    palette.setColor(QPalette.ColorRole.Highlight, accent)
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))

    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, dim)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, dim)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, dim)
    return palette


def apply_openjbl_theme(window) -> None:
    """Apply the OpenJBL-inspired dark obsidian theme to a settings/dialog window."""
    if window is None:
        return
    window.setObjectName("SettingsRoot")
    window.setPalette(get_openjbl_palette())
    window.setStyleSheet(SETTINGS_QSS)
    if sys.platform == "win32":
        set_windows_dark_titlebar(window, True)

