"""Guided step-by-step Setup Wizard for new KOverlay users."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

from PyQt6.QtCore import QRegularExpression, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QIcon, QPixmap, QRegularExpressionValidator
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import APP_VERSION
from i18n import get_available_languages, set_language, tr
from tts_manager import check_tts_status, get_tts_manager, prepare_tts_nickname

TTS_VOICES = [
    ("English (US, Female) - Aria", "en-US-AriaNeural"),
    ("English (US, Male) - Guy", "en-US-GuyNeural"),
    ("English (UK, Female) - Sonia", "en-GB-SoniaNeural"),
    ("English (UK, Male) - Ryan", "en-GB-RyanNeural"),
    ("Polish (Female) - Zofia", "pl-PL-ZofiaNeural"),
    ("Polish (Male) - Marek", "pl-PL-MarekNeural"),
    ("German (Female) - Katja", "de-DE-KatjaNeural"),
    ("German (Male) - Conrad", "de-DE-ConradNeural"),
    ("French (Female) - Denise", "fr-FR-DeniseNeural"),
    ("French (Male) - Henri", "fr-FR-HenriNeural"),
]

_LANG_DEFAULT_VOICE = {
    "pl": "pl-PL-ZofiaNeural",
    "de": "de-DE-KatjaNeural",
    "en": "en-US-AriaNeural",
}

_ACTIVE_INSTALL_THREADS: set = set()


class _EdgeTtsInstallThread(QThread):
    """Install edge-tts off the Qt GUI thread so the wizard stays responsive."""

    finished_install = pyqtSignal(bool)

    def run(self) -> None:
        success = False
        commands = [
            [sys.executable, "-m", "pip", "install", "edge-tts"],
            [sys.executable, "-m", "pip", "install", "--user", "edge-tts"],
            [sys.executable, "-m", "pip", "install", "--user", "--break-system-packages", "edge-tts"],
        ]
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        for cmd in commands:
            try:
                res = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=60,
                    creationflags=creation_flags,
                )
                if res.returncode == 0:
                    success = True
                    break
            except Exception:
                pass
        if not success and sys.platform != "win32":
            try:
                venv_dir = os.path.expanduser("~/.local/share/koverlay/venv")
                if not os.path.exists(os.path.join(venv_dir, "bin", "pip")):
                    subprocess.run([sys.executable, "-m", "venv", venv_dir], check=True, timeout=30)
                res = subprocess.run([os.path.join(venv_dir, "bin", "pip"), "install", "edge-tts"], timeout=60)
                if res.returncode == 0:
                    success = True
            except Exception:
                pass
        self.finished_install.emit(success)


def _safe_int(value, default: int, min_val: int | None = None, max_val: int | None = None) -> int:
    try:
        num = int(value)
    except (TypeError, ValueError):
        num = default
    if min_val is not None:
        num = max(min_val, num)
    if max_val is not None:
        num = min(max_val, num)
    return num


def _safe_float(value, default: float, min_val: float | None = None, max_val: float | None = None) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        num = default
    if min_val is not None:
        num = max(min_val, num)
    if max_val is not None:
        num = min(max_val, num)
    return num


def _safe_overlay_enabled(cfg: dict, overlay_id: str, default: bool = False) -> bool:
    overlays = cfg.get("overlay_ids")
    if not isinstance(overlays, dict):
        return default
    entry = overlays.get(overlay_id)
    if not isinstance(entry, dict):
        return default
    return bool(entry.get("enabled", default))


def _safe_keywords(cfg: dict) -> list[str]:
    raw = cfg.get("target_keywords")
    if isinstance(raw, list):
        return [str(k).strip() for k in raw if k is not None and str(k).strip()]
    if isinstance(raw, str):
        return [k.strip() for k in raw.split(",") if k.strip()]
    return ["EVE - ", "exefile.exe"]


class SetupWizard(QWidget):
    config_changed = pyqtSignal()
    open_full_settings_requested = pyqtSignal()
    reset_positions_requested = pyqtSignal()
    finished_wizard = pyqtSignal()
    closed = pyqtSignal()

    TOTAL_STEPS = 5

    def __init__(self, current_config: dict, parent=None, dry_run: bool = False):
        super().__init__(parent)
        self.config = current_config
        self._dry_run = bool(dry_run)
        self._is_closing = False
        self._suppress_emit = False
        self._did_open_full_settings = False
        self._auth_thread = None
        self._tts_install_thread = None
        self._current_step = 0

        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        if self._dry_run:
            self.setMinimumSize(700, 690)
            self.resize(780, 720)
        else:
            self.setMinimumSize(700, 640)
            self.resize(780, 680)

        icon_path = os.path.join(os.path.dirname(__file__), "icon.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        import theme_manager
        theme_manager.apply_openjbl_theme(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        # --- Pinned Header Bar ---
        self.header_bar = QFrame()
        self.header_bar.setObjectName("HeaderBar")
        self.header_bar.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        header_l = QHBoxLayout(self.header_bar)
        header_l.setContentsMargins(16, 12, 16, 12)
        header_l.setSpacing(12)

        if os.path.exists(icon_path):
            logo_lbl = QLabel()
            pix = QPixmap(icon_path).scaled(
                40,
                40,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            logo_lbl.setPixmap(pix)
            logo_lbl.setFixedSize(40, 40)
            header_l.addWidget(logo_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        self.header_title_label = QLabel("KOVERLAY")
        self.header_title_label.setObjectName("ProductTitle")
        self.header_sub_label = QLabel()
        self.header_sub_label.setObjectName("ProductSub")
        title_col.addWidget(self.header_title_label)
        title_col.addWidget(self.header_sub_label)
        header_l.addLayout(title_col, stretch=1)

        self.step_pill = QLabel()
        self.step_pill.setObjectName("StatusPill")
        self.step_pill.setProperty("state", "info")
        self.step_pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.step_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_l.addWidget(self.step_pill, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.language_combo = QComboBox()
        self.language_combo.setObjectName("LangSelector")
        self.language_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.language_combo.setMinimumContentsLength(10)
        self.language_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        for code, disp_name in get_available_languages().items():
            self.language_combo.addItem(f"{disp_name} ({code})", code)
        cur_lang = self.config.get("language", "en")
        l_idx = self.language_combo.findData(cur_lang)
        if l_idx >= 0:
            self.language_combo.setCurrentIndex(l_idx)
        self.language_combo.currentIndexChanged.connect(self._on_language_changed)
        header_l.addWidget(self.language_combo)

        root.addWidget(self.header_bar)

        # --- Slim Step Progress Bar ---
        progress_row = QHBoxLayout()
        progress_row.setContentsMargins(4, 0, 4, 0)
        progress_row.setSpacing(6)
        self._step_bars = []
        for _ in range(self.TOTAL_STEPS):
            seg = QFrame()
            seg.setFixedHeight(4)
            seg.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            progress_row.addWidget(seg)
            self._step_bars.append(seg)
        root.addLayout(progress_row)

        # --- Optional Dry-Run / Test Mode Banner ---
        if self._dry_run:
            self.dry_run_banner = QFrame()
            self.dry_run_banner.setObjectName("SubCard")
            self.dry_run_banner.setStyleSheet(
                "QFrame#SubCard { background-color: rgba(245, 158, 11, 0.14); border: 1px solid rgba(245, 158, 11, 0.50); border-radius: 12px; }"
            )
            dr_l = QHBoxLayout(self.dry_run_banner)
            dr_l.setContentsMargins(14, 8, 14, 8)
            self.dry_run_label = QLabel()
            self.dry_run_label.setWordWrap(True)
            self.dry_run_label.setStyleSheet("color: #FBBF24; font-size: 12px; font-weight: 600; background: transparent;")
            dr_l.addWidget(self.dry_run_label)
            root.addWidget(self.dry_run_banner)

        # --- Main Step Stack ---
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_step0_welcome())
        self.stack.addWidget(self._build_step1_platform())
        self.stack.addWidget(self._build_step2_overlay())
        self.stack.addWidget(self._build_step3_tts())
        self.stack.addWidget(self._build_step4_summary())
        root.addWidget(self.stack, stretch=1)

        # --- Pinned Footer Navigation ---
        footer = QHBoxLayout()
        footer.setContentsMargins(2, 0, 2, 0)
        footer.setSpacing(10)

        self.version_label = QLabel(f"KOverlay v{APP_VERSION}")
        self.version_label.setObjectName("VersionLabel")
        footer.addWidget(self.version_label)

        self.back_btn = QPushButton()
        self.back_btn.setObjectName("ActionBtn")
        self.back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_btn.clicked.connect(self._go_back)
        footer.addWidget(self.back_btn)

        footer.addStretch()

        self.open_settings_btn = QPushButton()
        self.open_settings_btn.setObjectName("ActionBtn")
        self.open_settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_settings_btn.clicked.connect(self._open_full_settings)
        footer.addWidget(self.open_settings_btn)

        self.next_btn = QPushButton()
        self.next_btn.setObjectName("PrimaryBtn")
        self.next_btn.setMinimumWidth(110)
        self.next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_btn.clicked.connect(self._go_next)
        footer.addWidget(self.next_btn)

        root.addLayout(footer)

        self.retranslate_ui()
        self._go_to_step(0)

    # ------------------------------------------------------------------
    # Page builders
    # ------------------------------------------------------------------

    def _make_card_page(self):
        card = QFrame()
        card.setObjectName("PanelCard")
        col = QVBoxLayout(card)
        col.setContentsMargins(22, 20, 22, 20)
        col.setSpacing(14)
        return card, col

    def _build_step0_welcome(self) -> QWidget:
        card, col = self._make_card_page()

        self.step0_badge = QLabel()
        self.step0_badge.setObjectName("SectionAccent")
        col.addWidget(self.step0_badge)

        self.step0_heading = QLabel()
        self.step0_heading.setStyleSheet("font-size: 22px; font-weight: 800; color: #F5F5F7;")
        self.step0_heading.setWordWrap(True)
        col.addWidget(self.step0_heading)

        self.step0_desc = QLabel()
        self.step0_desc.setObjectName("ProductSub")
        self.step0_desc.setStyleSheet("font-size: 13px; color: #B4B4C2;")
        self.step0_desc.setWordWrap(True)
        col.addWidget(self.step0_desc)

        col.addSpacing(4)

        # Choice 1: Start Setup Wizard
        wizard_choice_card = QFrame()
        wizard_choice_card.setObjectName("SubCard")
        wizard_choice_card.setStyleSheet(
            "QFrame#SubCard { background-color: #14233C; border: 1px solid #3B82F6; border-radius: 14px; }"
        )
        wc_l = QVBoxLayout(wizard_choice_card)
        wc_l.setContentsMargins(16, 14, 16, 14)
        wc_l.setSpacing(8)
        self.choice_wizard_desc = QLabel()
        self.choice_wizard_desc.setStyleSheet("font-size: 12px; color: #DBEAFE; background: transparent;")
        self.choice_wizard_desc.setWordWrap(True)
        wc_l.addWidget(self.choice_wizard_desc)
        wc_btn_row = QHBoxLayout()
        self.choice_wizard_btn = QPushButton()
        self.choice_wizard_btn.setObjectName("PrimaryBtn")
        self.choice_wizard_btn.setMinimumHeight(38)
        self.choice_wizard_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.choice_wizard_btn.clicked.connect(lambda: self._go_to_step(1))
        wc_btn_row.addWidget(self.choice_wizard_btn)
        wc_btn_row.addStretch()
        wc_l.addLayout(wc_btn_row)
        col.addWidget(wizard_choice_card)

        # Choice 2: Close Wizard & Open Full Settings
        settings_choice_card = QFrame()
        settings_choice_card.setObjectName("SubCard")
        sc_l = QVBoxLayout(settings_choice_card)
        sc_l.setContentsMargins(16, 14, 16, 14)
        sc_l.setSpacing(8)
        self.choice_settings_desc = QLabel()
        self.choice_settings_desc.setObjectName("MutedNote")
        self.choice_settings_desc.setStyleSheet("font-size: 12px; color: #9A9AA8; background: transparent;")
        self.choice_settings_desc.setWordWrap(True)
        sc_l.addWidget(self.choice_settings_desc)
        sc_btn_row = QHBoxLayout()
        self.choice_settings_btn = QPushButton()
        self.choice_settings_btn.setObjectName("ActionBtn")
        self.choice_settings_btn.setMinimumHeight(38)
        self.choice_settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.choice_settings_btn.clicked.connect(self._open_full_settings)
        sc_btn_row.addWidget(self.choice_settings_btn)
        sc_btn_row.addStretch()
        sc_l.addLayout(sc_btn_row)
        col.addWidget(settings_choice_card)

        col.addStretch()

        self.step0_lang_hint = QLabel()
        self.step0_lang_hint.setObjectName("DimNote")
        self.step0_lang_hint.setWordWrap(True)
        col.addWidget(self.step0_lang_hint)

        return card

    def _build_step1_platform(self) -> QWidget:
        card, col = self._make_card_page()

        self.step1_heading = QLabel()
        self.step1_heading.setStyleSheet("font-size: 18px; font-weight: 800; color: #F5F5F7;")
        col.addWidget(self.step1_heading)

        self.step1_desc = QLabel()
        self.step1_desc.setObjectName("ProductSub")
        self.step1_desc.setWordWrap(True)
        col.addWidget(self.step1_desc)

        radio_row = QHBoxLayout()
        radio_row.setSpacing(10)
        self.backend_ts3_radio = QRadioButton("TeamSpeak 3")
        self.backend_mumble_radio = QRadioButton("Mumble")
        self.backend_discord_radio = QRadioButton("Discord")
        for rb in (self.backend_ts3_radio, self.backend_mumble_radio, self.backend_discord_radio):
            rb.setCursor(Qt.CursorShape.PointingHandCursor)
            radio_row.addWidget(rb, 1)

        cur_backend = self.config.get("voice_backend", "ts3")
        if cur_backend == "discord":
            self.backend_discord_radio.setChecked(True)
        elif cur_backend == "mumble":
            self.backend_mumble_radio.setChecked(True)
        else:
            self.backend_ts3_radio.setChecked(True)

        self.backend_ts3_radio.toggled.connect(self._on_backend_toggled)
        self.backend_mumble_radio.toggled.connect(self._on_backend_toggled)
        self.backend_discord_radio.toggled.connect(self._on_backend_toggled)
        col.addLayout(radio_row)

        detail_card = QFrame()
        detail_card.setObjectName("SubCard")
        detail_l = QVBoxLayout(detail_card)
        detail_l.setContentsMargins(14, 14, 14, 14)
        detail_l.setSpacing(10)

        # TS3 details
        self.ts3_widget = QWidget()
        ts3_l = QVBoxLayout(self.ts3_widget)
        ts3_l.setContentsMargins(0, 0, 0, 0)
        ts3_l.setSpacing(8)
        self.ts3_hint_label = QLabel()
        self.ts3_hint_label.setObjectName("MutedNote")
        self.ts3_hint_label.setWordWrap(True)
        ts3_l.addWidget(self.ts3_hint_label)
        ts3_row = QHBoxLayout()
        ts3_row.setSpacing(10)
        self.ts3_key_label = QLabel()
        ts3_row.addWidget(self.ts3_key_label)
        self.api_key_input = QLineEdit()
        self.api_key_input.setText(self.config.get("api_key", ""))
        self.api_key_input.editingFinished.connect(self._apply_config)
        ts3_row.addWidget(self.api_key_input, 1)
        ts3_l.addLayout(ts3_row)
        detail_l.addWidget(self.ts3_widget)

        # Mumble details
        self.mumble_widget = QWidget()
        mumble_l = QVBoxLayout(self.mumble_widget)
        mumble_l.setContentsMargins(0, 0, 0, 0)
        mumble_l.setSpacing(8)
        self.mumble_hint_label = QLabel()
        self.mumble_hint_label.setObjectName("MutedNote")
        self.mumble_hint_label.setWordWrap(True)
        mumble_l.addWidget(self.mumble_hint_label)
        mumble_row = QHBoxLayout()
        mumble_row.setSpacing(10)
        self.mumble_port_label = QLabel()
        mumble_row.addWidget(self.mumble_port_label)
        self.mumble_port_spin = QSpinBox()
        self.mumble_port_spin.setRange(1024, 65535)
        self.mumble_port_spin.setValue(_safe_int(self.config.get("mumble_port", 25640), 25640, 1024, 65535))
        self.mumble_port_spin.valueChanged.connect(self._apply_config)
        mumble_row.addWidget(self.mumble_port_spin)
        mumble_row.addStretch()
        mumble_l.addLayout(mumble_row)
        mumble_btn_row = QHBoxLayout()
        self.mumble_install_btn = QPushButton()
        self.mumble_install_btn.setObjectName("ActionBtn")
        self.mumble_install_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mumble_install_btn.clicked.connect(self._install_mumble_plugin)
        mumble_btn_row.addWidget(self.mumble_install_btn)
        mumble_btn_row.addStretch()
        mumble_l.addLayout(mumble_btn_row)
        detail_l.addWidget(self.mumble_widget)

        # Discord details
        self.discord_widget = QWidget()
        discord_l = QVBoxLayout(self.discord_widget)
        discord_l.setContentsMargins(0, 0, 0, 0)
        discord_l.setSpacing(10)
        self.discord_hint_label = QLabel()
        self.discord_hint_label.setObjectName("MutedNote")
        self.discord_hint_label.setWordWrap(True)
        discord_l.addWidget(self.discord_hint_label)
        d_status_row = QHBoxLayout()
        self.discord_status_label = QLabel()
        self.discord_status_label.setObjectName("StatusPill")
        d_status_row.addWidget(self.discord_status_label)
        d_status_row.addStretch()
        discord_l.addLayout(d_status_row)
        d_btn_row = QHBoxLayout()
        d_btn_row.setSpacing(10)
        self.discord_auth_btn = QPushButton()
        self.discord_auth_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discord_auth_btn.clicked.connect(self._start_discord_authorization)
        d_btn_row.addWidget(self.discord_auth_btn)
        self.discord_reauth_btn = QPushButton()
        self.discord_reauth_btn.setObjectName("ActionBtn")
        self.discord_reauth_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discord_reauth_btn.clicked.connect(self._start_discord_authorization)
        d_btn_row.addWidget(self.discord_reauth_btn)
        d_btn_row.addStretch()
        discord_l.addLayout(d_btn_row)
        detail_l.addWidget(self.discord_widget)

        col.addWidget(detail_card)
        col.addStretch()

        self._sync_backend_widgets()
        return card

    def _build_step2_overlay(self) -> QWidget:
        card, col = self._make_card_page()

        self.step2_heading = QLabel()
        self.step2_heading.setStyleSheet("font-size: 18px; font-weight: 800; color: #F5F5F7;")
        col.addWidget(self.step2_heading)

        self.step2_desc = QLabel()
        self.step2_desc.setObjectName("ProductSub")
        self.step2_desc.setWordWrap(True)
        col.addWidget(self.step2_desc)

        vis_card = QFrame()
        vis_card.setObjectName("SubCard")
        vis_l = QVBoxLayout(vis_card)
        vis_l.setContentsMargins(14, 12, 14, 12)
        vis_l.setSpacing(10)

        self.game_only_checkbox = QCheckBox()
        self.game_only_checkbox.setChecked(bool(self.config.get("game_only", True)))
        self.game_only_checkbox.toggled.connect(self._on_game_only_toggled)
        vis_l.addWidget(self.game_only_checkbox)

        self.keywords_label = QLabel()
        vis_l.addWidget(self.keywords_label)

        self.keywords_input = QLineEdit()
        kws = _safe_keywords(self.config)
        self.keywords_input.setText(", ".join(kws))
        self.keywords_input.editingFinished.connect(self._apply_config)
        vis_l.addWidget(self.keywords_input)

        self.keywords_hint_label = QLabel()
        self.keywords_hint_label.setObjectName("DimNote")
        self.keywords_hint_label.setWordWrap(True)
        vis_l.addWidget(self.keywords_hint_label)
        col.addWidget(vis_card)

        look_card = QFrame()
        look_card.setObjectName("SubCard")
        look_l = QVBoxLayout(look_card)
        look_l.setContentsMargins(14, 12, 14, 12)
        look_l.setSpacing(10)

        ov_row = QHBoxLayout()
        ov1_enabled = _safe_overlay_enabled(self.config, "1", True)
        self.overlay1_checkbox = QCheckBox()
        self.overlay1_checkbox.setChecked(ov1_enabled)
        self.overlay1_checkbox.toggled.connect(self._apply_config)
        ov_row.addWidget(self.overlay1_checkbox)
        ov_row.addStretch()
        self.reset_positions_btn = QPushButton()
        self.reset_positions_btn.setObjectName("ActionBtn")
        self.reset_positions_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_positions_btn.clicked.connect(self._on_reset_positions_clicked)
        ov_row.addWidget(self.reset_positions_btn)
        look_l.addLayout(ov_row)

        op_row = QHBoxLayout()
        op_row.setSpacing(10)
        self.opacity_label = QLabel()
        op_row.addWidget(self.opacity_label)
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(int(round(_safe_float(self.config.get("opacity_normal", 0.0), 0.0, 0.0, 1.0) * 100)))
        self.opacity_val_label = QLabel(f"{self.opacity_slider.value()}%")
        self.opacity_val_label.setObjectName("ValueBadge")
        self.opacity_val_label.setMinimumWidth(42)
        self.opacity_val_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.opacity_slider.valueChanged.connect(lambda v: self.opacity_val_label.setText(f"{v}%"))
        self.opacity_slider.valueChanged.connect(self._apply_config)
        op_row.addWidget(self.opacity_slider, 1)
        op_row.addWidget(self.opacity_val_label)
        look_l.addLayout(op_row)

        self.header_checkbox = QCheckBox()
        self.header_checkbox.setChecked(bool(self.config.get("show_header", True)))
        self.header_checkbox.toggled.connect(self._apply_config)
        look_l.addWidget(self.header_checkbox)

        col.addWidget(look_card)

        self.step2_overlay_tip = QLabel()
        self.step2_overlay_tip.setObjectName("DimNote")
        self.step2_overlay_tip.setWordWrap(True)
        col.addWidget(self.step2_overlay_tip)

        col.addStretch()
        self._sync_game_only_widgets()
        return card

    def _build_step3_tts(self) -> QWidget:
        card, col = self._make_card_page()

        self.step3_heading = QLabel()
        self.step3_heading.setStyleSheet("font-size: 18px; font-weight: 800; color: #F5F5F7;")
        col.addWidget(self.step3_heading)

        self.step3_desc = QLabel()
        self.step3_desc.setObjectName("ProductSub")
        self.step3_desc.setWordWrap(True)
        col.addWidget(self.step3_desc)

        status_row = QHBoxLayout()
        status_row.setSpacing(10)
        self.tts_checkbox = QCheckBox()
        self.tts_checkbox.setChecked(bool(self.config.get("tts_enabled", False)))
        self.tts_checkbox.toggled.connect(self._on_tts_toggled)
        status_row.addWidget(self.tts_checkbox)
        status_row.addStretch()
        self.install_tts_btn = QPushButton()
        self.install_tts_btn.setObjectName("PrimaryBtn")
        self.install_tts_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.install_tts_btn.clicked.connect(self._on_install_edge_tts)
        self.install_tts_btn.setVisible(False)
        status_row.addWidget(self.install_tts_btn)
        col.addLayout(status_row)

        pill_row = QHBoxLayout()
        self.tts_status_label = QLabel()
        self.tts_status_label.setObjectName("StatusPill")
        self.tts_status_label.setWordWrap(False)
        self.tts_status_label.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        pill_row.addWidget(self.tts_status_label)
        pill_row.addStretch()
        col.addLayout(pill_row)

        self.tts_sub_card = QFrame()
        self.tts_sub_card.setObjectName("SubCard")
        tts_l = QVBoxLayout(self.tts_sub_card)
        tts_l.setContentsMargins(14, 12, 14, 12)
        tts_l.setSpacing(10)

        voice_row = QHBoxLayout()
        voice_row.setSpacing(10)
        self.tts_voice_label = QLabel()
        voice_row.addWidget(self.tts_voice_label)
        self.tts_voice_combo = QComboBox()
        self.tts_voice_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.tts_voice_combo.setMinimumContentsLength(18)
        for label, val in TTS_VOICES:
            self.tts_voice_combo.addItem(label, val)
        cur_voice = self.config.get("tts_voice")
        if cur_voice == "pl-PL-AgnieszkaNeural":
            cur_voice = "pl-PL-ZofiaNeural"
            if not self._dry_run:
                self.config["tts_voice"] = cur_voice
        if not cur_voice:
            cur_voice = _LANG_DEFAULT_VOICE.get(self.config.get("language", "en"), "en-US-AriaNeural")
        v_idx = self.tts_voice_combo.findData(cur_voice)
        if v_idx >= 0:
            self.tts_voice_combo.setCurrentIndex(v_idx)
        self.tts_voice_combo.currentIndexChanged.connect(self._apply_config)
        voice_row.addWidget(self.tts_voice_combo, 1)
        tts_l.addLayout(voice_row)

        vol_row = QHBoxLayout()
        vol_row.setSpacing(10)
        self.tts_vol_label = QLabel()
        vol_row.addWidget(self.tts_vol_label)
        self.tts_vol_slider = QSlider(Qt.Orientation.Horizontal)
        self.tts_vol_slider.setRange(0, 100)
        self.tts_vol_slider.setSingleStep(5)
        self.tts_vol_slider.setValue(_safe_int(self.config.get("tts_volume", 80), 80, 0, 100))
        self.tts_vol_val_label = QLabel(f"{self.tts_vol_slider.value()}%")
        self.tts_vol_val_label.setObjectName("ValueBadge")
        self.tts_vol_val_label.setMinimumWidth(42)
        self.tts_vol_val_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.tts_vol_slider.valueChanged.connect(lambda v: self.tts_vol_val_label.setText(f"{v}%"))
        self.tts_vol_slider.valueChanged.connect(self._apply_config)
        vol_row.addWidget(self.tts_vol_slider, 1)
        vol_row.addWidget(self.tts_vol_val_label)
        tts_l.addLayout(vol_row)

        ev_grid = QGridLayout()
        ev_grid.setSpacing(8)
        validator_re = QRegularExpression(r"^[\p{L}\p{N}.,!?¡¿ %'_-]{0,40}$")
        self.tts_join_checkbox = QCheckBox()
        self.tts_join_checkbox.setChecked(bool(self.config.get("tts_join_enabled", True)))
        self.tts_join_checkbox.toggled.connect(self._on_tts_event_toggled)
        self.tts_join_text = QLineEdit()
        self.tts_join_text.setMaxLength(40)
        self.tts_join_text.setMinimumHeight(34)
        self.tts_join_text.setValidator(QRegularExpressionValidator(validator_re))
        self.tts_join_text.setText(str(self.config.get("tts_join_text", "%NICK joined") or ""))
        self.tts_join_text.editingFinished.connect(self._apply_config)

        self.tts_leave_checkbox = QCheckBox()
        self.tts_leave_checkbox.setChecked(bool(self.config.get("tts_leave_enabled", False)))
        self.tts_leave_checkbox.toggled.connect(self._on_tts_event_toggled)
        self.tts_leave_text = QLineEdit()
        self.tts_leave_text.setMaxLength(40)
        self.tts_leave_text.setMinimumHeight(34)
        self.tts_leave_text.setValidator(QRegularExpressionValidator(validator_re))
        self.tts_leave_text.setText(str(self.config.get("tts_leave_text", "%NICK left") or ""))
        self.tts_leave_text.editingFinished.connect(self._apply_config)

        ev_grid.addWidget(self.tts_join_checkbox, 0, 0)
        ev_grid.addWidget(self.tts_join_text, 0, 1)
        ev_grid.addWidget(self.tts_leave_checkbox, 1, 0)
        ev_grid.addWidget(self.tts_leave_text, 1, 1)
        ev_grid.setColumnStretch(1, 1)
        tts_l.addLayout(ev_grid)

        test_row = QHBoxLayout()
        test_row.setSpacing(10)
        self.tts_test_nick = QLineEdit("Arkanis")
        self.tts_test_nick.setMaximumWidth(180)
        test_row.addWidget(self.tts_test_nick)
        self.tts_test_btn = QPushButton()
        self.tts_test_btn.setObjectName("PrimaryBtn")
        self.tts_test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tts_test_btn.setMinimumWidth(84)
        self.tts_test_btn.clicked.connect(self._test_voice)
        test_row.addWidget(self.tts_test_btn)
        test_row.addStretch()
        tts_l.addLayout(test_row)

        col.addWidget(self.tts_sub_card)

        self.step3_more_hint = QLabel()
        self.step3_more_hint.setObjectName("DimNote")
        self.step3_more_hint.setWordWrap(True)
        col.addWidget(self.step3_more_hint)

        col.addStretch()
        self._refresh_tts_status()
        return card

    def _build_step4_summary(self) -> QWidget:
        card, col = self._make_card_page()

        self.step4_heading = QLabel()
        self.step4_heading.setStyleSheet("font-size: 20px; font-weight: 800; color: #F5F5F7;")
        col.addWidget(self.step4_heading)

        self.step4_desc = QLabel()
        self.step4_desc.setObjectName("ProductSub")
        self.step4_desc.setWordWrap(True)
        col.addWidget(self.step4_desc)

        summary_card = QFrame()
        summary_card.setObjectName("SubCard")
        grid = QGridLayout(summary_card)
        grid.setContentsMargins(16, 14, 16, 14)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(10)

        self._sum_labels = {}
        self._sum_values = {}
        for row_idx, key in enumerate(("language", "platform", "visibility", "tts", "overlays")):
            lbl = QLabel()
            lbl.setObjectName("MutedNote")
            lbl.setStyleSheet("font-size: 12px; font-weight: 700; color: #9A9AA8;")
            val = QLabel()
            val.setWordWrap(True)
            val.setStyleSheet("font-size: 13px; font-weight: 600; color: #F5F5F7;")
            grid.addWidget(lbl, row_idx, 0)
            grid.addWidget(val, row_idx, 1)
            self._sum_labels[key] = lbl
            self._sum_values[key] = val
        grid.setColumnStretch(1, 1)
        col.addWidget(summary_card)

        reminder = QFrame()
        reminder.setObjectName("InfoBanner")
        rem_l = QHBoxLayout(reminder)
        rem_l.setContentsMargins(14, 10, 14, 10)
        self.summary_reminder_label = QLabel()
        self.summary_reminder_label.setWordWrap(True)
        self.summary_reminder_label.setStyleSheet("color: #F5F5F7; background: transparent; font-size: 12px;")
        rem_l.addWidget(self.summary_reminder_label)
        col.addWidget(reminder)

        col.addStretch()
        return card

    # ------------------------------------------------------------------
    # Navigation & state sync
    # ------------------------------------------------------------------

    def _go_to_step(self, step: int) -> None:
        step = max(0, min(self.TOTAL_STEPS - 1, step))
        self._current_step = step
        self.stack.setCurrentIndex(step)

        for i, seg in enumerate(self._step_bars):
            if i < step:
                color = "#22C55E"
            elif i == step:
                color = "#3B82F6"
            else:
                color = "#2C2C38"
            seg.setStyleSheet(f"background-color: {color}; border-radius: 2px;")

        self.step_pill.setText(
            tr("wizard.step_indicator", "Step {current} / {total}", current=step + 1, total=self.TOTAL_STEPS)
        )

        is_welcome = step == 0
        is_last = step == self.TOTAL_STEPS - 1

        self.version_label.setVisible(is_welcome)
        self.back_btn.setVisible(not is_welcome)
        self.open_settings_btn.setVisible(not is_welcome)
        self.next_btn.setVisible(not is_welcome)
        self.next_btn.setText(
            tr("wizard.btn_finish", "Finish") if is_last else tr("wizard.btn_next", "Next →")
        )

        if step == 3:
            self._refresh_tts_status()
        elif step == 4:
            self._update_summary()

    def _go_back(self) -> None:
        self._apply_config()
        self._go_to_step(self._current_step - 1)

    def _show_dry_run_notice(self) -> None:
        QMessageBox.information(
            self,
            tr("wizard.title", "KOverlay Setup Wizard"),
            tr(
                "wizard.dry_run_banner",
                "TEST MODE: Previewing the setup wizard with a temporary copy — your local settings will not be modified.",
            ),
        )

    def _go_next(self) -> None:
        self._apply_config(commit_tts_availability=True)
        if self._current_step >= self.TOTAL_STEPS - 1:
            if not self._dry_run:
                self.config["setup_completed"] = True
                self.config_changed.emit()
            self.finished_wizard.emit()
            self.close()
        else:
            self._go_to_step(self._current_step + 1)

    def _open_full_settings(self) -> None:
        if self._did_open_full_settings:
            return
        self._did_open_full_settings = True
        self._apply_config(commit_tts_availability=True)
        if not self._dry_run:
            self.config["setup_completed"] = True
            self.config_changed.emit()
        self.open_full_settings_requested.emit()
        self.close()

    def set_active_platform(self, platform: str) -> None:
        self.backend_ts3_radio.blockSignals(True)
        self.backend_mumble_radio.blockSignals(True)
        self.backend_discord_radio.blockSignals(True)
        if platform == "discord":
            self.backend_discord_radio.setChecked(True)
        elif platform == "mumble":
            self.backend_mumble_radio.setChecked(True)
        else:
            self.backend_ts3_radio.setChecked(True)
        self.backend_ts3_radio.blockSignals(False)
        self.backend_mumble_radio.blockSignals(False)
        self.backend_discord_radio.blockSignals(False)
        self._sync_backend_widgets()
        if self._current_step == 4:
            self._update_summary()

    def _sync_backend_widgets(self) -> None:
        self.ts3_widget.setVisible(self.backend_ts3_radio.isChecked())
        self.mumble_widget.setVisible(self.backend_mumble_radio.isChecked())
        self.discord_widget.setVisible(self.backend_discord_radio.isChecked())
        self._update_discord_ui()

    def _on_backend_toggled(self, checked: bool = True) -> None:
        if not checked:
            return
        self._sync_backend_widgets()
        self._apply_config()

    def _sync_game_only_widgets(self) -> None:
        game_only = self.game_only_checkbox.isChecked()
        self.keywords_label.setEnabled(game_only)
        self.keywords_input.setEnabled(game_only)
        self.keywords_hint_label.setEnabled(game_only)

    def _on_game_only_toggled(self, _checked: bool) -> None:
        self._sync_game_only_widgets()
        self._apply_config()

    def _on_tts_toggled(self, _checked: bool) -> None:
        self._sync_tts_children()
        self._apply_config()

    def _on_tts_event_toggled(self, _checked: bool) -> None:
        self._sync_tts_children()
        self._apply_config()

    def _sync_tts_children(self) -> None:
        tts_on = self.tts_checkbox.isEnabled() and self.tts_checkbox.isChecked()
        self.tts_sub_card.setEnabled(tts_on)
        self.tts_voice_combo.setEnabled(tts_on)
        self.tts_vol_slider.setEnabled(tts_on)
        self.tts_join_checkbox.setEnabled(tts_on)
        self.tts_join_text.setEnabled(tts_on and self.tts_join_checkbox.isChecked())
        self.tts_leave_checkbox.setEnabled(tts_on)
        self.tts_leave_text.setEnabled(tts_on and self.tts_leave_checkbox.isChecked())
        self.tts_test_nick.setEnabled(tts_on)
        self.tts_test_btn.setEnabled(tts_on)

    def _refresh_tts_status(self) -> None:
        status = check_tts_status(self.config.get("tts_audio_player", "auto"))
        if status["available"]:
            self.install_tts_btn.setVisible(False)
            self.tts_checkbox.setEnabled(True)
            self.tts_checkbox.setText(tr("settings.tts_enable", "Enable TTS voice announcements"))
            p_type = status.get("player_type") or "audio"
            is_rec = p_type in ("mpv", "ffplay", "win32_mci")
            rec_note = (
                tr("settings.tts_rec_badge", " ★ Recommended")
                if p_type in ("mpv", "ffplay")
                else (tr("settings.tts_fallback_badge", " (Fallback)") if sys.platform != "win32" else "")
            )
            self.tts_status_label.setText(
                tr("settings.tts_status_ready", "✓ Ready — Active engine: <b>{engine}</b>{rec}", engine=p_type, rec=rec_note)
            )
            self.tts_status_label.setProperty("state", "connected" if is_rec else "warn")
        else:
            self.tts_checkbox.blockSignals(True)
            self.tts_checkbox.setChecked(False)
            self.tts_checkbox.blockSignals(False)
            self.tts_checkbox.setEnabled(False)
            missing = []
            if not status["edge_tts"]:
                missing.append("edge-tts")
                self.install_tts_btn.setVisible(True)
                if self._tts_install_thread is not None and self._tts_install_thread.isRunning():
                    self.install_tts_btn.setEnabled(False)
                    self.install_tts_btn.setText(tr("wizard.tts_installing", "Installing..."))
                else:
                    self.install_tts_btn.setEnabled(True)
                    self.install_tts_btn.setText(tr("wizard.tts_install_btn", "Install edge-tts"))
            else:
                self.install_tts_btn.setVisible(False)
            if not status.get("player_type"):
                missing.append("audio player (mpv / pw-play / paplay / ffplay)")
            reason = f": {', '.join(missing)}" if missing else ""
            self.tts_checkbox.setText(
                tr("settings.tts_unavailable", "Enable TTS Announcements (Unavailable{reason})", reason=reason)
            )
            self.tts_status_label.setText(
                f"⚠ {', '.join(missing)}" if missing else "⚠ Unavailable"
            )
            self.tts_status_label.setProperty("state", "error")

        self.tts_status_label.style().unpolish(self.tts_status_label)
        self.tts_status_label.style().polish(self.tts_status_label)
        self._sync_tts_children()

    def _on_install_edge_tts(self) -> None:
        if self._dry_run:
            self._show_dry_run_notice()
            return
        if self._tts_install_thread is not None and self._tts_install_thread.isRunning():
            return
        self.install_tts_btn.setEnabled(False)
        self.install_tts_btn.setText(tr("wizard.tts_installing", "Installing..."))
        self._tts_install_thread = _EdgeTtsInstallThread(None)
        _ACTIVE_INSTALL_THREADS.add(self._tts_install_thread)
        self._tts_install_thread.finished_install.connect(self._on_edge_tts_install_done)
        self._tts_install_thread.finished.connect(
            lambda t=self._tts_install_thread: _ACTIVE_INSTALL_THREADS.discard(t)
        )
        self._tts_install_thread.finished.connect(self._tts_install_thread.deleteLater)
        self._tts_install_thread.start()

    def _on_edge_tts_install_done(self, _success: bool) -> None:
        from PyQt6 import sip

        self._tts_install_thread = None
        if self._is_closing or sip.isdeleted(self):
            return
        get_tts_manager(self.config).refresh_capabilities(self.config.get("tts_audio_player", "auto"))
        self._refresh_tts_status()
        if self.tts_checkbox.isEnabled():
            self.tts_checkbox.setChecked(True)
        else:
            self.install_tts_btn.setEnabled(True)
            self.install_tts_btn.setText(tr("wizard.tts_install_btn", "Install edge-tts"))

    def _update_discord_ui(self) -> None:
        if self._auth_thread is not None and self._auth_thread.isRunning():
            self.discord_status_label.setText(
                tr("settings.discord_status_waiting", "Discord: Waiting for authorization in Discord...")
            )
            self.discord_status_label.setProperty("state", "warn")
            self.discord_auth_btn.setVisible(True)
            self.discord_auth_btn.setEnabled(False)
            self.discord_auth_btn.setText(tr("settings.discord_btn_authorizing", "Authorizing... (Check Discord)"))
            self.discord_reauth_btn.setVisible(False)
            self.discord_reauth_btn.setEnabled(False)
            self.discord_status_label.style().unpolish(self.discord_status_label)
            self.discord_status_label.style().polish(self.discord_status_label)
            return

        token = self.config.get("discord_access_token", "")
        if token:
            self.discord_status_label.setText(tr("settings.discord_status_auth", "Discord: Authorized (Local IPC)"))
            self.discord_status_label.setProperty("state", "connected")
            self.discord_auth_btn.setVisible(False)
            self.discord_reauth_btn.setVisible(True)
            self.discord_reauth_btn.setEnabled(True)
        else:
            self.discord_status_label.setText(tr("settings.discord_status_unauth", "Discord: Not authorized"))
            self.discord_status_label.setProperty("state", "warn")
            self.discord_auth_btn.setVisible(True)
            self.discord_auth_btn.setObjectName("PrimaryBtn")
            self.discord_auth_btn.setText(tr("settings.discord_btn_auth", "Authorize Discord"))
            self.discord_auth_btn.setEnabled(True)
            self.discord_reauth_btn.setVisible(False)
            self.discord_auth_btn.style().unpolish(self.discord_auth_btn)
            self.discord_auth_btn.style().polish(self.discord_auth_btn)

        self.discord_status_label.style().unpolish(self.discord_status_label)
        self.discord_status_label.style().polish(self.discord_status_label)

    def _start_discord_authorization(self) -> None:
        if self._dry_run:
            self._show_dry_run_notice()
            return
        from discord_client import DiscordAuthThread

        self.discord_auth_btn.setEnabled(False)
        self.discord_reauth_btn.setEnabled(False)
        self.discord_auth_btn.setText(tr("settings.discord_btn_authorizing", "Authorizing... (Check Discord)"))
        self.discord_status_label.setText(
            tr("settings.discord_status_waiting", "Discord: Waiting for authorization in Discord...")
        )

        if self._auth_thread is not None and self._auth_thread.isRunning():
            self._auth_thread.cancel()

        self._auth_thread = DiscordAuthThread(
            client_id=self.config.get("discord_client_id", "207646673902501888"),
            parent=self,
        )
        self._auth_thread.auth_success.connect(self._on_discord_auth_success)
        self._auth_thread.auth_failed.connect(self._on_discord_auth_failed)
        self._auth_thread.start()

    def _on_discord_auth_success(self, token: str) -> None:
        from PyQt6 import sip

        if self._is_closing or sip.isdeleted(self):
            return
        self.config["discord_access_token"] = token
        self._update_discord_ui()
        self._apply_config()
        if self._current_step == 4:
            self._update_summary()
        QMessageBox.information(
            self,
            tr("settings.discord_dlg_auth_ok_title", "Discord Authorized"),
            tr("settings.discord_dlg_auth_ok_msg", "Discord authorization successful!<br>KOverlay is now connected to Discord."),
        )

    def _on_discord_auth_failed(self, error_msg: str) -> None:
        from PyQt6 import sip

        if self._is_closing or sip.isdeleted(self):
            return
        self._update_discord_ui()
        QMessageBox.warning(
            self,
            tr("settings.discord_dlg_auth_fail_title", "Discord Authorization Failed"),
            tr("settings.discord_dlg_auth_fail_msg", "Could not authorize Discord:<br><br>{error}", error=error_msg),
        )

    def _install_mumble_plugin(self) -> None:
        if self._dry_run:
            self._show_dry_run_notice()
            return
        if sys.platform == "win32":
            app_dir = os.path.dirname(os.path.abspath(__file__))
            candidate_paths = [
                os.path.join(app_dir, "mumble_plugin", "koverlay_mumble.dll"),
                os.path.join(app_dir, "koverlay_mumble.dll"),
            ]
            src_dll = next((p for p in candidate_paths if os.path.isfile(p)), None)
            target_dirs = [
                os.path.expandvars(r"%APPDATA%\Mumble\Mumble\Plugins"),
                os.path.expandvars(r"%APPDATA%\Mumble\Plugins"),
                os.path.expandvars(r"%LOCALAPPDATA%\Mumble\Mumble\Plugins"),
            ]
            if src_dll:
                copied_any = False
                last_err = None
                for target_dir in target_dirs:
                    try:
                        os.makedirs(target_dir, exist_ok=True)
                        shutil.copy2(src_dll, os.path.join(target_dir, "koverlay_mumble.dll"))
                        copied_any = True
                    except Exception as e:
                        last_err = e
                bundle_src = os.path.join(app_dir, "mumble_plugin", "koverlay_mumble.mumble_plugin")
                if os.path.isfile(bundle_src):
                    for target_dir in target_dirs:
                        try:
                            shutil.copy2(bundle_src, os.path.join(target_dir, "koverlay_mumble.mumble_plugin"))
                        except Exception:
                            pass
                if copied_any:
                    QMessageBox.information(
                        self,
                        tr("settings.mumble_dlg_ok_title", "Mumble Plugin Installed"),
                        tr(
                            "settings.mumble_dlg_ok_msg",
                            "KOverlay Mumble Plugin successfully built and installed!\n\n"
                            "Next step:\n"
                            "1. Open Mumble\n"
                            "2. Go to: Configure -> Settings -> Plugins\n"
                            "3. Ensure 'KOverlay Mumble Plugin' is enabled.",
                        ),
                    )
                else:
                    QMessageBox.critical(
                        self,
                        tr("settings.mumble_dlg_fail_title", "Installation Failed"),
                        tr("settings.mumble_dlg_fail_msg", "Failed to build/install plugin:\n\n{error}", error=last_err or ""),
                    )
            else:
                plugins_dir = target_dirs[0]
                reply = QMessageBox.information(
                    self,
                    tr("wizard.mumble_win_missing_title", "Mumble Plugin Setup (Windows)"),
                    tr(
                        "wizard.mumble_win_missing_msg",
                        "<b>koverlay_mumble.dll was not found in your KOverlay directory.</b><br><br>"
                        "Download it from <a href='https://github.com/Arkanista/KOverlay/releases/latest'>GitHub Releases</a> "
                        "and place it in:<br><code>{path}</code>",
                        path=plugins_dir,
                    ),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if reply == QMessageBox.StandardButton.Yes:
                    os.makedirs(plugins_dir, exist_ok=True)
                    QDesktopServices.openUrl(QUrl.fromLocalFile(plugins_dir))
            return

        plugin_script = os.path.join(os.path.dirname(__file__), "mumble_plugin", "build_and_install.sh")
        if not os.path.exists(plugin_script):
            QMessageBox.critical(
                self,
                tr("settings.dlg_error", "Error"),
                tr("settings.mumble_dlg_noscript", "Build script not found at:\n{path}", path=plugin_script),
            )
            return
        try:
            res = subprocess.run(["bash", plugin_script], capture_output=True, text=True)
            if res.returncode == 0:
                QMessageBox.information(
                    self,
                    tr("settings.mumble_dlg_ok_title", "Mumble Plugin Installed"),
                    tr(
                        "settings.mumble_dlg_ok_msg",
                        "KOverlay Mumble Plugin successfully built and installed!\n\n"
                        "Next step:\n"
                        "1. Open Mumble\n"
                        "2. Go to: Configure -> Settings -> Plugins\n"
                        "3. Ensure 'KOverlay Mumble Plugin' is enabled.",
                    ),
                )
            else:
                QMessageBox.critical(
                    self,
                    tr("settings.mumble_dlg_fail_title", "Installation Failed"),
                    tr("settings.mumble_dlg_fail_msg", "Failed to build/install plugin:\n\n{error}", error=res.stderr or res.stdout),
                )
        except Exception as e:
            QMessageBox.critical(
                self,
                tr("settings.dlg_error", "Error"),
                tr("settings.mumble_dlg_exec_err", "Failed to execute build script:\n{error}", error=e),
            )

    def _on_reset_positions_clicked(self) -> None:
        if self._dry_run:
            self._show_dry_run_notice()
            return
        self.reset_positions_requested.emit()
        self.reset_positions_btn.setText(tr("settings.positions_reset_done", "Positions Reset! ✓"))
        from PyQt6 import sip

        def _restore():
            if not self._is_closing and not sip.isdeleted(self.reset_positions_btn):
                self.reset_positions_btn.setText(tr("settings.reset_positions", "Reset overlay positions"))

        QTimer.singleShot(2000, _restore)

    def _test_voice(self) -> None:
        self._apply_config()
        test_name = self.tts_test_nick.text() or "Arkanis"
        spoken_name = prepare_tts_nickname(test_name, self.config)
        j_t = self.tts_join_text.text() or "%NICK joined"
        l_t = self.tts_leave_text.text() or "%NICK left"
        custom_text = f"{j_t.replace('%NICK', spoken_name)}. {l_t.replace('%NICK', spoken_name)}."
        tts_mgr = get_tts_manager(self.config)
        tts_mgr.clear_queue()
        tts_mgr.enqueue(
            text=custom_text,
            voice=self.tts_voice_combo.currentData(),
            volume=self.tts_vol_slider.value(),
            delay=0,
            rate=self.config.get("tts_rate", "+0%"),
        )

    def _apply_config(self, commit_tts_availability: bool = False) -> None:
        if self._suppress_emit:
            return
        lang = self.language_combo.currentData()
        if lang:
            self.config["language"] = lang

        if self.backend_discord_radio.isChecked():
            self.config["voice_backend"] = "discord"
        elif self.backend_mumble_radio.isChecked():
            self.config["voice_backend"] = "mumble"
        else:
            self.config["voice_backend"] = "ts3"

        self.config["api_key"] = self.api_key_input.text().strip()
        self.config["mumble_port"] = self.mumble_port_spin.value()
        self.config["game_only"] = self.game_only_checkbox.isChecked()
        self.config["target_keywords"] = [k.strip() for k in self.keywords_input.text().split(",") if k.strip()]
        overlays = self.config.get("overlay_ids")
        if not isinstance(overlays, dict):
            overlays = {}
            self.config["overlay_ids"] = overlays
        ov1 = overlays.get("1")
        if not isinstance(ov1, dict):
            ov1 = {}
            overlays["1"] = ov1
        ov1["enabled"] = self.overlay1_checkbox.isChecked()
        self.config["opacity_normal"] = self.opacity_slider.value() / 100.0
        self.config["show_header"] = self.header_checkbox.isChecked()

        if self.tts_checkbox.isEnabled():
            self.config["tts_enabled"] = self.tts_checkbox.isChecked()
        elif commit_tts_availability or self._current_step >= 3:
            self.config["tts_enabled"] = False
        self.config["tts_voice"] = self.tts_voice_combo.currentData()
        self.config["tts_volume"] = self.tts_vol_slider.value()
        self.config["tts_join_enabled"] = self.tts_join_checkbox.isChecked()
        self.config["tts_join_text"] = self.tts_join_text.text()
        self.config["tts_leave_enabled"] = self.tts_leave_checkbox.isChecked()
        self.config["tts_leave_text"] = self.tts_leave_text.text()

        self.config_changed.emit()

    def _update_summary(self) -> None:
        lang_code = self.config.get("language", "en")
        lang_name = get_available_languages().get(lang_code, lang_code)
        self._sum_values["language"].setText(f"{lang_name} ({lang_code})")

        backend = self.config.get("voice_backend", "ts3")
        if backend == "discord":
            st = (
                tr("wizard.summary_discord_ok", "Authorized")
                if self.config.get("discord_access_token")
                else tr("wizard.summary_discord_missing", "Not authorized yet")
            )
            self._sum_values["platform"].setText(f"{tr('settings.backend_discord', 'Discord')} — {st}")
        elif backend == "mumble":
            port = self.config.get("mumble_port", 25640)
            st = tr("wizard.summary_mumble_port", "IPC port {port}", port=port)
            self._sum_values["platform"].setText(f"{tr('settings.backend_mumble', 'Mumble')} — {st}")
        else:
            st = (
                tr("wizard.summary_ts3_key_ok", "API key set")
                if self.config.get("api_key")
                else tr("wizard.summary_ts3_key_missing", "API key missing")
            )
            self._sum_values["platform"].setText(f"{tr('settings.backend_ts3', 'TeamSpeak 3')} — {st}")

        if self.config.get("game_only", True):
            kws = ", ".join(_safe_keywords(self.config))
            vis_text = tr("wizard.summary_game_only", "Only when game is active")
            if kws:
                vis_text = f"{vis_text} ({kws})"
        else:
            vis_text = tr("wizard.summary_always_visible", "Always visible")
        self._sum_values["visibility"].setText(vis_text)

        if self.tts_checkbox.isEnabled() and self.config.get("tts_enabled", False):
            voice_lbl = self.tts_voice_combo.currentText()
            vol = _safe_int(self.config.get("tts_volume", 80), 80, 0, 100)
            self._sum_values["tts"].setText(
                tr("wizard.summary_tts_on", "Enabled ({voice}, {vol}%)", voice=voice_lbl, vol=vol)
            )
        else:
            self._sum_values["tts"].setText(tr("wizard.summary_tts_off", "Disabled"))

        enabled_ov = [
            oid for oid in ("1", "2", "3", "4")
            if _safe_overlay_enabled(self.config, oid, False)
        ]
        self._sum_values["overlays"].setText(", ".join(f"#{o}" for o in enabled_ov) if enabled_ov else "—")

    def _on_language_changed(self) -> None:
        lang = self.language_combo.currentData()
        if lang:
            set_language(lang)
            self.retranslate_ui()
            self._apply_config()

    def retranslate_ui(self) -> None:
        title_suffix = " [TEST]" if self._dry_run else ""
        self.setWindowTitle(f"{tr('wizard.title', 'KOverlay Setup Wizard')} — v{APP_VERSION}{title_suffix}")
        self.header_sub_label.setText(tr("wizard.header_sub", "Guided setup • v{version}", version=APP_VERSION))
        if self._dry_run and hasattr(self, "dry_run_label"):
            self.dry_run_label.setText(
                tr(
                    "wizard.dry_run_banner",
                    "TEST MODE: Previewing the setup wizard with a temporary copy — your local settings will not be modified.",
                )
            )
        self.step_pill.setText(
            tr(
                "wizard.step_indicator",
                "Step {current} / {total}",
                current=self._current_step + 1,
                total=self.TOTAL_STEPS,
            )
        )

        # Step 0
        self.step0_badge.setText(tr("wizard.step0_badge", "FIRST-TIME SETUP"))
        self.step0_heading.setText(tr("wizard.step0_heading", "Welcome to KOverlay!"))
        self.step0_desc.setText(
            tr(
                "wizard.step0_desc",
                "KOverlay displays who is speaking on top of your game and can announce joins and leaves using Text-to-Speech. Choose how you would like to configure it:",
            )
        )
        self.choice_wizard_btn.setText(tr("wizard.choice_wizard_title", "Setup Wizard").replace("&", "&&"))
        self.choice_wizard_desc.setText(
            tr(
                "wizard.choice_wizard_desc",
                "Recommended for new users. Walks you step-by-step through choosing your voice app, game window, and TTS notifications.",
            )
        )
        self.choice_settings_btn.setText(
            tr("wizard.choice_settings_title", "Close Wizard & Open Full Settings").replace("&", "&&")
        )
        self.choice_settings_desc.setText(
            tr(
                "wizard.choice_settings_desc",
                "Prefer configuring everything yourself? Skip the guided flow and jump straight into the full settings panel.",
            )
        )
        self.step0_lang_hint.setText(
            tr("wizard.step0_lang_hint", "Tip: You can change the interface language anytime in the top-right corner.")
        )

        # Step 1
        self.step1_heading.setText(tr("wizard.step1_heading", "Choose Your Voice Platform"))
        self.step1_desc.setText(
            tr(
                "wizard.step1_desc",
                "Select the voice chat app you want KOverlay to connect to and enter the required details.",
            )
        )
        self.backend_ts3_radio.setText(tr("settings.backend_ts3", "TeamSpeak 3"))
        self.backend_mumble_radio.setText(tr("settings.backend_mumble", "Mumble"))
        self.backend_discord_radio.setText(tr("settings.backend_discord", "Discord"))
        self.ts3_hint_label.setText(
            tr(
                "wizard.ts3_hint",
                "In TeamSpeak 3, enable the ClientQuery addon and copy your API key: <b>Tools → Options → Addons → ClientQuery → Settings</b>.",
            )
        )
        self.ts3_key_label.setText(tr("settings.ts3_api_key", "TS3 API Key:"))
        self.api_key_input.setPlaceholderText(tr("settings.ts3_api_placeholder", "Enter TS3 API Key here"))
        self.mumble_hint_label.setText(
            tr(
                "wizard.mumble_hint",
                "Install the KOverlay plugin into Mumble, then enable it under <b>Configure → Settings → Plugins</b>.",
            )
        )
        self.mumble_port_label.setText(tr("settings.mumble_port", "Mumble IPC Port:"))
        self.mumble_install_btn.setText(tr("settings.mumble_install_btn", "Install / Recompile Mumble Plugin"))
        self.discord_hint_label.setText(
            tr(
                "wizard.discord_hint",
                "Make sure the Discord desktop app is running. Clicking Authorize will show a confirmation prompt inside Discord.",
            )
        )
        self.discord_reauth_btn.setText(tr("settings.discord_btn_reauth", "Re-authorize"))
        self._update_discord_ui()

        # Step 2
        self.step2_heading.setText(tr("wizard.step2_heading", "Game Window & Overlay Visibility"))
        self.step2_desc.setText(
            tr(
                "wizard.step2_desc",
                "Decide when the overlay should be visible and customize its basic appearance. You can drag the highlighted overlay on screen to position it.",
            )
        )
        self.game_only_checkbox.setText(tr("settings.game_only", "Show ONLY when game is active"))
        self.keywords_label.setText(tr("settings.target_keywords", "Target Window Keywords (comma separated):"))
        self.keywords_input.setPlaceholderText("e.g. EVE - , exefile.exe")
        self.keywords_hint_label.setText(
            tr(
                "wizard.keywords_hint",
                "Use commas to separate multiple window titles or process names (for example: <code>EVE - , exefile.exe</code>).",
            )
        )
        self.overlay1_checkbox.setText(tr("settings.enable_overlay", "Enable Overlay {id}", id="1"))
        self.reset_positions_btn.setText(tr("settings.reset_positions", "Reset overlay positions"))
        self.opacity_label.setText(tr("settings.opacity_normal", "Background Opacity (Normal Mode):"))
        self.header_checkbox.setText(tr("settings.show_header", "Show Title Header (Logo + Text)"))
        self.step2_overlay_tip.setText(
            tr(
                "wizard.step2_overlay_tip",
                "Overlay 1 is enabled for basic use. You can enable up to 4 overlays later in the tray menu or Full Settings.",
            )
        )

        # Step 3
        self.step3_heading.setText(tr("wizard.step3_heading", "Voice Announcements (TTS)"))
        self.step3_desc.setText(
            tr(
                "wizard.step3_desc",
                "Optionally hear spoken announcements when someone joins or leaves your voice channel. You can skip this step if you prefer silent mode.",
            )
        )
        self.tts_voice_label.setText(tr("settings.tts_voice", "Voice:"))
        self.tts_vol_label.setText(tr("settings.tts_volume", "Volume:"))
        self.tts_join_checkbox.setText(tr("settings.tts_join", "Announce Join:"))
        self.tts_leave_checkbox.setText(tr("settings.tts_leave", "Announce Leave:"))
        self.tts_test_btn.setText(tr("settings.tts_test_btn", "Test"))
        self.step3_more_hint.setText(
            tr(
                "wizard.step3_more_hint",
                "Audio engine choice, live ducking, digit substitutions, and pronunciation aliases can be fine-tuned anytime in Full Settings.",
            )
        )
        self._refresh_tts_status()

        # Step 4
        self.step4_heading.setText(tr("wizard.step4_heading", "You're All Set!"))
        self.step4_desc.setText(
            tr(
                "wizard.step4_desc",
                "Here is a summary of your configuration. Click <b>Finish</b> to start using KOverlay, or open Full Settings for advanced customization.",
            )
        )
        self._sum_labels["language"].setText(tr("wizard.summary_language", "Language:"))
        self._sum_labels["platform"].setText(tr("wizard.summary_platform", "Voice Platform:"))
        self._sum_labels["visibility"].setText(tr("wizard.summary_visibility", "Visibility:"))
        self._sum_labels["tts"].setText(tr("wizard.summary_tts", "Text-to-Speech:"))
        self._sum_labels["overlays"].setText(tr("wizard.summary_overlays", "Active Overlays:"))
        self.summary_reminder_label.setText(
            tr(
                "wizard.summary_tray_reminder",
                "ℹ️ <b>Remember:</b> KOverlay stays running in the system tray (near the clock). Right-click the tray icon anytime to move overlays, mute TTS, re-run this wizard, or open Full Settings.",
            )
        )
        self._update_summary()

        # Footer
        self.back_btn.setText(tr("wizard.btn_back", "← Back"))
        self.open_settings_btn.setText(tr("wizard.btn_open_settings", "Open Full Settings"))
        self.next_btn.setText(
            tr("wizard.btn_finish", "Finish")
            if self._current_step == self.TOTAL_STEPS - 1
            else tr("wizard.btn_next", "Next →")
        )

    def showEvent(self, event) -> None:
        super().showEvent(event)
        try:
            import theme_manager
            theme_manager.apply_window_theme(self)
        except Exception:
            pass

    def closeEvent(self, event) -> None:
        self._is_closing = True
        if self._auth_thread is not None and self._auth_thread.isRunning():
            self._auth_thread.cancel()
        if not self._dry_run and not self.config.get("setup_completed", False):
            self.config["setup_completed"] = True
            if not self._suppress_emit:
                self.config_changed.emit()
        self.closed.emit()
        super().closeEvent(event)
