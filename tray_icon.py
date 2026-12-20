import os
import re
import shutil
import subprocess
import sys
from PyQt6.QtWidgets import QSystemTrayIcon, QMenu, QApplication
from PyQt6.QtGui import QIcon, QCursor
from PyQt6.QtCore import pyqtSignal, pyqtSlot, pyqtProperty, QObject, QPoint, Qt, pyqtClassInfo, QMetaType
from config import APP_VERSION
from i18n import tr

try:
    from PyQt6.QtDBus import (
        QDBusAbstractAdaptor,
        QDBusArgument,
        QDBusConnection,
        QDBusInterface,
        QDBusMessage,
        QDBusObjectPath,
        QDBusServiceWatcher,
        QDBusVariant,
    )
    _HAS_QTDBUS = True
except Exception:
    _HAS_QTDBUS = False


class StayOpenMenu(QMenu):
    """QMenu subclass that keeps the menu open when toggling checkable leaf actions."""

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            action = self.activeAction()
            if (
                action is not None
                and action.isEnabled()
                and action.isCheckable()
                and action.menu() is None
                and self.actionGeometry(action).contains(event.position().toPoint())
            ):
                action.trigger()
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            action = self.activeAction()
            if (
                action is not None
                and action.isEnabled()
                and action.isCheckable()
                and action.menu() is None
            ):
                action.trigger()
                event.accept()
                return
        super().keyPressEvent(event)


if _HAS_QTDBUS:
    @pyqtClassInfo("D-Bus Interface", "org.kde.StatusNotifierItem")
    class _KDEStatusNotifierAdaptor(QDBusAbstractAdaptor):
        """Minimal KDE StatusNotifierItem D-Bus adaptor with Menu=/NO_DBUSMENU so Qt renders StayOpenMenu directly."""

        NewTitle = pyqtSignal()
        NewIcon = pyqtSignal()
        NewToolTip = pyqtSignal()
        NewStatus = pyqtSignal(str)

        def __init__(self, parent_obj: QObject, tray, icon_name: str, icon_theme_path: str, title: str):
            super().__init__(parent_obj)
            self.setAutoRelaySignals(False)
            self._tray = tray
            self._icon_name = icon_name
            self._icon_theme_path = icon_theme_path
            self._title = title

        def set_title(self, title: str):
            if title != self._title:
                self._title = title
                self.NewTitle.emit()
                self.NewToolTip.emit()

        @pyqtProperty(str)
        def Category(self) -> str:
            return "ApplicationStatus"

        @pyqtProperty(str)
        def Id(self) -> str:
            return "koverlay"

        @pyqtProperty(str)
        def Title(self) -> str:
            return self._title

        @pyqtProperty(str)
        def Status(self) -> str:
            return "Active"

        @pyqtProperty(int)
        def WindowId(self) -> int:
            return 0

        @pyqtProperty(bool)
        def ItemIsMenu(self) -> bool:
            return False

        @pyqtProperty(QDBusObjectPath)
        def Menu(self) -> QDBusObjectPath:
            return QDBusObjectPath("/NO_DBUSMENU")

        @pyqtProperty(str)
        def IconName(self) -> str:
            return self._icon_name

        @pyqtProperty(str)
        def IconThemePath(self) -> str:
            return self._icon_theme_path

        @pyqtSlot(int, int)
        def ContextMenu(self, x: int, y: int):
            self._tray._show_menu_at(x, y)

        @pyqtSlot(int, int)
        def Activate(self, x: int, y: int):
            self._tray._show_menu_at(x, y)

        @pyqtSlot(int, int)
        def SecondaryActivate(self, x: int, y: int):
            pass

        @pyqtSlot(int, str)
        def Scroll(self, delta: int, orientation: str):
            pass

        @pyqtSlot(str)
        def ProvideXdgActivationToken(self, token: str):
            pass

    @pyqtClassInfo("D-Bus Interface", "org.freedesktop.DBus.Properties")
    class _KDEStatusNotifierPropsAdaptor(QDBusAbstractAdaptor):
        """Exports org.kde.StatusNotifierItem properties including the (sa(iiay)ss) ToolTip struct."""

        def __init__(self, parent_obj: QObject, sni_adaptor: _KDEStatusNotifierAdaptor, img_metatype: QMetaType):
            super().__init__(parent_obj)
            self._sni = sni_adaptor
            self._img_mt = img_metatype

        def _make_tooltip(self, raw_text: str):
            parts = str(raw_text or "").split(" \u2014 ", 1)
            tt_title = parts[0]
            tt_sub = parts[1] if len(parts) > 1 else ""
            arg = QDBusArgument()
            arg.beginStructure()
            arg.add("")
            arg.beginArray(self._img_mt)
            arg.endArray()
            arg.add(tt_title)
            arg.add(tt_sub)
            arg.endStructure()
            return arg

        def _all_props(self) -> dict:
            props = {
                "Category": "ApplicationStatus",
                "Id": "koverlay",
                "Title": self._sni._title,
                "Status": "Active",
                "WindowId": 0,
                "ItemIsMenu": False,
                "Menu": QDBusObjectPath("/NO_DBUSMENU"),
                "IconName": self._sni._icon_name,
                "IconThemePath": self._sni._icon_theme_path,
            }
            if self._img_mt is not None and self._img_mt.isValid():
                props["ToolTip"] = self._make_tooltip(self._sni._title)
            return props

        @pyqtSlot(str, result="QVariantMap")
        def GetAll(self, _interface_name: str):
            return self._all_props()

        @pyqtSlot(str, str, result=QDBusVariant)
        def Get(self, _interface_name: str, property_name: str):
            return QDBusVariant(self._all_props().get(property_name, ""))


