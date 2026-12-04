from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QPoint, QRectF, QPointF
from PyQt6.QtGui import QColor, QPixmap, QPainter, QPen, QFont, QFontMetrics, QPolygonF
import time
import sys
import os
import re

_UNSET = object()
_STATUS_ICON_CACHE = {}

def render_discord_status_icon(icon_type: str, size_px: int, color_str: str) -> QPixmap:
    size_px = max(10, int(size_px))
    c = QColor(color_str)
    if not c.isValid():
        c = QColor("#96ffffff")

    cache_key = (icon_type, size_px, c.rgba())
    cached = _STATUS_ICON_CACHE.get(cache_key)
    if cached is not None:
        return cached

    if len(_STATUS_ICON_CACHE) > 2048:
        _STATUS_ICON_CACHE.clear()

    dpr = 2.0
    px_dim = int(round(size_px * dpr))
    pixmap = QPixmap(px_dim, px_dim)
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)

    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(size_px / 24.0, size_px / 24.0)

    def draw_slash():
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        p.setPen(QPen(Qt.GlobalColor.transparent, 4.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(3.5, 3.5), QPointF(20.5, 20.5))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setPen(QPen(c, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(3.5, 3.5), QPointF(20.5, 20.5))

    def draw_lock_badge():
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(Qt.GlobalColor.transparent)
        p.drawRoundedRect(QRectF(13.6, 12.8, 10.0, 10.8), 2.0, 2.0)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(15.0, 16.8, 7.2, 5.4), 1.3, 1.3)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(c, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(16.5, 14.0, 4.2, 5.2), 0, 180 * 16)

    if icon_type in ("mute", "server_mute"):
        # Flat microphone capsule
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(9.0, 2.5, 6.0, 10.5), 3.0, 3.0)
        # U-cradle and stand
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(c, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(5.5, 6.5, 13.0, 11.0), 180 * 16, 180 * 16)
        p.drawLine(QPointF(12.0, 17.5), QPointF(12.0, 21.0))
        p.drawLine(QPointF(8.5, 21.0), QPointF(15.5, 21.0))
        draw_slash()
        if icon_type == "server_mute":
            draw_lock_badge()

    elif icon_type in ("deaf", "server_deaf"):
        # Headband arc
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(c, 2.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(3.8, 3.5, 16.4, 15.0), 0, 180 * 16)
        # Left & right earcups
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(2.8, 11.2, 4.4, 7.8), 2.0, 2.0)
        p.drawRoundedRect(QRectF(16.8, 11.2, 4.4, 7.8), 2.0, 2.0)
        draw_slash()
        if icon_type == "server_deaf":
            draw_lock_badge()

    elif icon_type == "suppress":
        # Flat megaphone / speaker with suppression badge
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        horn = QPolygonF([
            QPointF(2.8, 9.5),
            QPointF(7.2, 9.5),
            QPointF(13.2, 5.0),
            QPointF(13.2, 19.0),
            QPointF(7.2, 14.5),
            QPointF(2.8, 14.5),
        ])
        p.drawPolygon(horn)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(c, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawEllipse(QRectF(15.0, 8.5, 6.8, 6.8))
        p.drawLine(QPointF(16.8, 11.9), QPointF(20.0, 11.9))

    elif icon_type == "stream":
        # Flat monitor with play symbol (Go Live / Screen Share)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(c, 2.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawRoundedRect(QRectF(2.5, 4.0, 19.0, 13.0), 2.2, 2.2)
        p.drawLine(QPointF(12.0, 17.0), QPointF(12.0, 20.5))
        p.drawLine(QPointF(8.0, 20.5), QPointF(16.0, 20.5))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        play_tri = QPolygonF([
            QPointF(10.0, 7.6),
            QPointF(10.0, 13.4),
            QPointF(15.2, 10.5),
        ])
        p.drawPolygon(play_tri)

    elif icon_type == "warning":
        # Monochrome warning triangle with exclamation mark
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(c, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        tri = QPolygonF([
            QPointF(12.0, 3.2),
            QPointF(21.2, 19.6),
            QPointF(2.8, 19.6),
        ])
        p.drawPolygon(tri)
        p.drawLine(QPointF(12.0, 9.2), QPointF(12.0, 14.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawEllipse(QRectF(10.8, 16.0, 2.4, 2.4))

    elif icon_type == "video":
        # Flat video camera
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(2.5, 6.2, 12.5, 11.6), 2.4, 2.4)
        lens = QPolygonF([
            QPointF(15.6, 9.8),
            QPointF(21.5, 6.8),
            QPointF(21.5, 17.2),
            QPointF(15.6, 14.2),
        ])
        p.drawPolygon(lens)

    elif icon_type == "voice_channel":
        # Flat speaker icon with sound waves for voice channel headers
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        speaker = QPolygonF([
            QPointF(3.0, 9.2),
            QPointF(7.0, 9.2),
            QPointF(12.2, 4.6),
            QPointF(12.2, 19.4),
            QPointF(7.0, 14.8),
            QPointF(3.0, 14.8),
        ])
        p.drawPolygon(speaker)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(c, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(13.0, 8.2, 4.4, 7.6), -60 * 16, 120 * 16)
        p.drawArc(QRectF(14.5, 5.2, 6.8, 13.6), -55 * 16, 110 * 16)

    elif icon_type == "bot":
        # Flat robot head icon
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(4.0, 7.5, 16.0, 12.0), 3.0, 3.0)
        p.drawRoundedRect(QRectF(2.0, 11.5, 2.0, 4.0), 1.0, 1.0)
        p.drawRoundedRect(QRectF(20.0, 11.5, 2.0, 4.0), 1.0, 1.0)
        p.drawEllipse(QRectF(10.4, 2.0, 3.2, 3.2))
        p.setPen(QPen(c, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(12.0, 4.5), QPointF(12.0, 7.5))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(Qt.GlobalColor.transparent)
        p.drawEllipse(QRectF(7.4, 10.8, 2.8, 2.8))
        p.drawEllipse(QRectF(13.8, 10.8, 2.8, 2.8))
        p.drawRoundedRect(QRectF(8.5, 15.6, 7.0, 1.6), 0.8, 0.8)

    p.end()
    _STATUS_ICON_CACHE[cache_key] = pixmap
    return pixmap

def interpolate_color(col_from_str, col_to_str, progress):
    progress = max(0.0, min(1.0, progress))
    c_from = QColor(col_from_str)
    c_to = QColor(col_to_str)
    if not c_from.isValid():
        c_from = QColor("#00ffcc")
    if not c_to.isValid():
        c_to = QColor("#96ffffff")
    
    r = int(c_from.red() + (c_to.red() - c_from.red()) * progress)
    g = int(c_from.green() + (c_to.green() - c_from.green()) * progress)
    b = int(c_from.blue() + (c_to.blue() - c_from.blue()) * progress)
    a = int(c_from.alpha() + (c_to.alpha() - c_from.alpha()) * progress)
    return QColor.fromRgb(r, g, b, a).name(QColor.NameFormat.HexArgb)

class UserRowWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        
        self.row_layout = QHBoxLayout(self)
        self.row_layout.setContentsMargins(0, 0, 0, 0)
        self.row_layout.setSpacing(4)
        self.row_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        
        self.arrow_label = QLabel(self)
        self.arrow_label.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.arrow_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.arrow_label.setVisible(False)
        
        self.name_label = QLabel(self)
        self.name_label.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

        self.icons_container = QWidget(self)
        self.icons_container.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.icons_container.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.icons_layout = QHBoxLayout(self.icons_container)
        self.icons_layout.setContentsMargins(0, 0, 0, 0)
        self.icons_layout.setSpacing(3)
        self.icons_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.icons_container.setVisible(False)
        self._icon_labels = []
        self._status_icons = []
        self._icon_position = "right"
        self._icon_px = 14
        self._current_color = "#96ffffff"
        
        self.row_layout.addWidget(self.arrow_label)
        self.row_layout.addWidget(self.name_label)
        self.row_layout.addWidget(self.icons_container)
        self.row_layout.addStretch()
        
        self._current_stylesheet = ""

    def set_indent(self, px: int):
        px = max(0, int(px))
        if self.row_layout.contentsMargins().left() != px:
            self.row_layout.setContentsMargins(px, 0, 0, 0)
            self.row_layout.invalidate()
            self.updateGeometry()

    def _apply_icon_position(self, position: str):
        pos = "left" if position == "left" else "right"
        if pos == self._icon_position:
            return
        self._icon_position = pos
        while self.row_layout.count():
            self.row_layout.takeAt(0)
        self.row_layout.addWidget(self.arrow_label)
        if pos == "left":
            self.row_layout.addWidget(self.icons_container)
            self.row_layout.addWidget(self.name_label)
        else:
            self.row_layout.addWidget(self.name_label)
            self.row_layout.addWidget(self.icons_container)
        self.row_layout.addStretch()

    def _refresh_status_icons(self):
        if not self._status_icons:
            self.icons_container.setVisible(False)
            return

        needed = len(self._status_icons)
        while len(self._icon_labels) < needed:
            lbl = QLabel(self.icons_container)
            lbl.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.icons_layout.addWidget(lbl)
            self._icon_labels.append(lbl)

        for i, lbl in enumerate(self._icon_labels):
            if i < needed:
                icon_key = self._status_icons[i]
                pm = render_discord_status_icon(icon_key, self._icon_px, self._current_color)
                lbl.setPixmap(pm)
                lbl.setFixedSize(self._icon_px, self._icon_px)
                lbl.setVisible(True)
            else:
                lbl.setVisible(False)

        total_w = needed * self._icon_px + max(0, needed - 1) * 3
        self.icons_container.setFixedSize(total_w, self._icon_px)
        self.icons_container.setVisible(True)

    def set_content(self, clean_name: str, arrow_text: str = "", status_icons: list = None, icon_position: str = "right"):
        self.name_label.setText(clean_name)
        if arrow_text:
            self.arrow_label.setText(arrow_text)
            self.arrow_label.setVisible(True)
        else:
            self.arrow_label.setText("")
            self.arrow_label.setVisible(False)

        self._apply_icon_position(icon_position)
        new_icons = list(status_icons) if status_icons else []
        if new_icons != self._status_icons or (new_icons and self.icons_container.isHidden()):
            self._status_icons = new_icons
            self._refresh_status_icons()
        elif not new_icons and not self.icons_container.isHidden():
            self._status_icons = []
            self.icons_container.setVisible(False)

        self.row_layout.invalidate()
        self.updateGeometry()
            
    def setText(self, display_text: str):
        if display_text.startswith("🡅 "):
            self.set_content(display_text[2:], "🡅", self._status_icons, self._icon_position)
        elif display_text.startswith("🡇 "):
            self.set_content(display_text[2:], "🡇", self._status_icons, self._icon_position)
        else:
            self.set_content(display_text, "", self._status_icons, self._icon_position)

    def text(self) -> str:
        if not self.arrow_label.isHidden() and self.arrow_label.text():
            return f"{self.arrow_label.text()} {self.name_label.text()}"
        return self.name_label.text()

    def setFont(self, font: QFont):
        super().setFont(font)
        self.name_label.setFont(font)
        self.arrow_label.setFont(font)
        fm = QFontMetrics(font)
        new_px = max(12, int(round(fm.height() * 0.82)))
        if new_px != self._icon_px:
            self._icon_px = new_px
            if self._status_icons:
                self._refresh_status_icons()
        self.row_layout.invalidate()
        self.updateGeometry()

    def font(self) -> QFont:
        return self.name_label.font()

    def setStyleSheet(self, style: str):
        self._current_stylesheet = style
        self.name_label.setStyleSheet(style)
        self.arrow_label.setStyleSheet(style)
        m = re.search(r"color\s*:\s*([^;]+)", style)
        if m:
            col_val = m.group(1).strip()
            if col_val and col_val != self._current_color:
                self._current_color = col_val
                if self._status_icons:
                    self._refresh_status_icons()

    def styleSheet(self) -> str:
        return self._current_stylesheet


class ChannelHeaderWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self.row_layout = QHBoxLayout(self)
        self.row_layout.setContentsMargins(0, 0, 0, 1)
        self.row_layout.setSpacing(5)
        self.row_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.icon_label = QLabel(self)
        self.icon_label.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.name_label = QLabel(self)
        self.name_label.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

        self.row_layout.addWidget(self.icon_label)
        self.row_layout.addWidget(self.name_label)
        self.row_layout.addStretch()

        self._icon_px = 13
        self._icon_color = "#d8ffffff"
        self._text_color = "#d8ffffff"
        self._top_margin = 0

    def set_content(
        self,
        title: str,
        color_str: str = "#d8ffffff",
        is_current: bool = False,
        top_margin: int = 0,
        icon_color: str = None,
    ):
        top_m = max(0, int(top_margin))
        if top_m != self._top_margin:
            self._top_margin = top_m
            self.row_layout.setContentsMargins(0, top_m, 0, 1)

        self.name_label.setText(title)
        self._text_color = color_str or "#d8ffffff"
        self._icon_color = icon_color or self._text_color
        self.name_label.setStyleSheet(
            f"color: {self._text_color}; background-color: transparent; border: none;"
        )
        pm = render_discord_status_icon("voice_channel", self._icon_px, self._icon_color)
        self.icon_label.setPixmap(pm)
        self.icon_label.setFixedSize(self._icon_px, self._icon_px)

        self.row_layout.invalidate()
        self.updateGeometry()

    def setFont(self, font: QFont):
        super().setFont(font)
        hdr_font = QFont(font)
        hdr_font.setBold(True)
        self.name_label.setFont(hdr_font)
        fm = QFontMetrics(hdr_font)
        new_px = max(11, int(round(fm.height() * 0.80)))
        if new_px != self._icon_px:
            self._icon_px = new_px
            pm = render_discord_status_icon("voice_channel", self._icon_px, self._icon_color)
            self.icon_label.setPixmap(pm)
            self.icon_label.setFixedSize(self._icon_px, self._icon_px)
        self.row_layout.invalidate()
        self.updateGeometry()


def _dim_color_alpha(color_str: str, factor: float = 0.55) -> str:
    c = QColor(color_str)
    if not c.isValid():
        c = QColor("#d8ffffff")
    c.setAlpha(max(25, min(255, int(round(c.alpha() * factor)))))
    return c.name(QColor.NameFormat.HexArgb)

class OverlayWindow(QWidget):
    blink_finished = pyqtSignal()

    def __init__(self, config, overlay_id, numeric_id, parent=None):
        super().__init__(parent)
        self.config = config
        self.overlay_id = str(overlay_id)
        self.numeric_id = numeric_id
        self.move_mode = False
        self.is_blinking = False
        self.blink_count = 0
        self.blink_state = False
        self.user_history = {}
        self.last_talk_time = {}
        self.talking_now = {}
        self.whisper_now = {}
        self.last_talk_was_whisper = {}
        self.user_status_icons = {}
        self.last_clients = []
        self.is_initial_snapshot = True
        self.discord_channels_state = None
        self.extra_channel_history = {}
        self._extra_channels_initialized = set()
        
        # Give this widget an object name to apply styles exclusively
        self.setObjectName("OverlayWindowMain")
        
        # Setup window properties
        if sys.platform == "win32":
            # On Windows: Tool prevents taskbar entry, Frameless + WindowStaysOnTop creates transparent overlay
            flags = (
                Qt.WindowType.FramelessWindowHint |
                Qt.WindowType.WindowStaysOnTopHint |
                Qt.WindowType.Tool |
                Qt.WindowType.WindowTransparentForInput |
                Qt.WindowType.WindowDoesNotAcceptFocus |
                Qt.WindowType.NoDropShadowWindowHint
            )
        else:
            # With X11 bypass, Tool + WindowDoesNotAcceptFocus prevents taskbar entry and XWayland/KWin focus stealing
            flags = (
                Qt.WindowType.Tool |
                Qt.WindowType.FramelessWindowHint |
                Qt.WindowType.WindowStaysOnTopHint |
                Qt.WindowType.BypassWindowManagerHint |
                Qt.WindowType.WindowTransparentForInput |
                Qt.WindowType.WindowDoesNotAcceptFocus |
                Qt.WindowType.NoDropShadowWindowHint
            )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        
        self.layout = QVBoxLayout()
        self.layout.setContentsMargins(22, 22, 22, 22)
        self.layout.setSpacing(2)
        self.layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.setLayout(self.layout)
        
        # Build Header Widget
        self.header_widget = QWidget()
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 10)
        
        self.icon_label = QLabel("•••")
        self.icon_label.setStyleSheet("color: rgba(255, 255, 255, 180); font-weight: bold; font-size: 14px;")
        self.icon_label.setVisible(self.config.get("show_three_dots", False))
        
        self.logo_label = QLabel()
        icon_path = os.path.join(os.path.dirname(__file__), "icon.png")
        pixmap = QPixmap(icon_path).scaled(20, 20, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.logo_label.setPixmap(pixmap)
        
        self.title_label = QLabel(f"KOverlay - ID {self.numeric_id}")
        title_font = self.title_label.font()
        title_font.setBold(True)
        self.title_label.setFont(title_font)
        self.title_label.setStyleSheet("color: white;")
        
        header_layout.addWidget(self.icon_label)
        header_layout.addWidget(self.logo_label)
        header_layout.addWidget(self.title_label)
        header_layout.addStretch()
        self.header_widget.setLayout(header_layout)
        
        self.layout.addWidget(self.header_widget)

        # Auth / status warning banner (e.g. Discord authorization expired)
        self.alert_widget = QWidget()
        self.alert_widget.setStyleSheet("background-color: transparent; border: none;")
        alert_layout = QHBoxLayout(self.alert_widget)
        alert_layout.setContentsMargins(0, 2, 0, 2)
        alert_layout.setSpacing(6)
        self.alert_icon_label = QLabel()
        self.alert_icon_label.setStyleSheet("background-color: transparent; border: none;")
        self.alert_text_label = QLabel()
        self.alert_text_label.setStyleSheet("color: #ffbe3b; background-color: transparent; border: none; font-weight: bold;")
        alert_layout.addWidget(self.alert_icon_label)
        alert_layout.addWidget(self.alert_text_label)
        alert_layout.addStretch()
        self.alert_widget.setVisible(False)
        self.layout.addWidget(self.alert_widget)
        
        # Container for users to separate them from the header
        self.users_container = QVBoxLayout()
        self.users_container.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.layout.addLayout(self.users_container)
        
        self.labels = {}
        self.channel_headers = {}
        self.extra_channel_labels = {}
        
        self.blink_timer = QTimer(self)
        self.blink_timer.timeout.connect(self._on_blink_tick)

        self.fade_timer = QTimer(self)
        self.fade_timer.setInterval(40)
        self.fade_timer.timeout.connect(self._on_fade_tick)

        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(1000)
        self.refresh_timer.timeout.connect(self._on_refresh_tick)
        self.refresh_timer.start()
        
        self.setMinimumSize(50, 20)
        self._user_moved = False
        self._dragging = False
        self._was_right_anchored = self._is_right_anchored()
        self._last_refresh_tick_time = time.time()
        self._wake_timers = []
        
        self.update_style()
        self.apply_configured_position()

    def _is_right_anchored(self) -> bool:
        return bool(self.config.get("dynamic_width", True) and self.config.get("dynamic_width_right_anchor", False))

    def _sanitize_position(self, x, y, width=None):
        """
        Sanity check: ensures overlay (x, y) is at least partially visible on a connected monitor.
        If it is off-screen, in a multi-monitor dead zone, or on a sleeping/disconnected monitor,
        returns a temporary safe position on the primary monitor WITHOUT overwriting config.json.
        """
        from PyQt6.QtWidgets import QApplication
        from PyQt6.QtCore import QRect
        
        app = QApplication.instance()
        screens = app.screens() if app else []
        if not screens:
            return int(x), int(y)
            
        # The top/header area of the overlay (where it can be seen and grabbed) must be on a screen.
        # Use full screen.geometry() so panel/layer-shell startup delays after sleep in KDE Plasma 6.8
        # do not invalidate valid monitor coordinates.
        check_w = max(int(width if width is not None else self.width()), 80)
        header_rect = QRect(int(x), int(y), check_w, 30)
        
        for screen in screens:
            geom = screen.geometry()
            if not geom.isValid() or geom.width() <= 0 or geom.height() <= 0:
                continue
            intersect = geom.intersected(header_rect)
            if intersect.width() >= 30 and intersect.height() >= 20:
                return int(x), int(y)  # Valid and visible
                
        # Off-screen or on a currently sleeping/disconnected monitor:
        # return temporary fallback position on primary monitor without overwriting config
        return self._get_default_position()

    def _get_configured_target_pos(self, width=None):
        """
        Returns the sanitized target (x, y) position for the overlay given its target width.
        When right-anchored dynamic width is enabled, keeps the right edge fixed at pos_right.
        """
        if width is None:
            width = max(self.width(), 50)
        width = max(int(width), 50)
        mon_cfg = self.config.get("overlay_ids", {}).get(self.overlay_id, {})
        if "pos_x" in mon_cfg and "pos_y" in mon_cfg:
            if self._is_right_anchored():
                pos_right = mon_cfg.get("pos_right")
                if pos_right is None:
                    pos_right = int(mon_cfg["pos_x"]) + width
                    mon_cfg["pos_right"] = pos_right
                raw_x = int(pos_right) - width
            else:
                raw_x = int(mon_cfg["pos_x"])
            raw_y = int(mon_cfg["pos_y"])
            return self._sanitize_position(raw_x, raw_y, width)
        return self._get_default_position()

    def apply_configured_position(self, force=False):
        """
        Moves the overlay to its saved position from config (or temporary fallback if target screen
        is currently unavailable). When force=True on Linux/XWayland, nudges the widget by 1px first
        if needed so Qt is guaranteed to emit a native ConfigureWindow to KWin.
        """
        if getattr(self, '_dragging', False):
            return
        if self.move_mode:
            mon_cfg = self.config.get("overlay_ids", {}).get(self.overlay_id, {})
            if "pos_x" not in mon_cfg or "pos_y" not in mon_cfg:
                new_x, new_y = self._get_default_position()
            else:
                new_x, new_y = self._get_configured_target_pos(self.width())
        else:
            new_x, new_y = self._get_configured_target_pos(self.width())

        new_x, new_y = int(new_x), int(new_y)
        if force and sys.platform != "win32" and self.pos().x() == new_x and self.pos().y() == new_y:
            self.move(new_x + 1, new_y)

        self.move(new_x, new_y)
        win_handle = self.windowHandle()
        if win_handle is not None:
            win_handle.setPosition(new_x, new_y)

    def _schedule_post_wake_restore(self):
        """
        Schedules multiple staggered position restorations after system sleep/resume or monitor wake
        to handle asynchronous DisplayPort/HDMI re-initialization in Plasma 6.8 and Windows.
        """
        if getattr(self, "is_primary", False):
            try:
                from tts_manager import get_tts_manager
                get_tts_manager().clear_queue()
            except Exception:
                pass
        for delay_ms in (500, 1500, 3000, 5000):
            QTimer.singleShot(delay_ms, lambda: self.apply_configured_position(force=True))

    def _get_default_position(self):
        """
        Calculates a side-by-side centered position on the primary monitor for this overlay.
        """
        from PyQt6.QtWidgets import QApplication
        
        app = QApplication.instance()
        primary = app.primaryScreen() if app else None
        if not primary and app and app.screens():
            primary = app.screens()[0]
            
        if not primary:
            offset = 50 * self.numeric_id
            return offset, offset
            
        avail = primary.availableGeometry()
        if not avail.isValid() or avail.width() <= 0 or avail.height() <= 0:
            avail = primary.geometry()
        gap = 24
        overlay_w = max(self.width(), 200)
        overlay_h = max(self.height(), 100)
        
        total_w = 4 * overlay_w + 3 * gap
        start_x = avail.x() + max(0, (avail.width() - total_w) // 2)
        center_y = avail.y() + max(0, (avail.height() - overlay_h) // 2)
        
        idx_offset = (self.numeric_id - 1) * (overlay_w + gap)
        new_x = start_x + idx_offset
        new_y = center_y
        
        new_x = min(max(new_x, avail.x()), avail.x() + max(0, avail.width() - overlay_w))
        new_y = min(max(new_y, avail.y()), avail.y() + max(0, avail.height() - overlay_h))
        return new_x, new_y
        
    def _apply_win32_click_through(self, transparent=True):
        if sys.platform != "win32":
            return
        try:
            import ctypes
            hwnd = int(self.winId())
            if hwnd:
                GWL_EXSTYLE = -20
                WS_EX_LAYERED = 0x00080000
                WS_EX_TRANSPARENT = 0x00000020
                WS_EX_NOACTIVATE = 0x08000000
                user32 = ctypes.windll.user32
                style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                if transparent:
                    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE)
                else:
                    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, (style | WS_EX_LAYERED | WS_EX_NOACTIVATE) & ~WS_EX_TRANSPARENT)
        except Exception:
            pass

    def showEvent(self, event):
        super().showEvent(event)
        self.apply_configured_position(force=False)
        self._apply_win32_click_through(not self.move_mode)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        opacity_normal = self.config.get("opacity_normal", 0.0)
        opacity_move = self.config.get("opacity_move", self.config.get("opacity", 0.8))
        hex_color = self.config.get("bg_color", "#000000")
        
        c = QColor(hex_color)
        margin = 8
        bg_rect = self.rect().adjusted(margin, margin, -margin, -margin)
        
        if self.move_mode:
            c.setAlphaF(opacity_move)
            painter.setPen(QPen(QColor("#666666"), 2, Qt.PenStyle.DashLine))
        else:
            if getattr(self, 'is_blinking', False) and getattr(self, 'blink_state', False):
                c.setAlphaF(max(opacity_normal, 0.4))
                
                # Draw pulsating outer glow
                painter.setBrush(Qt.BrushStyle.NoBrush)
                for i in range(1, margin + 1):
                    alpha = int(180 * (margin + 1 - i) / margin)
                    painter.setPen(QPen(QColor(255, 0, 0, alpha), 2))
                    painter.drawRoundedRect(bg_rect.adjusted(-i, -i, i, i), 6 + i/2, 6 + i/2)
                
                painter.setPen(QPen(QColor(255, 50, 50, 255), 2, Qt.PenStyle.SolidLine))
            else:
                c.setAlphaF(opacity_normal)
                painter.setPen(Qt.PenStyle.NoPen)
                
        painter.setBrush(c)
        painter.drawRoundedRect(bg_rect, 5, 5)
        
    def start_blink(self):
        self.is_blinking = True
        self.blink_count = 0
        self.blink_state = False
        self.show()
        self.blink_timer.start(500) # 500ms = 1Hz cycle
        self._on_blink_tick()
        
    def _on_blink_tick(self):
        self.blink_state = not self.blink_state
        self.update_style()
        self.blink_count += 1
        
        if self.blink_count >= 10: # 5 full cycles
            self.blink_timer.stop()
            self.is_blinking = False
            self.update_style()
            self.blink_finished.emit()

    def _on_fade_tick(self):
        current_time = time.time()
        fade_duration = float(self.config.get("speaker_fade_duration", 5))
        if fade_duration <= 0:
            self.fade_timer.stop()
            return

        col_normal = self.config.get('text_color_normal', '#96ffffff')
        if col_normal.startswith('rgba'): col_normal = '#96ffffff'
        col_talking = self.config.get('text_color_talking', '#00FFCC')
        if col_talking.startswith('rgba'): col_talking = '#00FFCC'
        col_whisper = self.config.get('text_color_whisper', '#ff9900')
        if col_whisper.startswith('rgba'): col_whisper = '#ff9900'

        sort_mode = self.config.get("sort_order", "alphabetical_fading_top")
        needs_resort = False

        any_fading = False
        for name, lbl in list(self.labels.items()):
            data = self.user_history.get(name, {})
            if data.get("leave_time") is not None:
                continue
            if self.talking_now.get(name, False):
                continue

            last_talk = self.last_talk_time.get(name, 0)
            elapsed = current_time - last_talk
            if last_talk > 0 and elapsed < fade_duration:
                any_fading = True
                progress = elapsed / fade_duration
                from_col = col_whisper if self.last_talk_was_whisper.get(name, False) else col_talking
                col = interpolate_color(from_col, col_normal, progress)
                lbl.setStyleSheet(f"color: {col}; background-color: transparent; border: none;")
            elif last_talk > 0 and elapsed >= fade_duration:
                if data.get("external", False):
                    needs_resort = True
                elif col_normal not in lbl.styleSheet():
                    lbl.setStyleSheet(f"color: {col_normal}; background-color: transparent; border: none;")
                    if sort_mode == "alphabetical_fading_top":
                        needs_resort = True

        if needs_resort and hasattr(self, 'last_clients') and self.last_clients is not None:
            self.update_clients(self.last_clients, getattr(self, 'current_cid', None))

        if not any_fading:
            self.fade_timer.stop()

    def _on_refresh_tick(self):
        current_time = time.time()
        last_tick = getattr(self, '_last_refresh_tick_time', current_time)
        self._last_refresh_tick_time = current_time

        # Detect system wake from suspend/sleep (1s timer jumped by > 3s)
        if current_time - last_tick > 3.0:
            self._schedule_post_wake_restore()

        if not self.move_mode and self.isVisible():
            mon_cfg = self.config.get("overlay_ids", {}).get(self.overlay_id, {})
            if "pos_x" in mon_cfg and "pos_y" in mon_cfg:
                target_x, target_y = self._get_configured_target_pos(self.width())
                if self.pos().x() != target_x or self.pos().y() != target_y:
                    self.apply_configured_position(force=True)

        if not hasattr(self, 'last_clients') or self.last_clients is None:
            return
            
        history_enabled = self.config.get("history_enabled", False)
        history_duration = float(self.config.get("history_duration", 60))

        # Only trigger an update if there is something pending expiration:
        # 1) A user who left and needs to be pruned when history_duration elapses
        # 2) A user who joined recently and still has '🡅' displayed that needs to be removed
        # 3) A user whose fade duration elapsed in alphabetical_fading_top mode
        has_pending = False
        if history_enabled:
            for data in self.user_history.values():
                if data.get("leave_time") is not None:
                    has_pending = True
                    break
                join_time = data.get("join_time", 0)
                if join_time > 0 and (current_time - join_time < history_duration + 2):
                    has_pending = True
                    break
        else:
            if any(d.get("leave_time") is not None for d in self.user_history.values()):
                has_pending = True

        if not has_pending and getattr(self, 'extra_channel_history', None):
            if history_enabled:
                for ch_hist in self.extra_channel_history.values():
                    for data in ch_hist.values():
                        if data.get("leave_time") is not None:
                            has_pending = True
                            break
                        join_time = data.get("join_time", 0)
                        if join_time > 0 and (current_time - join_time < history_duration + 2):
                            has_pending = True
                            break
                    if has_pending:
                        break
            else:
                if any(
                    d.get("leave_time") is not None
                    for ch_hist in self.extra_channel_history.values()
                    for d in ch_hist.values()
                ):
                    has_pending = True

        if not has_pending and any(d.get("external", False) for d in self.user_history.values()):
            has_pending = True

        sort_mode = self.config.get("sort_order", "alphabetical_fading_top")
        if not has_pending and sort_mode == "alphabetical_fading_top":
            fade_duration = float(self.config.get("speaker_fade_duration", 5))
            if fade_duration > 0:
                for name, data in self.user_history.items():
                    if data.get("leave_time") is None:
                        last_talk = self.last_talk_time.get(name, 0)
                        if last_talk > 0 and (current_time - last_talk < fade_duration + 2):
                            has_pending = True
                            break

        if has_pending:
            self.update_clients(self.last_clients, getattr(self, 'current_cid', None))

    def set_move_mode(self, enabled):
        was_move_mode = getattr(self, 'move_mode', False)
        self.move_mode = enabled
        
        if sys.platform == "win32":
            flags = (
                Qt.WindowType.FramelessWindowHint |
                Qt.WindowType.WindowStaysOnTopHint |
                Qt.WindowType.Tool |
                Qt.WindowType.WindowDoesNotAcceptFocus |
                Qt.WindowType.NoDropShadowWindowHint
            )
        else:
            flags = (
                Qt.WindowType.Tool |
                Qt.WindowType.FramelessWindowHint |
                Qt.WindowType.WindowStaysOnTopHint |
                Qt.WindowType.BypassWindowManagerHint |
                Qt.WindowType.WindowDoesNotAcceptFocus |
                Qt.WindowType.NoDropShadowWindowHint
            )

        if not self.move_mode:
            flags |= Qt.WindowType.WindowTransparentForInput
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            
            # Only save position when exiting move mode if the user actually dragged the window
            # or if this overlay had no saved position in config yet.
            if was_move_mode:
                self._dragging = False
                if "overlay_ids" not in self.config:
                    self.config["overlay_ids"] = {}
                if self.overlay_id not in self.config["overlay_ids"]:
                    self.config["overlay_ids"][self.overlay_id] = {}
                mon_cfg = self.config["overlay_ids"][self.overlay_id]
                if getattr(self, '_user_moved', False) or "pos_x" not in mon_cfg or "pos_y" not in mon_cfg:
                    new_x, new_y = self._sanitize_position(self.pos().x(), self.pos().y(), self.width())
                    mon_cfg["pos_x"] = new_x
                    mon_cfg["pos_y"] = new_y
                    mon_cfg["pos_right"] = new_x + self.width()
                    if hasattr(self, 'save_callback') and self.save_callback:
                        self.save_callback()
                self._user_moved = False
        else:
            self._user_moved = False
            self._dragging = False
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
            
        if was_move_mode != self.move_mode:
            self.setWindowFlags(flags)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.update_style()
        is_enabled = self.config.get("overlay_ids", {}).get(self.overlay_id, {}).get("enabled", False)
        if self.move_mode or is_enabled:
            if not self.isVisible():
                self.show()
            self.apply_configured_position(force=False)
        else:
            self.hide()
        self._apply_win32_click_through(not self.move_mode)
        
    def update_style(self):
        show_header = self.config.get("show_header", True)
        show_three_dots = self.config.get("show_three_dots", False)
        
        dots_str = "•" * self.numeric_id
        self.icon_label.setText(dots_str)
        
        if show_header or show_three_dots:
            self.header_widget.setVisible(True)
            if not show_header and show_three_dots:
                self.icon_label.setVisible(True)
                self.logo_label.setVisible(False)
                self.title_label.setVisible(False)
                self.header_widget.layout().setContentsMargins(0, 0, 0, 0)
                self.icon_label.setStyleSheet("color: rgba(255, 255, 255, 180); font-weight: bold; font-size: 16px; padding: 0px; margin: 0px;")
                self.icon_label.setFixedHeight(12)
                self.layout.setContentsMargins(22, 10, 22, 22)
            elif show_header and not show_three_dots:
                self.icon_label.setVisible(False)
                self.logo_label.setVisible(True)
                self.title_label.setVisible(True)
                self.icon_label.setMinimumHeight(0)
                self.icon_label.setMaximumHeight(16777215)
                self.header_widget.layout().setContentsMargins(0, 0, 0, 10)
                self.layout.setContentsMargins(22, 22, 22, 22)
            else:
                self.icon_label.setVisible(True)
                self.logo_label.setVisible(True)
                self.title_label.setVisible(True)
                self.icon_label.setMinimumHeight(0)
                self.icon_label.setMaximumHeight(16777215)
                self.header_widget.layout().setContentsMargins(0, 0, 0, 10)
                self.layout.setContentsMargins(22, 22, 22, 22)
        else:
            self.header_widget.setVisible(False)
            self.layout.setContentsMargins(22, 22, 22, 22)
        
        # Trigger a repaint
        self.update()
        
        # Update fonts and colors on style change
        font_family = self.config.get("font_family", "Sans Serif")
        font_size = self.config.get("font_size", 11)
        cfg_line_height = self.config.get("line_height", 0)
        col_normal = self.config.get('text_color_normal', '#96ffffff')
        if col_normal.startswith('rgba'): col_normal = '#96ffffff'
        
        test_font = QFont(font_family, font_size, QFont.Weight.Bold)
        fm = QFontMetrics(test_font)
        row_height = cfg_line_height if (cfg_line_height and cfg_line_height > 0) else max(fm.lineSpacing(), 12)
        
        for lbl in self.labels.values():
            lbl.setFont(test_font)
            lbl.setFixedHeight(row_height)
            
            # If we don't know talking state here, we just apply normal color or preserve talking color
            # Actually, we can check its current color, but it's better to just wait for next tick or apply normal
            # For immediate feedback on normal color:
            if "#00FFCC" not in lbl.styleSheet() and col_normal not in lbl.styleSheet():
                # We can't perfectly know talking state without clients list, but we can guess based on current stylesheet
                # If it currently has the old talking color or new talking color:
                if "transparent" in lbl.styleSheet():
                    pass # We will let update_clients handle the color toggle

        header_font, _hdr_h, other_font, other_row_height, _c1, _c2, _c3 = self._get_discord_multichannel_styles(
            font_family, font_size, cfg_line_height
        )
        for hdr in self.channel_headers.values():
            hdr.setFont(header_font)
        for lbl in self.extra_channel_labels.values():
            lbl.setFont(other_font)
            lbl.setFixedHeight(other_row_height)
            
        # Update width & geometry settings
        self.layout.setSizeConstraint(QVBoxLayout.SizeConstraint.SetNoConstraint)
        
        if hasattr(self, 'last_clients') and (
            self.last_clients
            or self.user_history
            or self.channel_headers
            or self.extra_channel_labels
            or self.discord_channels_state
        ):
            self.update_clients(self.last_clients, getattr(self, 'current_cid', None))
        else:
            self._update_overlay_geometry()

    def _update_overlay_geometry(self):
        """
        Synchronously recalculates and applies the exact width, height, and (when right-anchored)
        horizontal position of the overlay window so height always shrinks immediately when a user
        leaves and the right edge remains fixed when dynamic_width_right_anchor is enabled.
        """
        self.layout.setSizeConstraint(QVBoxLayout.SizeConstraint.SetNoConstraint)
        self.setMinimumSize(50, 20)
        self.setMaximumSize(16777215, 16777215)

        for lbl in self.labels.values():
            lbl.row_layout.invalidate()
            lbl.updateGeometry()
        for hdr in self.channel_headers.values():
            hdr.row_layout.invalidate()
            hdr.updateGeometry()
        for lbl in self.extra_channel_labels.values():
            lbl.row_layout.invalidate()
            lbl.updateGeometry()
        if self.header_widget.layout() is not None:
            self.header_widget.layout().invalidate()
        self.header_widget.updateGeometry()
        if hasattr(self, 'alert_widget') and self.alert_widget.layout() is not None:
            self.alert_widget.layout().invalidate()
            self.alert_widget.updateGeometry()
        self.users_container.invalidate()
        self.layout.invalidate()
        self.layout.activate()

        hint = self.layout.totalSizeHint()
        target_h = max(20, hint.height())
        if self.config.get("dynamic_width", True):
            target_w = max(50, hint.width())
        else:
            target_w = max(50, int(self.config.get("fixed_width", 200)))

        is_right_anchored = self._is_right_anchored()
        was_right_anchored = getattr(self, "_was_right_anchored", None)
        mon_cfg = self.config.get("overlay_ids", {}).get(self.overlay_id)
        if mon_cfg is not None and "pos_x" in mon_cfg and "pos_y" in mon_cfg:
            if is_right_anchored:
                if not was_right_anchored or "pos_right" not in mon_cfg:
                    current_w = self.width() if self.width() >= 50 else target_w
                    mon_cfg["pos_right"] = int(mon_cfg["pos_x"]) + current_w
            elif was_right_anchored and "pos_right" in mon_cfg:
                current_w = self.width() if self.width() >= 50 else target_w
                mon_cfg["pos_x"] = int(mon_cfg["pos_right"]) - current_w
        self._was_right_anchored = is_right_anchored

        win_handle = self.windowHandle()
        if not getattr(self, "_dragging", False):
            if self.move_mode and (mon_cfg is None or "pos_x" not in mon_cfg or "pos_y" not in mon_cfg):
                target_x, target_y = self.pos().x(), self.pos().y()
            else:
                target_x, target_y = self._get_configured_target_pos(target_w)
            target_x, target_y = int(target_x), int(target_y)
            self.setGeometry(target_x, target_y, target_w, target_h)
            if win_handle is not None:
                win_handle.setGeometry(target_x, target_y, target_w, target_h)
        else:
            self.resize(target_w, target_h)
            if win_handle is not None:
                win_handle.resize(target_w, target_h)

        self.setFixedSize(target_w, target_h)
        self.update()

    def _get_discord_multichannel_styles(self, font_family: str, font_size: int, cfg_line_height: int):
        cfg_ch_name_size = int(self.config.get("discord_channel_name_font_size", 0) or 0)
        header_font_size = cfg_ch_name_size if cfg_ch_name_size > 0 else max(8, int(font_size) - 1)
        header_font = QFont(font_family, header_font_size, QFont.Weight.Bold)
        header_fm = QFontMetrics(header_font)
        header_row_height = max(header_fm.lineSpacing(), 12)

        cfg_other_size = int(self.config.get("discord_other_channel_font_size", 0) or 0)
        other_font_size = cfg_other_size if cfg_other_size > 0 else int(font_size)
        other_font = QFont(font_family, other_font_size, QFont.Weight.Bold)
        other_fm = QFontMetrics(other_font)
        other_row_height = (
            cfg_line_height if (cfg_line_height and cfg_line_height > 0) else max(other_fm.lineSpacing(), 12)
        )

        col_ch_cur = str(self.config.get("discord_channel_name_color", "#ffffffff") or "#ffffffff")
        if col_ch_cur.startswith("rgba"):
            col_ch_cur = "#ffffffff"
        col_ch_other = str(self.config.get("discord_other_channel_name_color", "#d8ffffff") or "#d8ffffff")
        if col_ch_other.startswith("rgba"):
            col_ch_other = "#d8ffffff"
        col_other_users = str(self.config.get("discord_other_channel_text_color", "#96ffffff") or "#96ffffff")
        if col_other_users.startswith("rgba"):
            col_other_users = "#96ffffff"

        return header_font, header_row_height, other_font, other_row_height, col_ch_cur, col_ch_other, col_other_users

    def _clear_widget_map(self, widget_map: dict):
        for w in list(widget_map.values()):
            self.users_container.removeWidget(w)
            w.hide()
            w.setParent(None)
            w.deleteLater()
        widget_map.clear()

    def _clear_current_channel_state(self):
        """Resets current-channel user history & labels while preserving extra Discord watched channels."""
        self.user_history.clear()
        self.last_talk_time.clear()
        self.talking_now.clear()
        self.whisper_now.clear()
        self.last_talk_was_whisper.clear()
        self.user_status_icons.clear()
        self.last_clients = []
        self.current_cid = None
        self.is_initial_snapshot = True
        self._clear_widget_map(self.labels)
        if hasattr(self, 'fade_timer') and self.fade_timer.isActive():
            self.fade_timer.stop()

    def reset_voice_state(self):
        """Cleanly resets all user history, labels, and state without triggering leave/join events or TTS."""
        self.discord_channels_state = None
        self.extra_channel_history.clear()
        self._extra_channels_initialized.clear()
        self._clear_current_channel_state()
        self._clear_widget_map(self.channel_headers)
        self._clear_widget_map(self.extra_channel_labels)

        if getattr(self, "is_primary", False):
            try:
                from tts_manager import get_tts_manager
                get_tts_manager().clear_queue()
            except Exception:
                pass

        self._update_overlay_geometry()

    def update_discord_channels_state(self, state):
        self.discord_channels_state = state
        self.update_clients()

    @staticmethod
    def _is_valid_display_name(name: str) -> bool:
        s = (name or "").strip()
        return bool(s and not re.match(r"^[Uu]ser_\d+$", s) and s.lower() != "unknown")

    def _update_extra_channel_history(self, cid: str, raw_members: list, is_synced: bool, current_time: float) -> list:
        history_enabled = bool(self.config.get("history_enabled", False))
        history_duration = float(self.config.get("history_duration", 60))

        clean_members = []
        seen_keys = set()
        for m in (raw_members or []):
            if not isinstance(m, dict):
                continue
            name = (m.get("name") or "").strip()
            if not self._is_valid_display_name(name):
                continue
            m_key = str(m.get("clid") or name)
            if m_key in seen_keys:
                continue
            seen_keys.add(m_key)
            clean_members.append((m_key, m))

        if not history_enabled:
            ch_hist = {}
            for m_key, m in clean_members:
                ch_hist[m_key] = {
                    "key": m_key,
                    "name": (m.get("name") or "").strip(),
                    "join_time": 0,
                    "leave_time": None,
                    "status_icons": list(m.get("status_icons", [])),
                    "is_self": bool(m.get("is_self", False)),
                }
            self.extra_channel_history[cid] = ch_hist
            if is_synced:
                self._extra_channels_initialized.add(cid)
            return list(ch_hist.values())

        ch_hist = self.extra_channel_history.setdefault(cid, {})
        is_initial = cid not in self._extra_channels_initialized
        if is_synced:
            self._extra_channels_initialized.add(cid)

        active_keys = set()
        for m_key, m in clean_members:
            active_keys.add(m_key)
            is_self_user = bool(m.get("is_self", False))
            m_name = (m.get("name") or "").strip()
            m_icons = list(m.get("status_icons", []))
            if m_key not in ch_hist:
                join_time = 0 if (is_initial or is_self_user) else current_time
                ch_hist[m_key] = {
                    "key": m_key,
                    "name": m_name,
                    "join_time": join_time,
                    "leave_time": None,
                    "status_icons": m_icons,
                    "is_self": is_self_user,
                }
            else:
                entry = ch_hist[m_key]
                if entry.get("leave_time") is not None:
                    entry["join_time"] = 0 if (is_initial or is_self_user) else current_time
                    entry["leave_time"] = None
                elif is_self_user:
                    entry["join_time"] = 0
                entry["name"] = m_name
                entry["status_icons"] = m_icons
                entry["is_self"] = is_self_user

        if not is_initial and is_synced:
            for m_key, entry in list(ch_hist.items()):
                if m_key not in active_keys:
                    if entry.get("is_self", False):
                        del ch_hist[m_key]
                        continue
                    if entry.get("leave_time") is None:
                        entry["leave_time"] = current_time
                    elif current_time - entry["leave_time"] > history_duration:
                        del ch_hist[m_key]

        return list(ch_hist.values())

    def _compute_discord_display_sections(self, current_cid, current_time: float = None):
        if current_time is None:
            current_time = time.time()
        if self.config.get("voice_backend", "ts3") != "discord":
            return False, []

        raw_watched = self.config.get("discord_watched_channels", [])
        watched_ids = []
        seen_w = set()
        for x in raw_watched:
            if x is None:
                continue
            sx = str(x).strip()
            if sx and sx not in seen_w:
                seen_w.add(sx)
                watched_ids.append(sx)

        if not watched_ids:
            self.extra_channel_history.clear()
            self._extra_channels_initialized.clear()
            return False, []

        current_cid_str = str(current_cid).strip() if (current_cid is not None and str(current_cid).strip() != "") else None
        if current_cid_str:
            self.extra_channel_history.pop(current_cid_str, None)
            self._extra_channels_initialized.discard(current_cid_str)

        for old_cid in list(self.extra_channel_history.keys()):
            if old_cid not in seen_w:
                self.extra_channel_history.pop(old_cid, None)
                self._extra_channels_initialized.discard(old_cid)

        candidate_cids = list(watched_ids)
        # Always show the channel the user is currently in, even if excluded/unchecked
        if current_cid_str and current_cid_str not in seen_w:
            candidate_cids.append(current_cid_str)

        state = self.discord_channels_state if isinstance(self.discord_channels_state, dict) else {}
        state_channels = state.get("channels") if isinstance(state.get("channels"), dict) else {}
        cache = self.config.get("discord_channel_names_cache", {})
        if not isinstance(cache, dict):
            cache = {}

        def _get_ch_name(cid: str) -> str:
            sc = state_channels.get(cid)
            if isinstance(sc, dict) and sc.get("name"):
                return str(sc["name"])
            if cid == current_cid_str and state.get("current_channel_name"):
                return str(state.get("current_channel_name"))
            cached = cache.get(cid)
            if isinstance(cached, dict) and cached.get("name"):
                return str(cached["name"])
            return f"Channel {cid}"

        order_list = [str(x) for x in self.config.get("discord_channel_order", []) if x is not None and str(x).strip()]
        order_rank = {cid: idx for idx, cid in enumerate(order_list)}
        watched_rank = {cid: idx for idx, cid in enumerate(watched_ids)}
        current_first = bool(self.config.get("discord_current_channel_first", True))

        if current_first and current_cid_str and current_cid_str in candidate_cids:
            others = [c for c in candidate_cids if c != current_cid_str]
            others.sort(key=lambda c: (order_rank.get(c, 10**6), watched_rank.get(c, 10**6), _get_ch_name(c).lower()))
            ordered_cids = [current_cid_str] + others
        else:
            ordered_cids = sorted(
                candidate_cids,
                key=lambda c: (
                    0 if (not current_first and c == current_cid_str and c not in order_rank) else 1,
                    order_rank.get(c, 10**6),
                    watched_rank.get(c, 10**6),
                    _get_ch_name(c).lower(),
                ),
            )

        from config import clean_nickname
        show_empty = bool(self.config.get("discord_show_empty_channels", True))
        limit_enabled = bool(self.config.get("limit_users_enabled", False))
        limit_count = 0
        if limit_enabled:
            try:
                limit_count = int(str(self.config.get("limit_users_count", "10")).strip())
            except ValueError:
                limit_count = 0

        sections = []
        for cid in ordered_cids:
            is_cur = bool(current_cid_str and cid == current_cid_str)
            ch_name = _get_ch_name(cid)
            if is_cur:
                sections.append({
                    "id": cid,
                    "name": ch_name,
                    "is_current": True,
                    "members": [],
                })
            else:
                sc = state_channels.get(cid)
                raw_members = sc.get("members", []) if isinstance(sc, dict) else []
                if isinstance(sc, dict) and "synced" in sc:
                    is_synced = bool(sc["synced"])
                else:
                    is_synced = isinstance(sc, dict)

                entries = self._update_extra_channel_history(cid, raw_members, is_synced, current_time)
                active_entries = [e for e in entries if e.get("leave_time") is None]
                left_entries = [e for e in entries if e.get("leave_time") is not None]
                active_entries.sort(key=lambda e: clean_nickname(e["name"], self.config).lower())
                left_entries.sort(key=lambda e: (-(e.get("leave_time") or 0), clean_nickname(e["name"], self.config).lower()))
                if limit_enabled and limit_count > 0:
                    active_entries = active_entries[:limit_count]
                display_entries = active_entries + left_entries
                if not display_entries and not show_empty:
                    continue
                sections.append({
                    "id": cid,
                    "name": ch_name,
                    "is_current": False,
                    "members": display_entries,
                })

        return True, sections

    def set_auth_warning(self, message: str | None):
        """Shows or hides an in-overlay warning banner with a monochrome warning icon."""
        if not hasattr(self, 'alert_widget'):
            return
        if message:
            font_size = max(10, int(self.config.get("font_size", 14)))
            icon_px = max(14, font_size + 2)
            font = QFont(self.config.get("font_family", "Arial"), max(9, font_size - 1))
            font.setBold(True)
            self.alert_text_label.setFont(font)
            self.alert_text_label.setText(message)
            self.alert_icon_label.setPixmap(render_discord_status_icon("warning", icon_px, "#ffbe3b"))
            self.alert_widget.setVisible(True)
        else:
            self.alert_widget.setVisible(False)
        self._update_overlay_geometry()

    def update_clients(self, clients=_UNSET, my_cid=_UNSET):
        if clients is _UNSET:
            clients = getattr(self, 'last_clients', [])
        elif clients is None:
            clients = []

        if my_cid is _UNSET:
            my_cid = getattr(self, 'current_cid', None)

        # Filter out unknown/placeholder/User_XX names so they are never displayed or announced
        clean_clients = [
            c for c in clients
            if self._is_valid_display_name(c.get("name", ""))
        ]
        clients = clean_clients

        current_time = time.time()
        is_multi, sections = self._compute_discord_display_sections(my_cid, current_time=current_time)
        has_current = bool(clients and my_cid is not None and my_cid != "")

        # If disconnected from voice / not in any channel / empty channel
        if not has_current:
            if not is_multi:
                self.reset_voice_state()
                return
            self._clear_current_channel_state()
            if not sections:
                self._clear_widget_map(self.channel_headers)
                self._clear_widget_map(self.extra_channel_labels)
                self._update_overlay_geometry()
                return

        history_enabled = bool(self.config.get("history_enabled", False))
        history_duration = float(self.config.get("history_duration", 60))

        font_family = self.config.get("font_family", "Sans Serif")
        font_size = self.config.get("font_size", 11)
        cfg_line_height = self.config.get("line_height", 0)
        overlay_font = QFont(font_family, font_size, QFont.Weight.Bold)
        fm = QFontMetrics(overlay_font)
        row_height = cfg_line_height if (cfg_line_height and cfg_line_height > 0) else max(fm.lineSpacing(), 12)

        col_normal = self.config.get('text_color_normal', '#96ffffff')
        if col_normal.startswith('rgba'): col_normal = '#96ffffff'
        col_talking = self.config.get('text_color_talking', '#00FFCC')
        if col_talking.startswith('rgba'): col_talking = '#00FFCC'
        col_whisper = self.config.get('text_color_whisper', '#ff9900')
        if col_whisper.startswith('rgba'): col_whisper = '#ff9900'
        col_left = self.config.get('text_color_left', '#808080')
        if col_left.startswith('rgba'): col_left = '#808080'

        show_discord_icons = bool(self.config.get("discord_show_status_icons", True))
        discord_icon_pos = self.config.get("discord_status_icons_position", "right")
        if discord_icon_pos not in ("left", "right"):
            discord_icon_pos = "right"

        from config import clean_nickname

        display_names = []
        if has_current:
            self.last_clients = clients

            # Purge any previously stored invalid placeholder users from history
            for k in list(self.user_history.keys()):
                if not self._is_valid_display_name(k):
                    self.user_history.pop(k, None)
                    self.last_talk_time.pop(k, None)
                    self.talking_now.pop(k, None)
                    self.whisper_now.pop(k, None)
                    self.last_talk_was_whisper.pop(k, None)
                    self.user_status_icons.pop(k, None)

            fade_duration = float(self.config.get("speaker_fade_duration", 5))

            changed_channel = False
            prev_cid = getattr(self, 'current_cid', None)
            if my_cid is not None and prev_cid is not None and prev_cid != my_cid:
                self.user_history.clear()
                self.last_talk_time.clear()
                self.talking_now.clear()
                self.whisper_now.clear()
                self.last_talk_was_whisper.clear()
                self.user_status_icons.clear()
                changed_channel = True
            if my_cid is not None:
                self.current_cid = my_cid

            # Separate channel members from cross-channel (external) whisperers
            channel_clients = [c for c in clients if not c.get("external", False)]
            external_clients = [c for c in clients if c.get("external", False)]
            active_channel_names = {c["name"] for c in channel_clients}
            active_names = {c["name"] for c in clients}
            self_names = {c["name"] for c in clients if c.get("is_self", False)}

            # Track talking & whisper states, status icons, and timestamps
            for name in list(self.talking_now.keys()):
                if name not in active_names:
                    self.talking_now[name] = False
                    self.whisper_now[name] = False

            for c in clients:
                c_name = c["name"]
                is_talking = bool(c.get("talking", False))
                is_external = bool(c.get("external", False))
                is_whisper = is_talking and (bool(c.get("whisper", False)) or is_external)
                self.talking_now[c_name] = is_talking
                self.whisper_now[c_name] = is_whisper
                if show_discord_icons and c.get("status_icons"):
                    self.user_status_icons[c_name] = list(c.get("status_icons", []))
                else:
                    self.user_status_icons[c_name] = []
                if is_talking:
                    self.last_talk_time[c_name] = current_time
                    self.last_talk_was_whisper[c_name] = is_whisper

            prev_external = {
                name: data for name, data in self.user_history.items()
                if data.get("external", False)
            }

            was_empty = not any(not d.get("external", False) for d in self.user_history.values())
            is_initial = getattr(self, 'is_initial_snapshot', False) or was_empty or changed_channel
            if channel_clients:
                self.is_initial_snapshot = False

            # Update user history for local channel members
            if history_enabled:
                # Mark new users
                for c in channel_clients:
                    name = c["name"]
                    is_self_user = bool(c.get("is_self", False)) or (name in self_names)
                    if name not in self.user_history or self.user_history[name].get("external", False):
                        # User wasn't in our channel before, they joined now (join_time = 0 on initial snapshot/channel switch or self so no '🡅')
                        join_time = 0 if (is_initial or is_self_user) else current_time
                        self.user_history[name] = {
                            "join_time": join_time,
                            "leave_time": None,
                            "external": False,
                            "is_self": is_self_user,
                        }

                        if not is_initial and not is_self_user and self.config.get("tts_enabled", False) and not self.config.get("tts_muted", False) and getattr(self, "is_primary", False):
                            if self.config.get("tts_join_enabled", True):
                                template = self.config.get("tts_join_text", "%NICK joined")
                                from tts_manager import get_tts_manager, prepare_tts_nickname
                                spoken_name = prepare_tts_nickname(name, self.config)
                                text = template.replace("%NICK", spoken_name)
                                delay = self.config.get("tts_delay_ms", 0) / 1000.0
                                voice = self.config.get("tts_voice", "en-US-AriaNeural")
                                rate = self.config.get("tts_rate", "+0%")
                                vol = self.config.get("tts_volume", 80)
                                get_tts_manager().enqueue(text, voice=voice, volume=vol, delay=delay, rate=rate)
                    else:
                        if is_self_user:
                            self.user_history[name]["is_self"] = True
                            self.user_history[name]["join_time"] = 0
                        # User is known, if they previously left, they are back
                        if self.user_history[name]["leave_time"] is not None:
                            # Re-joined! We update join_time and clear leave_time
                            join_time = 0 if (is_initial or is_self_user) else current_time
                            self.user_history[name] = {
                                "join_time": join_time,
                                "leave_time": None,
                                "external": False,
                                "is_self": is_self_user,
                            }

                            if not is_initial and not is_self_user and self.config.get("tts_enabled", False) and not self.config.get("tts_muted", False) and getattr(self, "is_primary", False):
                                if self.config.get("tts_join_enabled", True):
                                    template = self.config.get("tts_join_text", "%NICK joined")
                                    from tts_manager import get_tts_manager, prepare_tts_nickname
                                    spoken_name = prepare_tts_nickname(name, self.config)
                                    text = template.replace("%NICK", spoken_name)
                                    delay = self.config.get("tts_delay_ms", 0) / 1000.0
                                    voice = self.config.get("tts_voice", "en-US-AriaNeural")
                                    rate = self.config.get("tts_rate", "+0%")
                                    vol = self.config.get("tts_volume", 80)
                                    get_tts_manager().enqueue(text, voice=voice, volume=vol, delay=delay, rate=rate)

                # Mark channel users who left (only when not in an initial snapshot or channel switch)
                if not is_initial:
                    for name, data in list(self.user_history.items()):
                        if data.get("external", False):
                            continue
                        if name not in active_channel_names:
                            if data.get("is_self", False) or (name in self_names):
                                # Never show leave history or announce leave TTS for the local user
                                del self.user_history[name]
                                self.last_talk_time.pop(name, None)
                                self.talking_now.pop(name, None)
                                self.whisper_now.pop(name, None)
                                self.last_talk_was_whisper.pop(name, None)
                                self.user_status_icons.pop(name, None)
                                continue
                            if data["leave_time"] is None:
                                # User just left
                                data["leave_time"] = current_time

                                if self.config.get("tts_enabled", False) and not self.config.get("tts_muted", False) and getattr(self, "is_primary", False):
                                    if self.config.get("tts_leave_enabled", False):
                                        template = self.config.get("tts_leave_text", "%NICK left")
                                        from tts_manager import get_tts_manager, prepare_tts_nickname
                                        spoken_name = prepare_tts_nickname(name, self.config)
                                        text = template.replace("%NICK", spoken_name)
                                        delay = self.config.get("tts_delay_ms", 0) / 1000.0
                                        voice = self.config.get("tts_voice", "en-US-AriaNeural")
                                        rate = self.config.get("tts_rate", "+0%")
                                        vol = self.config.get("tts_volume", 80)
                                        get_tts_manager().enqueue(text, voice=voice, volume=vol, delay=delay, rate=rate)
                            elif current_time - data["leave_time"] > history_duration:
                                # User left longer than history_duration, remove from history
                                del self.user_history[name]
                                self.last_talk_time.pop(name, None)
                                self.talking_now.pop(name, None)
                                self.whisper_now.pop(name, None)
                                self.last_talk_was_whisper.pop(name, None)
                                self.user_status_icons.pop(name, None)
            else:
                # History disabled, match active channel clients + preserve fading external whisperers
                self.user_history = {}
                for c in channel_clients:
                    self.user_history[c["name"]] = {
                        "join_time": 0,
                        "leave_time": None,
                        "external": False,
                        "is_self": bool(c.get("is_self", False)),
                    }
                for name, data in prev_external.items():
                    if name not in active_channel_names:
                        self.user_history[name] = data

            # Add active cross-channel (external) whisperers
            for c in external_clients:
                name = c["name"]
                if name in active_channel_names:
                    continue
                if c.get("talking", False):
                    self.user_history[name] = {"join_time": 0, "leave_time": None, "external": True, "is_self": False}

            # Prune external whisperers who stopped whispering and finished speaker_fade_duration
            for name, data in list(self.user_history.items()):
                if not data.get("external", False):
                    continue
                if self.talking_now.get(name, False):
                    continue
                last_talk = self.last_talk_time.get(name, 0)
                elapsed = current_time - last_talk
                if fade_duration <= 0 or last_talk <= 0 or elapsed >= fade_duration:
                    self.user_history.pop(name, None)
                    self.last_talk_time.pop(name, None)
                    self.talking_now.pop(name, None)
                    self.whisper_now.pop(name, None)
                    self.last_talk_was_whisper.pop(name, None)
                    self.user_status_icons.pop(name, None)

            sort_mode = self.config.get("sort_order")
            if not sort_mode or sort_mode == "voice":
                sort_mode = "recent_speakers" if self.config.get("recent_speakers_first", False) else "alphabetical_fading_top"

            # Build ordered list of names to display
            display_names = list(self.user_history.keys())

            # We need to sort: active first, then left users always at the bottom
            def sort_key(name):
                data = self.user_history.get(name, {})
                is_left = data.get("leave_time") is not None
                cleaned = clean_nickname(name, self.config).lower()

                # Rule: Always place users who left the channel at the bottom
                if is_left:
                    leave_t = data.get("leave_time", 0) or 0
                    return (99, -leave_t, cleaned)

                if sort_mode == "recent_speakers":
                    # Speaking order: most recent on top
                    last_talk = self.last_talk_time.get(name, 0)
                    if last_talk > 0:
                        return (0, -last_talk, cleaned)
                    else:
                        return (1, cleaned)

                elif sort_mode == "alphabetical":
                    # Alphabetical: speakers stay in-place within the list
                    return (0, cleaned)

                elif sort_mode == "alphabetical_fading_top":
                    # Alphabetical: recent speakers on top while talking or fading, then fall back alphabetically
                    is_talking = self.talking_now.get(name, False)
                    last_talk = self.last_talk_time.get(name, 0)
                    elapsed = current_time - last_talk if last_talk > 0 else 999999
                    is_recent_fading = is_talking or (fade_duration > 0 and last_talk > 0 and elapsed < fade_duration)

                    if is_recent_fading:
                        return (0, -last_talk, cleaned)
                    else:
                        return (1, cleaned)

                return (0, cleaned)

            display_names.sort(key=sort_key)

            # Separate active and left users so list limit only trims active users
            active_display_names = [n for n in display_names if self.user_history[n]["leave_time"] is None]
            left_display_names = [n for n in display_names if self.user_history[n]["leave_time"] is not None]

            # Limit user list if enabled (trims active users, users who left are always preserved at the bottom)
            if self.config.get("limit_users_enabled", False):
                try:
                    limit_count = int(str(self.config.get("limit_users_count", "10")).strip())
                    if limit_count > 0:
                        active_display_names = active_display_names[:limit_count]
                except ValueError:
                    pass

            display_names = active_display_names + left_display_names

            # Remove old labels not in display_names
            to_remove = []
            for name, lbl in self.labels.items():
                if name not in display_names:
                    self.users_container.removeWidget(lbl)
                    lbl.hide()
                    lbl.setParent(None)
                    lbl.deleteLater()
                    to_remove.append(name)

            for name in to_remove:
                del self.labels[name]

            # Rebuild/update labels for current channel
            for name in display_names:
                data = self.user_history[name]
                is_left = data["leave_time"] is not None
                is_external_user = data.get("external", False)
                is_self_user = data.get("is_self", False)
                is_new = history_enabled and not is_left and not is_external_user and not is_self_user and (current_time - data["join_time"] < history_duration)

                clean_name = clean_nickname(name, self.config)
                arrow_text = ""
                if is_left:
                    arrow_text = "🡇"
                elif is_new:
                    arrow_text = "🡅"

                talking = self.talking_now.get(name, False)
                last_talk = self.last_talk_time.get(name, 0)
                elapsed = current_time - last_talk

                if name not in self.labels:
                    lbl = UserRowWidget(self)
                    self.labels[name] = lbl
                else:
                    lbl = self.labels[name]
                lbl.setFont(overlay_font)
                lbl.setFixedHeight(row_height)

                row_icons = self.user_status_icons.get(name, []) if (show_discord_icons and not is_left) else []
                lbl.set_content(clean_name, arrow_text, row_icons, discord_icon_pos)
                lbl.setVisible(True)

                # Apply style
                if is_left:
                    lbl.setStyleSheet(f"color: {col_left}; background-color: transparent; border: none;")
                elif talking:
                    active_col = col_whisper if self.whisper_now.get(name, False) else col_talking
                    lbl.setStyleSheet(f"color: {active_col}; background-color: transparent; border: none;")
                elif fade_duration > 0 and last_talk > 0 and elapsed < fade_duration:
                    progress = elapsed / fade_duration
                    from_col = col_whisper if self.last_talk_was_whisper.get(name, False) else col_talking
                    col = interpolate_color(from_col, col_normal, progress)
                    lbl.setStyleSheet(f"color: {col}; background-color: transparent; border: none;")
                else:
                    lbl.setStyleSheet(f"color: {col_normal}; background-color: transparent; border: none;")

            # Start fade timer if any user is currently fading
            if fade_duration > 0:
                any_fading = any(
                    not self.talking_now.get(name, False) and (0 < self.last_talk_time.get(name, 0) and (current_time - self.last_talk_time.get(name, 0) < fade_duration))
                    for name in display_names
                    if self.user_history.get(name, {}).get("leave_time") is None
                )
                if any_fading and not self.fade_timer.isActive():
                    self.fade_timer.start(40)

        # Detach all widgets from users_container without deleting reused ones
        while self.users_container.count():
            self.users_container.takeAt(0)

        if not is_multi:
            self._clear_widget_map(self.channel_headers)
            self._clear_widget_map(self.extra_channel_labels)
            for name in display_names:
                lbl = self.labels[name]
                lbl.set_indent(0)
                self.users_container.addWidget(lbl)
        else:
            header_font, header_row_height, other_font, other_row_height, col_ch_cur, col_ch_other, col_other_users = (
                self._get_discord_multichannel_styles(font_family, font_size, cfg_line_height)
            )
            active_header_ids = set()
            active_extra_keys = set()
            for section_idx, sec in enumerate(sections):
                sec_cid = sec["id"]
                sec_name = sec["name"]
                is_cur = sec["is_current"]
                sec_members = sec["members"]
                active_header_ids.add(sec_cid)

                hdr = self.channel_headers.get(sec_cid)
                if hdr is None:
                    hdr = ChannelHeaderWidget(self)
                    self.channel_headers[sec_cid] = hdr

                top_margin = 6 if section_idx > 0 else 0
                if is_cur:
                    hdr_col = col_ch_cur
                    icon_col = col_talking
                elif sec_members:
                    hdr_col = col_ch_other
                    icon_col = col_ch_other
                else:
                    hdr_col = _dim_color_alpha(col_ch_other, 0.55)
                    icon_col = hdr_col

                hdr.setFont(header_font)
                hdr.set_content(sec_name, hdr_col, is_current=is_cur, top_margin=top_margin, icon_color=icon_col)
                hdr.setFixedHeight(header_row_height + top_margin + 2)
                hdr.setVisible(True)
                self.users_container.addWidget(hdr)

                if is_cur:
                    for name in display_names:
                        lbl = self.labels[name]
                        lbl.set_indent(10)
                        self.users_container.addWidget(lbl)
                else:
                    for m in sec_members:
                        m_key = (sec_cid, str(m.get("key") or m.get("clid") or m["name"]))
                        active_extra_keys.add(m_key)
                        lbl = self.extra_channel_labels.get(m_key)
                        if lbl is None:
                            lbl = UserRowWidget(self)
                            self.extra_channel_labels[m_key] = lbl
                        lbl.setFont(other_font)
                        lbl.setFixedHeight(other_row_height)
                        lbl.set_indent(10)
                        clean_name = clean_nickname(m["name"], self.config)
                        is_left = m.get("leave_time") is not None
                        is_new = (
                            history_enabled
                            and not is_left
                            and not m.get("is_self", False)
                            and m.get("join_time", 0) > 0
                            and (current_time - m["join_time"] < history_duration)
                        )
                        arrow_text = "🡇" if is_left else ("🡅" if is_new else "")
                        row_icons = list(m.get("status_icons", [])) if (show_discord_icons and not is_left) else []
                        lbl.set_content(clean_name, arrow_text, row_icons, discord_icon_pos)
                        row_col = col_left if is_left else col_other_users
                        lbl.setStyleSheet(f"color: {row_col}; background-color: transparent; border: none;")
                        lbl.setVisible(True)
                        self.users_container.addWidget(lbl)

            for cid_old in list(self.channel_headers.keys()):
                if cid_old not in active_header_ids:
                    w = self.channel_headers.pop(cid_old)
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()

            for k_old in list(self.extra_channel_labels.keys()):
                if k_old not in active_extra_keys:
                    w = self.extra_channel_labels.pop(k_old)
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()

        self._update_overlay_geometry()

    # Mouse events for dragging when in move mode
    def mousePressEvent(self, event):
        if self.move_mode and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self.drag_start_pos = event.globalPosition().toPoint()
            self.window_start_pos = self.pos()
            event.accept()

    def mouseMoveEvent(self, event):
        if self.move_mode and (event.buttons() & Qt.MouseButton.LeftButton):
            if hasattr(self, 'drag_start_pos') and hasattr(self, 'window_start_pos'):
                delta = event.globalPosition().toPoint() - self.drag_start_pos
                if delta.manhattanLength() > 0:
                    self._user_moved = True
                self.move(self.window_start_pos + delta)
            event.accept()

    def mouseReleaseEvent(self, event):
        if self.move_mode and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            if getattr(self, '_user_moved', False):
                if "overlay_ids" not in self.config:
                    self.config["overlay_ids"] = {}
                if self.overlay_id not in self.config["overlay_ids"]:
                    self.config["overlay_ids"][self.overlay_id] = {}
                    
                new_x, new_y = self._sanitize_position(self.pos().x(), self.pos().y(), self.width())
                if new_x != self.pos().x() or new_y != self.pos().y():
                    self.move(new_x, new_y)
                self.config["overlay_ids"][self.overlay_id]["pos_x"] = new_x
                self.config["overlay_ids"][self.overlay_id]["pos_y"] = new_y
                self.config["overlay_ids"][self.overlay_id]["pos_right"] = new_x + self.width()
                if hasattr(self, 'save_callback') and self.save_callback:
                    self.save_callback()
            event.accept()
