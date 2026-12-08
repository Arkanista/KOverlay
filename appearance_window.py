import os
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QGroupBox,
    QLabel, QPushButton, QFontComboBox, QSpinBox, QAbstractSpinBox,
    QColorDialog
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QIcon
from i18n import tr


class OptionalSizeSpinBox(QSpinBox):
    """SpinBox where 0 represents 'Auto (<default>)', stepping cleanly from/to the computed default."""

    def __init__(self, get_default_fn, suffix=" pt", min_nonzero=6, max_val=72, parent=None):
        super().__init__(parent)
        self.get_default_fn = get_default_fn
        self.min_nonzero = max(1, int(min_nonzero))
        self.setRange(0, int(max_val))
        if suffix:
            self.setSuffix(suffix)
        self.editingFinished.connect(self._normalize_manual_input)

    def _normalize_manual_input(self):
        v = self.value()
        if 0 < v < self.min_nonzero:
            self.setValue(self.min_nonzero)

    def stepEnabled(self):
        flags = QAbstractSpinBox.StepEnabledFlag.StepNone
        if not self.isReadOnly():
            if self.value() < self.maximum():
                flags |= QAbstractSpinBox.StepEnabledFlag.StepUpEnabled
            if self.value() > 0 or self.get_default_fn() > self.min_nonzero:
                flags |= QAbstractSpinBox.StepEnabledFlag.StepDownEnabled
        return flags

    def stepBy(self, steps):
        auto_v = int(self.get_default_fn())
        if self.value() == 0:
            target = auto_v + (steps - 1) if steps > 0 else auto_v + steps
            self.setValue(max(self.min_nonzero, min(self.maximum(), target)))
        else:
            new_val = self.value() + steps
            if new_val < self.min_nonzero:
                new_val = 0
            self.setValue(min(self.maximum(), new_val))


