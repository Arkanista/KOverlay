import sys
import os
import tempfile
import ctypes
import traceback
import time

# Ensure application root directory is always on sys.path (critical for Python embeddable)
app_dir = os.path.dirname(os.path.abspath(__file__))
if app_dir not in sys.path:
    sys.path.insert(0, app_dir)

# Global exception hook to show GUI dialog and write log on unexpected crash
def handle_exception(exc_type, exc_value, exc_traceback):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    err_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
    try:
        log_dir = os.path.join(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()), "koverlay")
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, "crash.log")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"\n--- Crash at {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
            f.write(err_msg)
    except Exception:
        log_path = "crash.log"

    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(
                0,
                f"An error occurred while running KOverlay:\n\n{err_msg}\nDetails saved to:\n{log_path}",
                "KOverlay - Error",
                0x10
            )
        except Exception:
            pass
    print(err_msg, file=sys.stderr)

sys.excepthook = handle_exception

if sys.platform != "win32":
    try:
        # Set the process name to 'koverlay' for htop/ps/killall
        libc = ctypes.cdll.LoadLibrary('libc.so.6')
        libc.prctl(15, b'koverlay', 0, 0, 0)
    except Exception:
        pass

    # Force X11 backend (XWayland) to bypass strict Wayland limitations
    # on absolute window positioning and transparent click-through inputs.
    os.environ["QT_QPA_PLATFORM"] = "xcb"

def show_already_running_message():
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(
                0,
                "KOverlay is already running and active in the system tray (near the clock in the notification area).\n\nRight-click the KOverlay tray icon to open Settings.",
                "KOverlay",
                0x40  # MB_ICONINFORMATION
            )
        except Exception:
            pass
    print("KOverlay is already running. Exiting.")