class TrayIcon(QSystemTrayIcon):
    move_toggled = pyqtSignal(bool)
    mute_toggled = pyqtSignal(bool)
    overlay_toggled = pyqtSignal(str, bool)
    platform_changed = pyqtSignal(str)
    discord_reauthorize_requested = pyqtSignal()
    discord_channel_toggled = pyqtSignal(str, bool)
    discord_manage_channels_requested = pyqtSignal()
    discord_refresh_channels_requested = pyqtSignal()
    discord_channels_menu_opened = pyqtSignal()
    settings_requested = pyqtSignal()
    setup_wizard_requested = pyqtSignal()
    quit_requested = pyqtSignal()

    def __init__(self, parent=None, initial_mute=False, overlays_config=None, initial_platform="ts3"):
        super().__init__(parent)

        app_dir = os.path.dirname(os.path.abspath(__file__))
        icon_path = os.path.join(app_dir, "icon.png")
        self._icon_path = icon_path
        self.setIcon(QIcon(icon_path))
        self._tooltip_text = f"KOverlay v{APP_VERSION}"
        super().setToolTip(self._tooltip_text)

        # Create stay-open root menu and stay-open submenus
        self.menu = StayOpenMenu()

        self.move_action = self.menu.addAction(tr("tray.move_overlays", "Move Overlays"))
        self.move_action.setCheckable(True)
        self.move_action.toggled.connect(self.move_toggled.emit)

        self.mute_action = self.menu.addAction(tr("tray.mute_tts", "Mute TTS Voice"))
        self.mute_action.setCheckable(True)
        self.mute_action.setChecked(initial_mute)
        self.mute_action.toggled.connect(self.mute_toggled.emit)

        self.menu.addSeparator()

        self.overlay_actions = {}
        if overlays_config is None:
            overlays_config = {}

        for o_id in ["1", "2", "3", "4"]:
            cfg = overlays_config.get(o_id, {})
            action = self.menu.addAction(tr("tray.show_overlay", "Show Overlay {id}", id=o_id))
            action.setCheckable(True)
            action.setChecked(cfg.get("enabled", False))
            action.toggled.connect(lambda checked, oid=o_id: self.overlay_toggled.emit(oid, checked))
            self.overlay_actions[o_id] = action

        self.menu.addSeparator()

        # Discord Channels Quick Menu (visible only when Discord backend is active)
        self.discord_channels_menu = StayOpenMenu(tr("tray.discord_channels", "Discord Channels"), self.menu)
        self.menu.addMenu(self.discord_channels_menu)
        self.discord_channels_menu.aboutToShow.connect(self.discord_channels_menu_opened.emit)
        self.discord_channels_menu.menuAction().setVisible(initial_platform == "discord")

        # Platform Submenu
        self.platform_menu = StayOpenMenu(tr("tray.platform", "Platform"), self.menu)
        self.menu.addMenu(self.platform_menu)

        self.action_ts3 = self.platform_menu.addAction(tr("tray.platform_ts3", "TeamSpeak 3"))
        self.action_ts3.setCheckable(True)
        self.action_ts3.triggered.connect(lambda: self._on_platform_clicked("ts3"))

        self.action_mumble = self.platform_menu.addAction(tr("tray.platform_mumble", "Mumble"))
        self.action_mumble.setCheckable(True)
        self.action_mumble.triggered.connect(lambda: self._on_platform_clicked("mumble"))

        self.discord_menu = StayOpenMenu(tr("tray.platform_discord", "Discord"), self.platform_menu)
        self.platform_menu.addMenu(self.discord_menu)
        self.action_discord = self.discord_menu.addAction(tr("tray.discord_use", "Use Discord"))
        self.action_discord.setCheckable(True)
        self.action_discord.triggered.connect(lambda: self._on_platform_clicked("discord"))
        self.action_discord_reauth = self.discord_menu.addAction(tr("tray.discord_reauth", "Re-authorize"))
        self.action_discord_reauth.triggered.connect(self.discord_reauthorize_requested.emit)
        self.discord_menu.addSeparator()
        self.discord_sub_channels_menu = StayOpenMenu(tr("tray.discord_voice_channels", "Voice Channels"), self.discord_menu)
        self.discord_menu.addMenu(self.discord_sub_channels_menu)
        self.discord_sub_channels_menu.aboutToShow.connect(self.discord_channels_menu_opened.emit)

        self._cached_discord_channels_args = None
        self.update_discord_channels({}, [], [], True, authorized=False)

        self.set_active_platform(initial_platform)

        self.settings_action = self.menu.addAction(tr("tray.settings", "Settings"))
        self.settings_action.triggered.connect(self.settings_requested.emit)

        self.setup_wizard_action = self.menu.addAction(tr("tray.setup_wizard", "Setup Wizard..."))
        self.setup_wizard_action.triggered.connect(self.setup_wizard_requested.emit)

        self.menu.addSeparator()

        self.quit_action = self.menu.addAction(tr("tray.quit", "Quit"))
        self.quit_action.triggered.connect(self.quit_requested.emit)

        # Configure tray backend:
        # 1) KDE/SNI desktop (Linux): custom StatusNotifierItem with Menu=/NO_DBUSMENU so StayOpenMenu works natively.
        # 2) GNOME AppIndicator-only desktop: standard setContextMenu (GNOME requires DBusMenu).
        # 3) Windows / X11 without SNI: manual popup via QSystemTrayIcon.activated so StayOpenMenu stays open.
        self._sni_mode = False
        self._sni_visible = False
        self._sni_bus = None
        self._sni_service_name = None
        self._sni_host = None
        self._sni_adaptor = None
        self._sni_props_adaptor = None
        self._sni_watcher = None

        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
        is_gnome_only = ("gnome" in desktop) and ("kde" not in desktop)

        if sys.platform != "win32" and not is_gnome_only and _HAS_QTDBUS:
            bus = QDBusConnection.sessionBus()
            if bus.isConnected() and bus.interface() and bus.interface().isServiceRegistered("org.kde.StatusNotifierWatcher"):
                img_mt = QMetaType.fromName(b"KDbusImageStruct")
                if not img_mt.isValid():
                    super().show()
                    super().hide()
                    img_mt = QMetaType.fromName(b"KDbusImageStruct")
                self._sni_mode = True
                self._sni_bus = bus
                self._sni_service_name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
                icon_name = "koverlay" if QIcon.hasThemeIcon("koverlay") else icon_path
                self._sni_host = QObject(self)
                self._sni_adaptor = _KDEStatusNotifierAdaptor(
                    self._sni_host, self, icon_name, app_dir, self._tooltip_text
                )
                self._sni_props_adaptor = _KDEStatusNotifierPropsAdaptor(
                    self._sni_host, self._sni_adaptor, img_mt
                )
                self._sni_watcher = QDBusServiceWatcher(
                    "org.kde.StatusNotifierWatcher",
                    bus,
                    QDBusServiceWatcher.WatchModeFlag.WatchForRegistration,
                    self,
                )
                self._sni_watcher.serviceRegistered.connect(self._on_sni_watcher_registered)

        if not self._sni_mode:
            if sys.platform != "win32" and is_gnome_only:
                self.setContextMenu(self.menu)
            else:
                self.activated.connect(self._on_tray_activated)

    def _on_sni_watcher_registered(self, _service):
        if self._sni_mode and self._sni_visible:
            self._register_sni_item()

    def _register_sni_item(self):
        if not self._sni_mode or not self._sni_bus:
            return
        self._sni_bus.registerObject(
            "/StatusNotifierItem",
            self._sni_host,
            QDBusConnection.RegisterOption.ExportAdaptors,
        )
        self._sni_bus.registerService(self._sni_service_name)
        watcher = QDBusInterface(
            "org.kde.StatusNotifierWatcher",
            "/StatusNotifierWatcher",
            "org.kde.StatusNotifierWatcher",
            self._sni_bus,
        )
        watcher.asyncCall("RegisterStatusNotifierItem", self._sni_service_name)

    def show(self):
        if self._sni_mode:
            self._sni_visible = True
            self._register_sni_item()
        else:
            super().show()

    def hide(self):
        if self._sni_mode:
            self._sni_visible = False
            if self._sni_bus:
                try:
                    self._sni_bus.unregisterObject("/StatusNotifierItem")
                    if self._sni_service_name:
                        self._sni_bus.unregisterService(self._sni_service_name)
                except Exception:
                    pass
        else:
            super().hide()

    def setToolTip(self, tip: str):
        self._tooltip_text = tip
        if self._sni_mode and self._sni_adaptor is not None:
            self._sni_adaptor.set_title(tip)
        else:
            super().setToolTip(tip)

    def showMessage(self, title: str, msg: str, icon=QSystemTrayIcon.MessageIcon.Information, msecs: int = 5000):
        if self._sni_mode and self._sni_bus and self._sni_bus.isConnected():
            try:
                m = QDBusMessage.createMethodCall(
                    "org.freedesktop.Notifications",
                    "/org/freedesktop/Notifications",
                    "org.freedesktop.Notifications",
                    "Notify",
                )
                app_icon = "koverlay" if QIcon.hasThemeIcon("koverlay") else self._icon_path
                m.setArguments(["KOverlay", 0, app_icon, str(title), str(msg), [], {}, int(msecs)])
                self._sni_bus.asyncCall(m)
                return
            except Exception:
                pass
        super().showMessage(title, msg, icon, msecs)

    def _query_cursor_pos(self) -> QPoint:
        if sys.platform != "win32":
            app_dir = os.path.dirname(os.path.abspath(__file__))
            bundled_kdo = os.path.join(app_dir, "bin", "kdotool")
            kdo_cmd = bundled_kdo if os.path.isfile(bundled_kdo) and os.access(bundled_kdo, os.X_OK) else shutil.which("kdotool")
            for cmd in (kdo_cmd, shutil.which("xdotool")):
                if not cmd:
                    continue
                try:
                    out = subprocess.check_output([cmd, "getmouselocation"], timeout=0.4, text=True, stderr=subprocess.DEVNULL)
                    mx = re.search(r"x:(-?\d+)", out)
                    my = re.search(r"y:(-?\d+)", out)
                    if mx and my:
                        return QPoint(int(mx.group(1)), int(my.group(1)))
                except Exception:
                    pass
        return QCursor.pos()

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Context, QSystemTrayIcon.ActivationReason.Trigger):
            pt = QCursor.pos()
            self._show_menu_at(pt.x(), pt.y())

    def _show_menu_at(self, x: int, y: int):
        if self.menu.isVisible():
            self.menu.hide()
            return

        if (x == 0 and y == 0) or x < 0 or y < 0:
            pt = self._query_cursor_pos()
        else:
            pt = QPoint(int(x), int(y))

        self.menu.ensurePolished()
        sz = self.menu.sizeHint()
        screen = QApplication.screenAt(pt) or QApplication.primaryScreen()

        px, py = pt.x(), pt.y()
        if screen is not None:
            avail = screen.availableGeometry()
            if py + sz.height() > avail.bottom():
                py = pt.y() - sz.height()
            if px + sz.width() > avail.right():
                px = pt.x() - sz.width()
            px = max(avail.left(), min(px, max(avail.left(), avail.right() - sz.width())))
            py = max(avail.top(), min(py, max(avail.top(), avail.bottom() - sz.height())))

        self.menu.popup(QPoint(int(px), int(py)))
        self.menu.activateWindow()
        self.menu.raise_()

    def _on_platform_clicked(self, platform):
        self.set_active_platform(platform)
        self.platform_changed.emit(platform)

    def update_overlay_state(self, overlay_id, is_enabled):
        if overlay_id in self.overlay_actions:
            self.overlay_actions[overlay_id].blockSignals(True)
            self.overlay_actions[overlay_id].setChecked(is_enabled)
            self.overlay_actions[overlay_id].blockSignals(False)

    def set_active_platform(self, platform):
        if hasattr(self, 'discord_channels_menu'):
            self.discord_channels_menu.menuAction().setVisible(platform == "discord")
        if hasattr(self, 'action_ts3'):
            self.action_ts3.blockSignals(True)
            self.action_mumble.blockSignals(True)
            self.action_discord.blockSignals(True)
            self.action_ts3.setChecked(platform not in ("mumble", "discord"))
            self.action_mumble.setChecked(platform == "mumble")
            self.action_discord.setChecked(platform == "discord")
            self.action_ts3.blockSignals(False)
            self.action_mumble.blockSignals(False)
            self.action_discord.blockSignals(False)

    def update_discord_channels(self, catalog, watched_ids, order_ids, current_first: bool, authorized: bool = True):
        self._cached_discord_channels_args = (catalog, list(watched_ids or []), list(order_ids or []), bool(current_first), bool(authorized))
        if hasattr(self, 'discord_channels_menu'):
            self._populate_discord_channels_menu(
                self.discord_channels_menu, catalog, watched_ids, order_ids, current_first, authorized
            )
        if hasattr(self, 'discord_sub_channels_menu'):
            self._populate_discord_channels_menu(
                self.discord_sub_channels_menu, catalog, watched_ids, order_ids, current_first, authorized
            )

    def _populate_discord_channels_menu(self, menu, catalog, watched_ids, order_ids, current_first: bool, authorized: bool):
        if not authorized:
            menu.clear()
            menu._channel_actions = {}
            menu._rendered_channel_order = []
            menu._rendered_authorized = False
            unauth_act = menu.addAction(tr("tray.discord_not_authorized", "Not authorized — click Re-authorize"))
            unauth_act.setEnabled(False)
            menu.addSeparator()
            manage_act = menu.addAction(tr("tray.discord_reorder_channels", "Manage & Reorder Channels..."))
            manage_act.triggered.connect(self.discord_manage_channels_requested.emit)
            return

        cat = catalog if isinstance(catalog, dict) else {}
        watched_list = [str(x) for x in (watched_ids or []) if x is not None and str(x).strip()]
        watched_set = set(watched_list)
        order_list = [str(x) for x in (order_ids or []) if x is not None and str(x).strip()]
        order_rank = {cid: idx for idx, cid in enumerate(order_list)}

        channels_by_guild = cat.get("channels_by_guild") or {}
        channel_meta = cat.get("channel_meta") or {}
        guild_names = {str(g["id"]): str(g.get("name") or g["id"]) for g in (cat.get("guilds") or []) if g.get("id")}
        current_cid = str(cat.get("current_channel_id") or "")
        active_gid = str(cat.get("current_guild_id") or cat.get("last_guild_id") or "")
        if not active_gid and channels_by_guild:
            active_gid = next(iter(channels_by_guild.keys()))

        entries = []
        seen_cids = set()
        for ch in channels_by_guild.get(active_gid, []):
            cid = str(ch.get("id") or "")
            if not cid or cid in seen_cids:
                continue
            seen_cids.add(cid)
            entries.append({
                "id": cid,
                "name": str(ch.get("name") or f"Channel {cid}"),
                "position": int(ch.get("position", 0) or 0),
                "member_count": ch.get("member_count"),
            })

        # Include watched channels from other guilds or cached entries not in active_gid
        for cid in watched_list + ([current_cid] if current_cid else []):
            if not cid or cid in seen_cids:
                continue
            seen_cids.add(cid)
            meta = channel_meta.get(cid) or {}
            g_id = str(meta.get("guild_id") or "")
            g_prefix = f"[{guild_names[g_id]}] " if (g_id and g_id in guild_names and g_id != active_gid) else ""
            cnt = None
            for ch in channels_by_guild.get(g_id, []):
                if str(ch.get("id")) == cid:
                    cnt = ch.get("member_count")
                    break
            entries.append({
                "id": cid,
                "name": f"{g_prefix}{meta.get('name') or f'Channel {cid}'}",
                "position": int(meta.get("position", 0) or 0),
                "member_count": cnt,
            })

        if entries:
            if current_first and current_cid:
                entries.sort(key=lambda ch: (
                    0 if ch["id"] == current_cid else 1,
                    order_rank.get(ch["id"], 10**6),
                    ch["position"],
                    ch["name"].lower(),
                ))
            else:
                entries.sort(key=lambda ch: (
                    0 if (not current_first and ch["id"] == current_cid and ch["id"] not in order_rank) else 1,
                    order_rank.get(ch["id"], 10**6),
                    ch["position"],
                    ch["name"].lower(),
                ))

        cur_tag = tr("tray.discord_current_tag", "Current")

        def _format_label(ch):
            cid = ch["id"]
            safe_name = ch["name"].replace("&", "&&")
            cnt = ch.get("member_count")
            cnt_str = f" ({cnt})" if cnt is not None else ""
            if current_cid and cid == current_cid:
                return f"● {safe_name}{cnt_str} ({cur_tag})"
            return f"{safe_name}{cnt_str}"

        ordered_cids = [ch["id"] for ch in entries]
        if (
            menu.isVisible()
            and getattr(menu, "_rendered_authorized", None) is True
            and getattr(menu, "_rendered_channel_order", None) == ordered_cids
            and ordered_cids
        ):
            existing = getattr(menu, "_channel_actions", {})
            for ch in entries:
                act = existing.get(ch["id"])
                if act is not None:
                    act.setText(_format_label(ch))
                    act.blockSignals(True)
                    act.setChecked(ch["id"] in watched_set)
                    act.blockSignals(False)
            return

        menu.clear()
        menu._channel_actions = {}
        menu._rendered_channel_order = ordered_cids
        menu._rendered_authorized = True

        if entries:
            for ch in entries:
                cid = ch["id"]
                act = menu.addAction(_format_label(ch))
                act.setCheckable(True)
                act.setChecked(cid in watched_set)
                act.triggered.connect(lambda checked, ch_id=cid: self.discord_channel_toggled.emit(ch_id, bool(checked)))
                menu._channel_actions[cid] = act
        else:
            no_ch_act = menu.addAction(tr("tray.discord_no_channels", "No voice channels loaded (join a server/channel)"))
            no_ch_act.setEnabled(False)

        menu.addSeparator()
        manage_act = menu.addAction(tr("tray.discord_reorder_channels", "Manage & Reorder Channels..."))
        manage_act.triggered.connect(self.discord_manage_channels_requested.emit)
        refresh_act = menu.addAction(tr("tray.discord_refresh_channels", "Refresh Channels"))
        refresh_act.triggered.connect(self.discord_refresh_channels_requested.emit)

    def set_discord_auth_status(self, authorized: bool, is_active_platform: bool = False):
        self._last_discord_auth_args = (bool(authorized), bool(is_active_platform))
        if hasattr(self, 'discord_menu') and hasattr(self, 'action_discord_reauth'):
            if is_active_platform and not authorized:
                self.discord_menu.setTitle(tr("tray.platform_discord_warn", "Discord (!)"))
                self.action_discord_reauth.setText(tr("tray.discord_reauth_required", "Re-authorize (Required)"))
                self.setToolTip(
                    f"KOverlay v{APP_VERSION} \u2014 {tr('settings.discord_status_unauth', 'Discord: Not authorized')}"
                )
            else:
                self.discord_menu.setTitle(tr("tray.platform_discord", "Discord"))
                self.action_discord_reauth.setText(tr("tray.discord_reauth", "Re-authorize"))
                self.setToolTip(f"KOverlay v{APP_VERSION}")

    def retranslate_ui(self):
        self.move_action.setText(tr("tray.move_overlays", "Move Overlays"))
        self.mute_action.setText(tr("tray.mute_tts", "Mute TTS Voice"))
        for o_id, action in self.overlay_actions.items():
            action.setText(tr("tray.show_overlay", "Show Overlay {id}", id=o_id))
        if hasattr(self, 'discord_channels_menu'):
            self.discord_channels_menu.setTitle(tr("tray.discord_channels", "Discord Channels"))
        if hasattr(self, 'discord_sub_channels_menu'):
            self.discord_sub_channels_menu.setTitle(tr("tray.discord_voice_channels", "Voice Channels"))
        if getattr(self, '_cached_discord_channels_args', None) is not None:
            self.update_discord_channels(*self._cached_discord_channels_args)
        if getattr(self, '_last_discord_auth_args', None) is not None:
            self.set_discord_auth_status(*self._last_discord_auth_args)
        self.platform_menu.setTitle(tr("tray.platform", "Platform"))
        self.action_ts3.setText(tr("tray.platform_ts3", "TeamSpeak 3"))
        self.action_mumble.setText(tr("tray.platform_mumble", "Mumble"))
        self.action_discord.setText(tr("tray.discord_use", "Use Discord"))
        self.settings_action.setText(tr("tray.settings", "Settings"))
        if hasattr(self, 'setup_wizard_action'):
            self.setup_wizard_action.setText(tr("tray.setup_wizard", "Setup Wizard..."))
        self.quit_action.setText(tr("tray.quit", "Quit"))