class AppearanceWindow(QWidget):
    config_changed = pyqtSignal()
    closed = pyqtSignal()

    def __init__(self, config: dict, parent=None):
        super().__init__(None, Qt.WindowType.Window)
        self.config = config
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(580, 520)

        icon_path = os.path.join(os.path.dirname(__file__), "icon.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        if parent is not None:
            geo = parent.geometry()
            self.move(
                geo.x() + max(0, (geo.width() - 580) // 2),
                geo.y() + max(0, (geo.height() - 520) // 2),
            )

        self._init_color_values()

        import theme_manager
        theme_manager.apply_openjbl_theme(self)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(18, 16, 18, 16)
        main_layout.setSpacing(12)

        # Group 1: Font & Spacing
        self.font_group = QGroupBox()
        font_grid = QGridLayout(self.font_group)
        font_grid.setSpacing(8)

        self.font_label = QLabel()
        self.font_combo = QFontComboBox()
        self.font_combo.setCurrentFont(QFont(self.config.get("font_family", "Sans Serif")))
        self.font_combo.currentFontChanged.connect(self._on_main_font_changed)

        self.font_size_label = QLabel()
        self.font_size = QSpinBox()
        self.font_size.setRange(6, 72)
        self.font_size.setSuffix(" pt")
        self.font_size.setValue(int(self.config.get("font_size", 11) or 11))
        self.font_size.valueChanged.connect(self._on_main_font_changed)

        self.line_height_label = QLabel()
        self.line_height_spin = OptionalSizeSpinBox(
            self._get_default_line_height, suffix=" px", min_nonzero=1, max_val=150
        )
        self.line_height_spin.setValue(int(self.config.get("line_height", 0) or 0))
        self.line_height_spin.valueChanged.connect(self._on_change)

        self.line_height_auto_btn = QPushButton()
        self.line_height_auto_btn.setObjectName("ActionBtn")
        self.line_height_auto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.line_height_auto_btn.clicked.connect(lambda: self.line_height_spin.setValue(0))

        font_grid.addWidget(self.font_label, 0, 0)
        font_grid.addWidget(self.font_combo, 0, 1, 1, 3)
        font_grid.addWidget(self.font_size_label, 1, 0)
        font_grid.addWidget(self.font_size, 1, 1)
        font_grid.addWidget(self.line_height_label, 1, 2)
        lh_row = QHBoxLayout()
        lh_row.setContentsMargins(0, 0, 0, 0)
        lh_row.addWidget(self.line_height_spin)
        lh_row.addWidget(self.line_height_auto_btn)
        font_grid.addLayout(lh_row, 1, 3)

        main_layout.addWidget(self.font_group)

        # Group 2: General Colors
        self.colors_group = QGroupBox()
        colors_grid = QGridLayout(self.colors_group)
        colors_grid.setSpacing(8)

        self.color_btn = QPushButton()
        self.color_btn.clicked.connect(lambda: self._choose_color("bg_color", self.color_btn, "Select Background Color"))

        self.text_color_normal_btn = QPushButton()
        self.text_color_normal_btn.clicked.connect(lambda: self._choose_color("text_color_normal", self.text_color_normal_btn, "Select Text Color (Normal)"))

        self.text_color_talking_btn = QPushButton()
        self.text_color_talking_btn.clicked.connect(lambda: self._choose_color("text_color_talking", self.text_color_talking_btn, "Select Text Color (Talking)"))

        self.text_color_whisper_btn = QPushButton()
        self.text_color_whisper_btn.clicked.connect(lambda: self._choose_color("text_color_whisper", self.text_color_whisper_btn, "Select Text Color (Whisper)"))

        self.text_color_left_btn = QPushButton()
        self.text_color_left_btn.clicked.connect(lambda: self._choose_color("text_color_left", self.text_color_left_btn, "Select Text Color (Left)"))

        colors_grid.addWidget(self.color_btn, 0, 0)
        colors_grid.addWidget(self.text_color_normal_btn, 0, 1)
        colors_grid.addWidget(self.text_color_talking_btn, 1, 0)
        colors_grid.addWidget(self.text_color_whisper_btn, 1, 1)
        colors_grid.addWidget(self.text_color_left_btn, 2, 0)

        main_layout.addWidget(self.colors_group)

        # Group 3: Discord Multi-Channel Appearance
        self.discord_group = QGroupBox()
        discord_layout = QVBoxLayout(self.discord_group)
        discord_layout.setSpacing(8)

        # Sub-row 1: Channel Name (Header)
        self.ch_name_section_label = QLabel()
        font_hdr = self.ch_name_section_label.font()
        font_hdr.setBold(True)
        self.ch_name_section_label.setFont(font_hdr)
        discord_layout.addWidget(self.ch_name_section_label)

        ch_name_row = QHBoxLayout()
        self.ch_name_size_label = QLabel()
        ch_name_row.addWidget(self.ch_name_size_label)

        self.ch_name_font_size = OptionalSizeSpinBox(
            self._get_default_channel_name_size, suffix=" pt", min_nonzero=6, max_val=72
        )
        self.ch_name_font_size.setValue(int(self.config.get("discord_channel_name_font_size", 0) or 0))
        self.ch_name_font_size.valueChanged.connect(self._on_change)
        ch_name_row.addWidget(self.ch_name_font_size)

        self.ch_name_size_auto_btn = QPushButton()
        self.ch_name_size_auto_btn.setObjectName("ActionBtn")
        self.ch_name_size_auto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ch_name_size_auto_btn.clicked.connect(lambda: self.ch_name_font_size.setValue(0))
        ch_name_row.addWidget(self.ch_name_size_auto_btn)
        ch_name_row.addStretch()
        discord_layout.addLayout(ch_name_row)

        ch_name_colors_row = QHBoxLayout()
        self.ch_name_cur_color_btn = QPushButton()
        self.ch_name_cur_color_btn.clicked.connect(
            lambda: self._choose_color("discord_channel_name_color", self.ch_name_cur_color_btn, "Select Current Channel Name Color")
        )
        ch_name_colors_row.addWidget(self.ch_name_cur_color_btn)

        self.ch_name_other_color_btn = QPushButton()
        self.ch_name_other_color_btn.clicked.connect(
            lambda: self._choose_color("discord_other_channel_name_color", self.ch_name_other_color_btn, "Select Other Channel Name Color")
        )
        ch_name_colors_row.addWidget(self.ch_name_other_color_btn)
        discord_layout.addLayout(ch_name_colors_row)

        # Sub-row 2: Other Voice Channels (Users)
        self.other_ch_section_label = QLabel()
        self.other_ch_section_label.setFont(font_hdr)
        discord_layout.addWidget(self.other_ch_section_label)

        other_ch_row = QHBoxLayout()
        self.other_ch_size_label = QLabel()
        other_ch_row.addWidget(self.other_ch_size_label)

        self.other_ch_font_size = OptionalSizeSpinBox(
            self._get_default_other_channel_size, suffix=" pt", min_nonzero=6, max_val=72
        )
        self.other_ch_font_size.setValue(int(self.config.get("discord_other_channel_font_size", 0) or 0))
        self.other_ch_font_size.valueChanged.connect(self._on_change)
        other_ch_row.addWidget(self.other_ch_font_size)

        self.other_ch_size_auto_btn = QPushButton()
        self.other_ch_size_auto_btn.setObjectName("ActionBtn")
        self.other_ch_size_auto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.other_ch_size_auto_btn.clicked.connect(lambda: self.other_ch_font_size.setValue(0))
        other_ch_row.addWidget(self.other_ch_size_auto_btn)

        other_ch_row.addSpacing(12)
        self.other_ch_color_btn = QPushButton()
        self.other_ch_color_btn.clicked.connect(
            lambda: self._choose_color("discord_other_channel_text_color", self.other_ch_color_btn, "Select Other Channels Text Color")
        )
        other_ch_row.addWidget(self.other_ch_color_btn, 1)
        discord_layout.addLayout(other_ch_row)

        main_layout.addWidget(self.discord_group)
        main_layout.addStretch()

        # Close button
        bottom_row = QHBoxLayout()
        bottom_row.addStretch()
        self.close_btn = QPushButton()
        self.close_btn.setObjectName("PrimaryBtn")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.close)
        bottom_row.addWidget(self.close_btn)
        main_layout.addLayout(bottom_row)

        self._update_all_special_values()
        self._update_all_color_buttons()
        self.retranslate_ui()

    def _init_color_values(self):
        defaults = {
            "bg_color": "#000000",
            "text_color_normal": "#96ffffff",
            "text_color_talking": "#00ffcc",
            "text_color_whisper": "#ff9900",
            "text_color_left": "#808080",
            "discord_channel_name_color": "#ffffffff",
            "discord_other_channel_name_color": "#d8ffffff",
            "discord_other_channel_text_color": "#96ffffff",
        }
        self._colors = {}
        for k, dflt in defaults.items():
            v = str(self.config.get(k, dflt) or dflt)
            if v.startswith("rgba"):
                v = dflt
            self._colors[k] = v

    def showEvent(self, event):
        super().showEvent(event)
        try:
            import theme_manager
            theme_manager.apply_window_theme(self)
        except Exception:
            pass

    def closeEvent(self, event):
        self.closed.emit()
        super().closeEvent(event)

    def _get_default_line_height(self) -> int:
        font = self.font_combo.currentFont()
        font.setPointSize(self.font_size.value())
        font.setBold(True)
        fm = QFontMetrics(font)
        return max(fm.lineSpacing(), 12)

    def _get_default_channel_name_size(self) -> int:
        return max(8, self.font_size.value() - 1)

    def _get_default_other_channel_size(self) -> int:
        return self.font_size.value()

    def _update_all_special_values(self):
        auto_lbl = tr("appearance.auto_prefix", "Auto")
        self.line_height_spin.setSpecialValueText(f"{auto_lbl} ({self._get_default_line_height()} px)")
        self.ch_name_font_size.setSpecialValueText(f"{auto_lbl} ({self._get_default_channel_name_size()} pt)")
        self.other_ch_font_size.setSpecialValueText(f"{auto_lbl} ({self._get_default_other_channel_size()} pt)")

    def _apply_color_btn_style(self, btn: QPushButton, color_str: str):
        c = QColor(color_str)
        text_col = "white" if c.lightness() < 128 else "black"
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(
            f"background-color: {color_str}; color: {text_col}; "
            "border: 1px solid rgba(255, 255, 255, 0.24); "
            "border-radius: 10px; padding: 8px 12px; font-weight: 700;"
        )

    def _update_all_color_buttons(self):
        mapping = {
            "bg_color": self.color_btn,
            "text_color_normal": self.text_color_normal_btn,
            "text_color_talking": self.text_color_talking_btn,
            "text_color_whisper": self.text_color_whisper_btn,
            "text_color_left": self.text_color_left_btn,
            "discord_channel_name_color": self.ch_name_cur_color_btn,
            "discord_other_channel_name_color": self.ch_name_other_color_btn,
            "discord_other_channel_text_color": self.other_ch_color_btn,
        }
        for key, btn in mapping.items():
            self._apply_color_btn_style(btn, self._colors[key])

    def _choose_color(self, config_key: str, btn: QPushButton, title: str):
        color = QColorDialog.getColor(
            QColor(self._colors[config_key]),
            self,
            title,
            QColorDialog.ColorDialogOption.ShowAlphaChannel,
        )
        if color.isValid():
            val = color.name(QColor.NameFormat.HexArgb)
            self._colors[config_key] = val
            self._apply_color_btn_style(btn, val)
            self._on_change()

    def _on_main_font_changed(self, *_args):
        self._update_all_special_values()
        self._on_change()

    def _on_change(self, *_args):
        self.config["font_family"] = self.font_combo.currentFont().family()
        self.config["font_size"] = self.font_size.value()
        self.config["line_height"] = self.line_height_spin.value()
        for k, v in self._colors.items():
            self.config[k] = v
        self.config["discord_channel_name_font_size"] = self.ch_name_font_size.value()
        self.config["discord_other_channel_font_size"] = self.other_ch_font_size.value()
        self.config_changed.emit()

    def retranslate_ui(self):
        self.setWindowTitle(tr("appearance.title", "Fonts & Colors"))
        self.font_group.setTitle(tr("appearance.group_font", "Font & Spacing").upper().replace("&", "&&"))
        self.font_label.setText(tr("settings.font", "Font:"))
        self.font_size_label.setText(tr("settings.font_size", "Size:"))
        self.line_height_label.setText(tr("settings.line_height", "Line height:"))
        self.line_height_auto_btn.setText(tr("settings.line_height_auto", "Auto"))

        self.colors_group.setTitle(tr("appearance.group_colors", "General Colors").upper())
        self.color_btn.setText(tr("settings.color_bg", "Choose Background Color"))
        self.text_color_normal_btn.setText(tr("settings.color_normal", "Choose Text Color (Normal)"))
        self.text_color_talking_btn.setText(tr("settings.color_talking", "Choose Text Color (Talking)"))
        self.text_color_whisper_btn.setText(tr("settings.color_whisper", "Choose Text Color (Whisper)"))
        self.text_color_left_btn.setText(tr("settings.color_left", "Choose Text Color (Left)"))

        self.discord_group.setTitle(tr("appearance.group_discord", "Discord Multi-Channel Appearance").upper())
        self.ch_name_section_label.setText(tr("appearance.discord_channel_headers", "Channel Name (Header)"))
        self.ch_name_size_label.setText(tr("appearance.header_font_size", "Channel Name Size:"))
        self.ch_name_size_auto_btn.setText(tr("settings.line_height_auto", "Auto"))
        self.ch_name_cur_color_btn.setText(tr("appearance.color_cur_channel_name", "Current Channel Name Color"))
        self.ch_name_other_color_btn.setText(tr("appearance.color_other_channel_name", "Other Channel Name Color"))

        self.other_ch_section_label.setText(tr("appearance.discord_other_channels", "Other Voice Channels (Users)"))
        self.other_ch_size_label.setText(tr("appearance.other_font_size", "Other Channels Font Size:"))
        self.other_ch_size_auto_btn.setText(tr("settings.line_height_auto", "Auto"))
        self.other_ch_color_btn.setText(tr("appearance.color_other_channel_text", "Other Channels Text Color"))

        self.close_btn.setText(tr("settings.btn_close", "Close"))
        self._update_all_special_values()