def ensure_single_instance():
    global lock_file, shared_memory
    lock_file_path = os.path.join(tempfile.gettempdir(), 'koverlay.lock')
    lock_file = open(lock_file_path, 'w')
    try:
        from PyQt6.QtCore import QSharedMemory
        shared_memory = QSharedMemory("KOverlay_TS3_Instance")
        if shared_memory.attach():
            shared_memory.detach()
            
        if not shared_memory.create(1):
            show_already_running_message()
            sys.exit(0)

        if sys.platform != "win32":
            import fcntl
            fcntl.lockf(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            import msvcrt
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
    except (IOError, OSError):
        show_already_running_message()
        sys.exit(0)

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QTimer
import config
from settings_window import SettingsWindow
from ts3_client import TS3ClientThread
from overlay_window import OverlayWindow
from tray_icon import TrayIcon
from window_tracker import WindowTracker

class MainApp:
    def __init__(self):
        self.app = QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)

        # Apply system theme (Dark/Light on Windows, native on Linux)
        import theme_manager
        theme_manager.apply_app_theme(self.app)

        if sys.platform == "win32":
            self.theme_timer = QTimer(self.app)
            self.theme_timer.timeout.connect(self._check_system_theme)
            self.theme_timer.start(2500)

        self.hide_timer = QTimer()
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self._execute_hide)
        
        from PyQt6.QtGui import QIcon
        import os
        icon_path = os.path.join(os.path.dirname(__file__), "icon.png")
        self.app.setWindowIcon(QIcon(icon_path))
        
        # Load config
        self.first_run = not os.path.exists(config.CONFIG_FILE)
        self.cfg_path = os.path.join(os.path.dirname(__file__), "config.json")
        self.cfg = config.load_config()
        import i18n
        i18n.set_language(self.cfg.get("language", "en"))
        
        # Initialize TTS Manager early to start the worker thread
        from tts_manager import get_tts_manager
        get_tts_manager(self.cfg)
        
        # Migrate legacy config to overlay_ids dictionary
        if "overlay_ids" not in self.cfg:
            self.cfg["overlay_ids"] = {}
            primary_screen = self.app.primaryScreen()
            
            # Map existing monitors config if available
            if "monitors" in self.cfg:
                for i, screen in enumerate(self.app.screens(), start=1):
                    s_name = screen.name()
                    if s_name in self.cfg["monitors"]:
                        self.cfg["overlay_ids"][str(i)] = self.cfg["monitors"][s_name]
            else:
                # Default for primary - center on the primary screen
                if primary_screen:
                    geom = primary_screen.geometry()
                    default_x = geom.x() + (geom.width() - 200) // 2
                    default_y = geom.y() + (geom.height() - 100) // 2
                else:
                    default_x = 0
                    default_y = 0
                self.cfg["overlay_ids"]["1"] = {
                    "enabled": True,
                    "pos_x": self.cfg.get("pos_x", default_x),
                    "pos_y": self.cfg.get("pos_y", default_y)
                }
            config.save_config(self.cfg)
        
        # Setup UI for multiple overlays (all 4 overlays always created so they function in background)
        self.overlays = {}
        for index in range(1, 5):
            overlay_id = str(index)
            overlay = OverlayWindow(self.cfg, overlay_id, index)
            overlay.save_callback = self.save_config
            overlay.blink_finished.connect(self.on_blink_finished)
            self.overlays[overlay_id] = overlay
            if self.is_overlay_enabled(overlay_id):
                overlay.show()
            else:
                overlay.hide()

        self.last_clients = []
        self.last_cid = None
        self.discord_catalog = {}
        self.discord_channels_state = None
        self.discord_channels_dialog = None
        self.setup_wizard = None
        self.settings_dialog = None
        self._last_discord_menu_refresh = 0.0
        
        self.tray = TrayIcon(
            initial_mute=self.cfg.get("tts_muted", False),
            overlays_config=self.cfg.get("overlay_ids", {}),
            initial_platform=self.cfg.get("voice_backend", "ts3")
        )
        self.tray.show()

        # Show notification so user knows KOverlay is running in system tray
        self.tray.showMessage(
            i18n.tr("tray.startup_title", "KOverlay"),
            i18n.tr(
                "tray.startup_msg",
                "KOverlay is running in the system tray.\nIMPORTANT: KOverlay must remain running for the overlay to appear!\nRight-click tray icon to open Settings.",
            ),
            self.tray.MessageIcon.Information,
            5000
        )

        if self.first_run or not self.cfg.get("setup_completed", False):
            QTimer.singleShot(600, self._maybe_show_setup_wizard)

        # Connections
        self.tray.move_toggled.connect(self.on_move_toggled)
        self.tray.mute_toggled.connect(self.on_mute_toggled)
        self.tray.overlay_toggled.connect(self.on_tray_overlay_toggled)
        self.tray.platform_changed.connect(self.on_platform_changed)
        self.tray.discord_reauthorize_requested.connect(self.reauthorize_discord)
        self.tray.discord_channel_toggled.connect(self.on_discord_channel_toggled)
        self.tray.discord_manage_channels_requested.connect(self.show_discord_channels_dialog)
        self.tray.discord_refresh_channels_requested.connect(lambda: self.refresh_discord_channels(force=True))
        self.tray.discord_channels_menu_opened.connect(lambda: self.refresh_discord_channels(force=False))
        self.tray.settings_requested.connect(self.show_settings)
        self.tray.setup_wizard_requested.connect(self.show_setup_wizard)
        self.tray.quit_requested.connect(self.quit)
        
        # Screen changes connection to restore overlay positions after monitor sleep/wake or hotplug
        self.screen_sync_timer = QTimer(self.app)
        self.screen_sync_timer.setSingleShot(True)
        self.screen_sync_timer.timeout.connect(self.sanitize_all_overlay_positions)

        self.screen_sync_followup_timer = QTimer(self.app)
        self.screen_sync_followup_timer.setSingleShot(True)
        self.screen_sync_followup_timer.timeout.connect(self.sanitize_all_overlay_positions)

        self.screen_sync_late_timer = QTimer(self.app)
        self.screen_sync_late_timer.setSingleShot(True)
        self.screen_sync_late_timer.timeout.connect(self.sanitize_all_overlay_positions)

        for screen in self.app.screens():
            self._connect_screen_signals(screen)
        self.app.screenAdded.connect(self._on_screen_added)
        self.app.screenRemoved.connect(self._on_screen_configuration_changed)
        self.app.primaryScreenChanged.connect(self._on_screen_configuration_changed)
        
        # Voice Client Backend (TS3 or Mumble)
        self.voice_thread = None
        self.start_voice_backend()
        
        # Window Tracker (for kdotool/EVE focus)
        self.tracker = WindowTracker(
            target_keywords=self.cfg.get("target_keywords", ["EVE - ", "exefile.exe"]),
            polling_interval_ms=self.cfg.get("polling_interval_ms", 250)
        )
        self.tracker.active_window_changed.connect(self.on_active_window_changed)
        self.tracker.start()
        
        # Check if API key is missing (only for TS3 backend when setup wizard is already completed)
        if (
            not self.first_run
            and self.cfg.get("setup_completed", False)
            and self.cfg.get("voice_backend", "ts3") == "ts3"
            and not self.cfg.get("api_key")
        ):
            self.show_settings()
            
        # Start the blink effect requested by the user
        if not self.cfg.get("disable_blink", False):
            for overlay_id, overlay in self.overlays.items():
                if self.is_overlay_enabled(overlay_id):
                    overlay.start_blink()

    def is_overlay_enabled(self, overlay_id):
        return bool(self.cfg.get("overlay_ids", {}).get(str(overlay_id), {}).get("enabled", False))

    def on_clients_updated(self, clients, my_cid=None):
        self.last_clients = clients
        self.last_cid = my_cid

        from audio_ducking import get_voip_audio_monitor
        get_voip_audio_monitor(self.cfg).set_talking_users(clients)
        
        # Choose primary overlay for TTS: first enabled overlay, or "1" if all are hidden
        primary_id = "1"
        for idx in ("1", "2", "3", "4"):
            if self.is_overlay_enabled(idx) and idx in self.overlays:
                primary_id = idx
                break

        for overlay_id, overlay in self.overlays.items():
            overlay.is_primary = (overlay_id == primary_id)
            overlay.update_clients(clients, my_cid)

    def on_move_toggled(self, enabled):
        for overlay_id, overlay in self.overlays.items():
            if self.is_overlay_enabled(overlay_id):
                overlay.set_move_mode(enabled)
            else:
                overlay.set_move_mode(False)
                overlay.hide()
            
        # Force visibility sync after exiting move mode
        if not enabled and hasattr(self, 'tracker') and hasattr(self.tracker, 'last_state'):
            self.on_active_window_changed(self.tracker.last_state)

    def on_mute_toggled(self, is_muted):
        self.cfg["tts_muted"] = is_muted
        self.save_config()

    def on_tray_overlay_toggled(self, overlay_id, is_enabled):
        if overlay_id not in self.cfg["overlay_ids"]:
            self.cfg["overlay_ids"][overlay_id] = {}
        self.cfg["overlay_ids"][overlay_id]["enabled"] = is_enabled
        self.save_config()
        self.on_settings_changed()

    def on_platform_changed(self, platform):
        if self.cfg.get("voice_backend", "ts3") == platform:
            return
        self.cfg["voice_backend"] = platform
        self.save_config()
        self.tray.set_active_platform(platform)
        if hasattr(self, 'settings_dialog') and self.settings_dialog is not None:
            self.settings_dialog.set_active_platform(platform)
        if getattr(self, 'setup_wizard', None) is not None and hasattr(self.setup_wizard, 'set_active_platform'):
            self.setup_wizard.set_active_platform(platform)
        self.start_voice_backend()

    def on_blink_finished(self):
        self.on_active_window_changed(self.tracker.last_state)

    def save_config(self):
        config.save_config(self.cfg)

    def _check_system_theme(self):
        windows = []
        if hasattr(self, 'settings_dialog') and self.settings_dialog is not None:
            windows.append(self.settings_dialog)
            if getattr(self.settings_dialog, 'appearance_dialog', None) is not None:
                windows.append(self.settings_dialog.appearance_dialog)
        if getattr(self, 'setup_wizard', None) is not None:
            windows.append(self.setup_wizard)
        if hasattr(self, 'discord_channels_dialog') and self.discord_channels_dialog is not None:
            windows.append(self.discord_channels_dialog)
        import theme_manager
        theme_manager.check_and_update_theme(self.app, windows)

    def _maybe_show_setup_wizard(self):
        if getattr(self, 'settings_dialog', None) is not None or getattr(self, 'setup_wizard', None) is not None:
            return
        self.show_setup_wizard()

    def show_setup_wizard(self):
        if getattr(self, 'setup_wizard', None) is not None:
            self.setup_wizard.show()
            self.setup_wizard.raise_()
            self.setup_wizard.activateWindow()
            return

        if getattr(self, 'settings_dialog', None) is not None:
            try:
                self.settings_dialog.close()
            except Exception:
                pass
            self.settings_dialog = None

        for overlay_id, overlay in self.overlays.items():
            if self.is_overlay_enabled(overlay_id):
                overlay.set_move_mode(True)

        from setup_wizard import SetupWizard
        self.setup_wizard = SetupWizard(self.cfg)
        self.setup_wizard.config_changed.connect(self.on_settings_changed)
        self.setup_wizard.open_full_settings_requested.connect(self._on_wizard_open_full_settings)
        self.setup_wizard.reset_positions_requested.connect(self.reset_overlay_positions)
        self.setup_wizard.closed.connect(self._on_wizard_closed)
        self.setup_wizard.show()

        import theme_manager
        theme_manager.apply_window_theme(self.setup_wizard)

    def _on_wizard_open_full_settings(self):
        self.show_settings()

    def _on_wizard_closed(self):
        self.setup_wizard = None
        if getattr(self, 'settings_dialog', None) is not None:
            return
        for overlay_id, overlay in self.overlays.items():
            if getattr(overlay, 'move_mode', False):
                overlay.set_move_mode(False)
            if not self.is_overlay_enabled(overlay_id) and overlay.isVisible():
                overlay.hide()
        if hasattr(self, 'tracker') and hasattr(self.tracker, 'last_state'):
            self.on_active_window_changed(self.tracker.last_state)

    def show_settings(self):
        if hasattr(self, 'settings_dialog') and self.settings_dialog is not None:
            self.settings_dialog.activateWindow()
            return

        if getattr(self, 'setup_wizard', None) is not None and not getattr(self.setup_wizard, '_did_open_full_settings', False):
            try:
                self.setup_wizard.close()
            except Exception:
                pass
            self.setup_wizard = None

        for overlay_id, overlay in self.overlays.items():
            if self.is_overlay_enabled(overlay_id):
                overlay.set_move_mode(True)

        self.settings_dialog = SettingsWindow(self.cfg)
        self.settings_dialog.config_changed.connect(self.on_settings_changed)
        self.settings_dialog.finished.connect(self.on_settings_closed)
        self.settings_dialog.reset_positions_requested.connect(self.reset_overlay_positions)
        self.settings_dialog.discord_manage_channels_requested.connect(self.show_discord_channels_dialog)
        self.settings_dialog.setModal(False)
        self.settings_dialog.show()

        import theme_manager
        theme_manager.apply_window_theme(self.settings_dialog)

    def reset_overlay_positions(self):
        """
        Positions all 4 overlays side-by-side in the center of the primary monitor.
        """
        primary = self.app.primaryScreen() if hasattr(self, 'app') else QApplication.primaryScreen()
        if not primary and hasattr(self, 'app') and self.app.screens():
            primary = self.app.screens()[0]
        if not primary:
            return
            
        avail = primary.availableGeometry()
        gap = 24
        
        widths = []
        heights = []
        for idx in range(1, 5):
            o_id = str(idx)
            overlay = self.overlays.get(o_id)
            w = overlay.width() if (overlay and overlay.width() > 100) else self.cfg.get("fixed_width", 220)
            w = max(w, 200)
            h = overlay.height() if (overlay and overlay.height() > 50) else 120
            widths.append(w)
            heights.append(h)
            
        total_w = sum(widths) + gap * (len(widths) - 1)
        start_x = avail.x() + max(0, (avail.width() - total_w) // 2)
        max_h = max(heights)
        center_y = avail.y() + max(0, (avail.height() - max_h) // 2)
        
        if "overlay_ids" not in self.cfg:
            self.cfg["overlay_ids"] = {}
            
        curr_x = start_x
        for i, idx in enumerate(range(1, 5)):
            o_id = str(idx)
            w = widths[i]
            
            if o_id not in self.cfg["overlay_ids"]:
                self.cfg["overlay_ids"][o_id] = {}
                
            self.cfg["overlay_ids"][o_id]["pos_x"] = curr_x
            self.cfg["overlay_ids"][o_id]["pos_y"] = center_y
            
            overlay = self.overlays.get(o_id)
            actual_w = overlay.width() if (overlay and overlay.width() >= 50) else w
            self.cfg["overlay_ids"][o_id]["pos_right"] = curr_x + actual_w
            if overlay:
                overlay.move(curr_x, center_y)
                overlay._update_overlay_geometry()
                
            curr_x += w + gap
            
        self.save_config()

    def _connect_screen_signals(self, screen):
        if screen is None:
            return
        try:
            screen.geometryChanged.connect(self._on_screen_configuration_changed)
            screen.availableGeometryChanged.connect(self._on_screen_configuration_changed)
        except Exception:
            pass

    def _on_screen_added(self, screen):
        self._connect_screen_signals(screen)
        self._on_screen_configuration_changed()

    def _on_screen_configuration_changed(self, *_args):
        """
        Debounces screen hotplug/DPMS/resume events and triggers multi-stage overlay position
        restoration so positions are restored once all monitors finish waking up.
        """
        if hasattr(self, 'screen_sync_timer'):
            self.screen_sync_timer.start(500)
        if hasattr(self, 'screen_sync_followup_timer'):
            self.screen_sync_followup_timer.start(2000)
        if hasattr(self, 'screen_sync_late_timer'):
            self.screen_sync_late_timer.start(4000)

    def sanitize_all_overlay_positions(self):
        """
        Restores all overlays to their saved positions from config (or temporary fallback on
        primary monitor if the target monitor is currently disconnected) without overwriting config.
        """
        for overlay in self.overlays.values():
            overlay.apply_configured_position(force=True)

    def on_settings_changed(self):
        config.save_config(self.cfg)
        import i18n
        i18n.set_language(self.cfg.get("language", "en"))
        if hasattr(self, 'tray') and self.tray is not None:
            self.tray.retranslate_ui()
        self._sync_discord_tray_status()
        
        is_settings_open = (
            (hasattr(self, 'settings_dialog') and self.settings_dialog is not None)
            or (getattr(self, 'setup_wizard', None) is not None)
        )
        is_move_toggled = self.tray.move_action.isChecked()

        # Update overlay states based on checkboxes (never delete, only hide/show)
        for index in range(1, 5):
            overlay_id = str(index)
            is_enabled = self.is_overlay_enabled(overlay_id)
            
            # Keep tray icon in sync
            self.tray.update_overlay_state(overlay_id, is_enabled)

            # Keep settings dialog / wizard checkboxes in sync if open
            if hasattr(self, 'settings_dialog') and self.settings_dialog is not None and hasattr(self.settings_dialog, 'monitor_checkboxes'):
                cb = self.settings_dialog.monitor_checkboxes.get(overlay_id)
                if cb and cb.isChecked() != is_enabled:
                    cb.blockSignals(True)
                    cb.setChecked(is_enabled)
                    cb.blockSignals(False)
            if overlay_id == "1" and getattr(self, 'setup_wizard', None) is not None and hasattr(self.setup_wizard, 'overlay1_checkbox'):
                wcb = self.setup_wizard.overlay1_checkbox
                if wcb.isChecked() != is_enabled:
                    wcb.blockSignals(True)
                    wcb.setChecked(is_enabled)
                    wcb.blockSignals(False)
            
            overlay = self.overlays.get(overlay_id)
            if overlay is None:
                overlay = OverlayWindow(self.cfg, overlay_id, index)
                overlay.save_callback = self.save_config
                overlay.blink_finished.connect(self.on_blink_finished)
                self.overlays[overlay_id] = overlay
                if hasattr(self, 'last_clients') and self.last_clients:
                    overlay.update_clients(self.last_clients, getattr(self, 'last_cid', None))

            if is_enabled:
                overlay.set_move_mode(is_settings_open or is_move_toggled)
                overlay.update_clients()
            else:
                if getattr(overlay, 'move_mode', False):
                    overlay.set_move_mode(False)
                overlay.hide()
                
        # Update styling for all overlays
        for overlay in self.overlays.values():
            overlay.update_style()
        config.save_config(self.cfg)
            
        # Update WindowTracker keywords and polling interval
        new_keywords = self.cfg.get("target_keywords", ["EVE - ", "exefile.exe"])
        if self.tracker.target_keywords != new_keywords:
            self.tracker.target_keywords = new_keywords
            
        new_interval = self.cfg.get("polling_interval_ms", 250)
        if hasattr(self.tracker, 'polling_interval_ms') and self.tracker.polling_interval_ms != new_interval:
            self.tracker.polling_interval_ms = new_interval

        # Check if voice backend or its connection settings changed
        backend = self.cfg.get("voice_backend", "ts3")
        self.tray.set_active_platform(backend)
        need_restart = False
        if getattr(self, 'voice_backend', None) != backend:
            need_restart = True
        elif backend == "ts3" and getattr(self.voice_thread, 'api_key', None) != self.cfg.get("api_key", ""):
            need_restart = True
        elif backend == "mumble" and getattr(self.voice_thread, 'port', None) != self.cfg.get("mumble_port", 25640):
            need_restart = True
        elif backend == "discord" and getattr(self.voice_thread, 'access_token', None) != self.cfg.get("discord_access_token", ""):
            need_restart = True

        if need_restart:
            self.start_voice_backend()

        # Force visibility sync for overlays
        if hasattr(self, 'tracker') and hasattr(self.tracker, 'last_state'):
            self.on_active_window_changed(self.tracker.last_state)

    def _sync_discord_tray_status(self):
        from i18n import tr
        is_discord = self.cfg.get("voice_backend", "ts3") == "discord"
        has_token = bool(self.cfg.get("discord_access_token", ""))
        if hasattr(self, 'tray') and self.tray is not None:
            self.tray.set_discord_auth_status(has_token, is_discord)
            self._refresh_tray_discord_channels()
        warn_msg = tr("overlay.discord_reauth_banner", "Discord: Re-authorize!") if (is_discord and not has_token) else None
        for overlay in self.overlays.values():
            overlay.set_auth_warning(warn_msg)

    def _refresh_tray_discord_channels(self):
        if not hasattr(self, 'tray') or self.tray is None:
            return
        authorized = bool(self.cfg.get("discord_access_token", ""))
        cat = self.discord_catalog if isinstance(self.discord_catalog, dict) else {}
        if not cat.get("channel_meta") and self.cfg.get("discord_channel_names_cache"):
            cat = {
                "guilds": cat.get("guilds", []),
                "current_guild_id": cat.get("current_guild_id"),
                "last_guild_id": self.cfg.get("discord_last_guild_id", ""),
                "current_channel_id": cat.get("current_channel_id"),
                "channels_by_guild": cat.get("channels_by_guild", {}),
                "channel_meta": self.cfg.get("discord_channel_names_cache", {}),
            }
        self.tray.update_discord_channels(
            cat,
            self.cfg.get("discord_watched_channels", []),
            self.cfg.get("discord_channel_order", []),
            bool(self.cfg.get("discord_current_channel_first", True)),
            authorized=authorized,
        )

    def on_discord_catalog_updated(self, catalog: dict):
        self.discord_catalog = catalog if isinstance(catalog, dict) else {}
        dirty = False
        last_gid = self.discord_catalog.get("current_guild_id") or self.discord_catalog.get("last_guild_id") or ""
        if last_gid and self.cfg.get("discord_last_guild_id") != str(last_gid):
            self.cfg["discord_last_guild_id"] = str(last_gid)
            dirty = True

        cache = self.cfg.get("discord_channel_names_cache")
        if not isinstance(cache, dict):
            cache = {}
            self.cfg["discord_channel_names_cache"] = cache
            dirty = True

        for cid, meta in (self.discord_catalog.get("channel_meta") or {}).items():
            if not isinstance(meta, dict):
                continue
            cname = str(meta.get("name") or "").strip()
            gid = str(meta.get("guild_id") or "")
            if cname:
                prev = cache.get(str(cid))
                if not isinstance(prev, dict) or prev.get("name") != cname or prev.get("guild_id") != gid:
                    cache[str(cid)] = {"name": cname, "guild_id": gid}
                    dirty = True

        if dirty:
            self.save_config()

        self._refresh_tray_discord_channels()
        if getattr(self, 'discord_channels_dialog', None) is not None:
            self.discord_channels_dialog.update_catalog(self.discord_catalog, self.cfg)

    def on_discord_channels_state_updated(self, state: dict):
        self.discord_channels_state = state
        for overlay in self.overlays.values():
            overlay.update_discord_channels_state(state)
        if self.discord_catalog:
            self._refresh_tray_discord_channels()

    def on_discord_channel_toggled(self, cid: str, checked: bool):
        cid = str(cid).strip()
        if not cid:
            return
        watched = [str(x) for x in self.cfg.get("discord_watched_channels", []) if x is not None and str(x).strip()]
        order = [str(x) for x in self.cfg.get("discord_channel_order", []) if x is not None and str(x).strip()]
        if checked:
            if cid not in watched:
                watched.append(cid)
            if cid not in order:
                order.append(cid)
        else:
            watched = [x for x in watched if x != cid]

        self.cfg["discord_watched_channels"] = watched
        self.cfg["discord_channel_order"] = order
        self.save_config()

        if getattr(self, 'voice_backend', None) == "discord" and getattr(self, 'voice_thread', None) is not None:
            if hasattr(self.voice_thread, 'set_watched_channels'):
                self.voice_thread.set_watched_channels(watched)

        self._refresh_tray_discord_channels()
        for overlay in self.overlays.values():
            overlay.update_discord_channels_state(self.discord_channels_state)

    def refresh_discord_channels(self, force: bool = False):
        now = time.time()
        if not force and (now - getattr(self, '_last_discord_menu_refresh', 0.0) < 5.0):
            return
        self._last_discord_menu_refresh = now
        if getattr(self, 'voice_backend', None) == "discord" and getattr(self, 'voice_thread', None) is not None:
            if hasattr(self.voice_thread, 'request_refresh_all'):
                self.voice_thread.request_refresh_all()

    def on_discord_guild_selected(self, gid: str):
        if getattr(self, 'voice_backend', None) == "discord" and getattr(self, 'voice_thread', None) is not None:
            if hasattr(self.voice_thread, 'request_guild_channels'):
                self.voice_thread.request_guild_channels(gid)

    def show_discord_channels_dialog(self):
        if getattr(self, 'discord_channels_dialog', None) is not None:
            self.discord_channels_dialog.show()
            self.discord_channels_dialog.raise_()
            self.discord_channels_dialog.activateWindow()
            return

        from discord_channels_window import DiscordChannelsWindow
        self.discord_channels_dialog = DiscordChannelsWindow(self.discord_catalog, self.cfg)
        self.discord_channels_dialog.channels_config_saved.connect(self.on_discord_channels_config_saved)
        self.discord_channels_dialog.guild_selected.connect(self.on_discord_guild_selected)
        self.discord_channels_dialog.refresh_requested.connect(lambda: self.refresh_discord_channels(force=True))
        self.discord_channels_dialog.closed.connect(self._on_discord_channels_dialog_closed)
        self.discord_channels_dialog.show()

        import theme_manager
        theme_manager.apply_window_theme(self.discord_channels_dialog)

        if not (self.discord_catalog or {}).get("channels_by_guild"):
            self.refresh_discord_channels(force=True)

    def _on_discord_channels_dialog_closed(self):
        self.discord_channels_dialog = None

    def on_discord_channels_config_saved(self, data: dict):
        self.cfg["discord_watched_channels"] = list(data.get("watched_channels", []))
        self.cfg["discord_channel_order"] = list(data.get("channel_order", []))
        self.cfg["discord_current_channel_first"] = bool(data.get("current_channel_first", True))
        self.cfg["discord_show_empty_channels"] = bool(data.get("show_empty_channels", True))
        self.save_config()

        if getattr(self, 'voice_backend', None) == "discord" and getattr(self, 'voice_thread', None) is not None:
            if hasattr(self.voice_thread, 'set_watched_channels'):
                self.voice_thread.set_watched_channels(self.cfg["discord_watched_channels"])

        self._refresh_tray_discord_channels()
        for overlay in self.overlays.values():
            overlay.update_discord_channels_state(self.discord_channels_state)

    def _notify_discord_unauth(self, reason=None):
        from i18n import tr
        if hasattr(self, 'tray') and self.tray is not None:
            self.tray.showMessage(
                tr("discord.notify_title", "KOverlay — Discord"),
                reason or tr("discord.notify_unauth", "Discord authorization is missing or expired.\nUse Tray → Platform → Discord → Re-authorize."),
                self.tray.MessageIcon.Warning,
                8000,
            )

    def reauthorize_discord(self):
        from discord_client import DiscordAuthThread
        from i18n import tr

        # Stop active DiscordClientThread first so Discord IPC accepts a fresh AUTHORIZE prompt cleanly
        if getattr(self, 'voice_backend', None) == "discord" and getattr(self, 'voice_thread', None) is not None:
            try:
                self.voice_thread.stop()
                if self.voice_thread.isRunning():
                    self.voice_thread.wait(500)
            except Exception:
                pass
            self.voice_thread = None

        if hasattr(self, '_tray_auth_thread') and self._tray_auth_thread is not None and self._tray_auth_thread.isRunning():
            self._tray_auth_thread.cancel()
        if hasattr(self, 'tray') and self.tray is not None:
            self.tray.showMessage(
                tr("discord.notify_title", "KOverlay — Discord"),
                tr("discord.notify_waiting", "Waiting for authorization in Discord desktop app..."),
                self.tray.MessageIcon.Information,
                5000,
            )
        self._tray_auth_thread = DiscordAuthThread(
            client_id=self.cfg.get("discord_client_id", "207646673902501888"),
            parent=None,
        )
        self._tray_auth_thread.auth_success.connect(self._on_tray_discord_auth_success)
        self._tray_auth_thread.auth_failed.connect(self._on_tray_discord_auth_failed)
        self._tray_auth_thread.start()

    def _on_tray_discord_auth_success(self, token):
        self.cfg["discord_access_token"] = token
        self.save_config()
        self._sync_discord_tray_status()
        if hasattr(self, 'settings_dialog') and self.settings_dialog is not None:
            self.settings_dialog._update_discord_ui()
        if getattr(self, 'setup_wizard', None) is not None:
            self.setup_wizard._update_discord_ui()
        if self.cfg.get("voice_backend", "ts3") != "discord":
            self.cfg["voice_backend"] = "discord"
            self.save_config()
            self.tray.set_active_platform("discord")
            if hasattr(self, 'settings_dialog') and self.settings_dialog is not None:
                self.settings_dialog.set_active_platform("discord")
            if getattr(self, 'setup_wizard', None) is not None and hasattr(self.setup_wizard, 'set_active_platform'):
                self.setup_wizard.set_active_platform("discord")
        self.start_voice_backend()
        if hasattr(self, 'tray') and self.tray is not None:
            self.tray.showMessage(
                "KOverlay — Discord",
                "Discord authorized successfully!",
                self.tray.MessageIcon.Information,
                4000,
            )

    def _on_tray_discord_auth_failed(self, error_msg):
        print(f"[KOverlay] Discord re-auth failed: {error_msg}")
        self._sync_discord_tray_status()
        if self.cfg.get("voice_backend", "ts3") == "discord" and self.voice_thread is None:
            self.start_voice_backend()
        if hasattr(self, 'tray') and self.tray is not None:
            from i18n import tr
            self.tray.showMessage(
                tr("discord.notify_failed_title", "KOverlay — Discord Authorization Failed"),
                error_msg,
                self.tray.MessageIcon.Warning,
                6000,
            )

    def _on_discord_token_saved(self, token):
        prev_token = self.cfg.get("discord_access_token", "")
        self.cfg["discord_access_token"] = token
        self.save_config()
        self._sync_discord_tray_status()
        if hasattr(self, 'settings_dialog') and self.settings_dialog is not None:
            self.settings_dialog._update_discord_ui()
        if getattr(self, 'setup_wizard', None) is not None:
            self.setup_wizard._update_discord_ui()
        if not token and prev_token and self.cfg.get("voice_backend", "ts3") == "discord":
            self._notify_discord_unauth("Discord authorization expired or was revoked.")

    def start_voice_backend(self):
        if hasattr(self, 'voice_thread') and self.voice_thread is not None:
            try:
                self.voice_thread.stop()
                if self.voice_thread.isRunning():
                    self.voice_thread.wait(500)
            except Exception:
                pass
            self.voice_thread = None

        # Cleanly reset overlays and TTS queue when switching voice backend
        self.discord_catalog = {}
        self.discord_channels_state = None
        from tts_manager import get_tts_manager
        get_tts_manager().clear_queue()
        for overlay in self.overlays.values():
            overlay.reset_voice_state()

        backend = self.cfg.get("voice_backend", "ts3")
        self.voice_backend = backend
        self._sync_discord_tray_status()

        if backend == "discord":
            from discord_client import DiscordClientThread
            token = self.cfg.get("discord_access_token", "")
            if not token:
                self._notify_discord_unauth("Discord is not authorized.")
            self.voice_thread = DiscordClientThread(
                client_id=self.cfg.get("discord_client_id", "207646673902501888"),
                access_token=token,
                token_save_callback=self._on_discord_token_saved,
                watched_channels=self.cfg.get("discord_watched_channels", []),
                last_guild_id=self.cfg.get("discord_last_guild_id", ""),
            )
            self.voice_thread.channels_catalog_updated.connect(self.on_discord_catalog_updated)
            self.voice_thread.discord_channels_state_updated.connect(self.on_discord_channels_state_updated)
        elif backend == "mumble":
            from mumble_client import MumbleClientThread
            self.voice_thread = MumbleClientThread(port=self.cfg.get("mumble_port", 25640))
        else:
            from ts3_client import TS3ClientThread
            self.voice_thread = TS3ClientThread(self.cfg.get("api_key", ""))

        self.ts3_thread = self.voice_thread  # Backwards compatibility
        self.voice_thread.clients_updated.connect(self.on_clients_updated)
        self.voice_thread.error_occurred.connect(self.on_voice_error)
        self.voice_thread.start()
        
    def on_settings_closed(self):
        self.settings_dialog = None
        if getattr(self, 'setup_wizard', None) is not None:
            return
        for overlay_id, overlay in self.overlays.items():
            if getattr(overlay, 'move_mode', False):
                overlay.set_move_mode(False)
            if not self.is_overlay_enabled(overlay_id) and overlay.isVisible():
                overlay.hide()
            
        # Force visibility sync after settings close
        if hasattr(self, 'tracker') and hasattr(self.tracker, 'last_state'):
            self.on_active_window_changed(self.tracker.last_state)

    def on_active_window_changed(self, is_target_active):
        game_only = self.cfg.get("game_only", True)
        should_show = not game_only or is_target_active
        
        force_show = False
        if (
            (hasattr(self, 'settings_dialog') and self.settings_dialog is not None)
            or (getattr(self, 'setup_wizard', None) is not None)
        ):
            force_show = True
            
        for overlay_id, overlay in self.overlays.items():
            if self.is_overlay_enabled(overlay_id):
                if getattr(overlay, 'move_mode', False) or getattr(overlay, 'is_blinking', False):
                    force_show = True
            else:
                if overlay.isVisible():
                    overlay.hide()
                
        if force_show or should_show:
            self.hide_timer.stop()
            for overlay_id, overlay in self.overlays.items():
                if self.is_overlay_enabled(overlay_id):
                    if not overlay.isVisible():
                        overlay.show()
                else:
                    if overlay.isVisible():
                        overlay.hide()
        else:
            if self.cfg.get("hide_delay_enabled", False):
                if not self.hide_timer.isActive():
                    self.hide_timer.start(int(self.cfg.get("hide_delay_seconds", 5) * 1000))
            else:
                self._execute_hide()

    def _execute_hide(self):
        for overlay_id, overlay in self.overlays.items():
            if self.is_overlay_enabled(overlay_id):
                if getattr(overlay, 'move_mode', False) or getattr(overlay, 'is_blinking', False):
                    continue
                if (
                    (hasattr(self, 'settings_dialog') and self.settings_dialog is not None)
                    or (getattr(self, 'setup_wizard', None) is not None)
                ):
                    continue
            if overlay.isVisible():
                overlay.hide()
            
    def on_voice_error(self, err_msg):
        # Just print for now, maybe add tray notification later
        print(err_msg)

    def on_ts3_error(self, err_msg):
        self.on_voice_error(err_msg)

    def quit(self):
        if getattr(self, 'setup_wizard', None) is not None:
            try:
                self.setup_wizard.close()
            except Exception:
                pass
        if getattr(self, 'discord_channels_dialog', None) is not None:
            try:
                self.discord_channels_dialog.close()
            except Exception:
                pass
        if hasattr(self, 'tray') and self.tray is not None:
            try:
                self.tray.hide()
            except Exception:
                pass
        from tts_manager import get_tts_manager
        get_tts_manager().stop()
        from audio_ducking import get_voip_audio_monitor
        get_voip_audio_monitor().stop()
        if hasattr(self, 'voice_thread') and self.voice_thread:
            self.voice_thread.stop()
        self.tracker.stop()
        self.app.quit()

    def run(self):
        sys.exit(self.app.exec())

def run_test_wizard():
    """Launch SetupWizard standalone on a temporary copy of config without modifying local settings."""
    import copy
    from PyQt6.QtGui import QIcon
    import theme_manager
    import i18n
    from setup_wizard import SetupWizard

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)
    theme_manager.apply_app_theme(app)

    icon_path = os.path.join(os.path.dirname(__file__), "icon.png")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    test_cfg = copy.deepcopy(config.load_config())
    test_cfg["setup_completed"] = False
    if not isinstance(test_cfg.get("overlay_ids"), dict):
        test_cfg["overlay_ids"] = {}
    if not isinstance(test_cfg["overlay_ids"].get("1"), dict):
        test_cfg["overlay_ids"]["1"] = {"enabled": True, "pos_x": 100, "pos_y": 100}

    i18n.set_language(test_cfg.get("language", "en"))

    holder = {"settings": None}

    def _open_preview_settings():
        sw = SettingsWindow(test_cfg)
        sw.setWindowTitle(f"{sw.windowTitle()} [TEST]")
        sw.show()
        theme_manager.apply_window_theme(sw)
        holder["settings"] = sw

    wizard = SetupWizard(test_cfg, dry_run=True)
    wizard.open_full_settings_requested.connect(_open_preview_settings)
    wizard.show()
    theme_manager.apply_window_theme(wizard)

    exit_code = app.exec()
    print("[KOverlay TEST] Setup wizard closed — local config.json was not modified.")
    sys.exit(exit_code)


if __name__ == "__main__":
    import signal
    # This allows Ctrl+C in terminal to kill the Qt app gracefully without a core dump
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    if "--test-wizard" in sys.argv[1:]:
        try:
            run_test_wizard()
        except Exception:
            exc_type, exc_value, exc_tb = sys.exc_info()
            handle_exception(exc_type, exc_value, exc_tb)
            sys.exit(1)
    ensure_single_instance()
    try:
        app = MainApp()
        app.run()
    except Exception:
        exc_type, exc_value, exc_tb = sys.exc_info()
        handle_exception(exc_type, exc_value, exc_tb)
        sys.exit(1)
