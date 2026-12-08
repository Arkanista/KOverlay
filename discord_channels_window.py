import os
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QComboBox, QListWidget, QListWidgetItem, QCheckBox, QAbstractItemView
)
from PyQt6.QtCore import Qt, pyqtSignal
from i18n import tr


class DiscordChannelsWindow(QWidget):
    channels_config_saved = pyqtSignal(dict)
    guild_selected = pyqtSignal(str)
    refresh_requested = pyqtSignal()
    closed = pyqtSignal()

    _ALL_WATCHED_GUILD_ID = "__all_watched__"

    def __init__(self, catalog: dict, config: dict, parent=None):
        super().__init__(None, Qt.WindowType.Window)
        self.setWindowTitle(tr("discord_channels.title", "Discord Voice Channels & Order"))
        self.resize(440, 480)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        icon_path = os.path.join(os.path.dirname(__file__), "icon.png")
        if os.path.exists(icon_path):
            from PyQt6.QtGui import QIcon
            self.setWindowIcon(QIcon(icon_path))

        if parent:
            geo = parent.geometry()
            self.move(
                geo.x() + max(0, (geo.width() - 440) // 2),
                geo.y() + max(0, (geo.height() - 480) // 2),
            )

        self.catalog = catalog if isinstance(catalog, dict) else {}
        self.config = config if isinstance(config, dict) else {}

        # Draft state preserved across guild switches and catalog refreshes
        self._draft_watched = set(
            str(x) for x in self.config.get("discord_watched_channels", []) if x is not None and str(x).strip()
        )
        self._draft_order = [
            str(x) for x in self.config.get("discord_channel_order", []) if x is not None and str(x).strip()
        ]
        self._current_view_gid = None

        import theme_manager
        theme_manager.apply_openjbl_theme(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        self.info_label = QLabel(tr(
            "discord_channels.info",
            "Check extra voice channels to display on the overlay. "
            "Your current voice channel is always shown even if unchecked.\n"
            "Drag and drop items or use Move Up / Move Down to set the display order."
        ))
        self.info_label.setObjectName("MutedNote")
        self.info_label.setWordWrap(True)
        layout.addWidget(self.info_label)

        # Server selector + Refresh
        guild_row = QHBoxLayout()
        self.guild_label = QLabel(tr("discord_channels.server_label", "Server:"))
        guild_row.addWidget(self.guild_label)

        self.guild_combo = QComboBox()
        self.guild_combo.currentIndexChanged.connect(self._on_guild_combo_changed)
        guild_row.addWidget(self.guild_combo, 1)

        self.refresh_btn = QPushButton(tr("discord_channels.btn_refresh", "Refresh"))
        self.refresh_btn.setObjectName("ActionBtn")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.clicked.connect(self.refresh_requested.emit)
        guild_row.addWidget(self.refresh_btn)
        layout.addLayout(guild_row)

        # Channels list (checkable + drag-and-drop reorderable)
        self.channels_list = QListWidget()
        self.channels_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.channels_list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.channels_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.channels_list.itemChanged.connect(self._on_item_changed)
        self.channels_list.model().rowsMoved.connect(self._on_rows_moved)
        layout.addWidget(self.channels_list, 1)

        # Reorder buttons
        reorder_row = QHBoxLayout()
        self.move_up_btn = QPushButton(tr("discord_channels.btn_up", "Move Up"))
        self.move_up_btn.setObjectName("ActionBtn")
        self.move_up_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.move_up_btn.clicked.connect(self._move_selected_up)
        reorder_row.addWidget(self.move_up_btn)

        self.move_down_btn = QPushButton(tr("discord_channels.btn_down", "Move Down"))
        self.move_down_btn.setObjectName("ActionBtn")
        self.move_down_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.move_down_btn.clicked.connect(self._move_selected_down)
        reorder_row.addWidget(self.move_down_btn)
        reorder_row.addStretch()
        layout.addLayout(reorder_row)

        # Display options
        self.current_first_cb = QCheckBox(
            tr("discord_channels.opt_current_first", "Always show current channel first")
        )
        self.current_first_cb.setChecked(bool(self.config.get("discord_current_channel_first", True)))
        layout.addWidget(self.current_first_cb)

        self.show_empty_cb = QCheckBox(
            tr("discord_channels.opt_show_empty", "Show empty watched channels")
        )
        self.show_empty_cb.setChecked(bool(self.config.get("discord_show_empty_channels", True)))
        layout.addWidget(self.show_empty_cb)

        # Save / Cancel
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.cancel_btn = QPushButton(tr("settings.btn_cancel", "Cancel"))
        self.cancel_btn.setObjectName("ActionBtn")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.close)
        btn_row.addWidget(self.cancel_btn)

        self.save_btn = QPushButton(tr("settings.btn_save", "Save"))
        self.save_btn.setObjectName("PrimaryBtn")
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(self.save_btn)
        layout.addLayout(btn_row)

        self.update_catalog(self.catalog, self.config, initial=True)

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

    def _capture_visible_edits(self):
        visible_cids = []
        for i in range(self.channels_list.count()):
            item = self.channels_list.item(i)
            cid = item.data(Qt.ItemDataRole.UserRole)
            if not cid:
                continue
            cid = str(cid)
            visible_cids.append(cid)
            if item.checkState() == Qt.CheckState.Checked:
                self._draft_watched.add(cid)
            else:
                self._draft_watched.discard(cid)

        if visible_cids:
            visible_set = set(visible_cids)
            positions = [idx for idx, existing in enumerate(self._draft_order) if existing in visible_set]
            if positions:
                # Replace visible slots in-place to preserve relative order with hidden servers' channels
                new_order = list(self._draft_order)
                # Remove all visible_set occurrences, then re-insert at first slot position
                insert_at = positions[0]
                remaining = [c for c in new_order if c not in visible_set]
                # Count how many non-visible items were before insert_at
                non_visible_before = sum(1 for c in new_order[:insert_at] if c not in visible_set)
                self._draft_order = remaining[:non_visible_before] + visible_cids + remaining[non_visible_before:]
            else:
                self._draft_order = list(self._draft_order) + visible_cids

    def _on_item_changed(self, item: QListWidgetItem):
        cid = item.data(Qt.ItemDataRole.UserRole)
        if not cid:
            return
        cid = str(cid)
        if item.checkState() == Qt.CheckState.Checked:
            self._draft_watched.add(cid)
            if cid not in self._draft_order:
                self._draft_order.append(cid)
        else:
            self._draft_watched.discard(cid)

    def _on_rows_moved(self, *_args):
        self._capture_visible_edits()

    def _move_selected_up(self):
        row = self.channels_list.currentRow()
        if row <= 0:
            return
        item = self.channels_list.takeItem(row)
        self.channels_list.insertItem(row - 1, item)
        self.channels_list.setCurrentRow(row - 1)
        self._capture_visible_edits()

    def _move_selected_down(self):
        row = self.channels_list.currentRow()
        if row < 0 or row >= self.channels_list.count() - 1:
            return
        item = self.channels_list.takeItem(row)
        self.channels_list.insertItem(row + 1, item)
        self.channels_list.setCurrentRow(row + 1)
        self._capture_visible_edits()

    def _on_guild_combo_changed(self, idx: int):
        if idx < 0:
            return
        self._capture_visible_edits()
        gid = self.guild_combo.itemData(idx)
        self._current_view_gid = gid
        if gid and gid != self._ALL_WATCHED_GUILD_ID:
            channels_by_guild = self.catalog.get("channels_by_guild", {})
            if gid not in channels_by_guild:
                self.guild_selected.emit(str(gid))
        self._populate_channels_list()

    def update_catalog(self, catalog: dict, config: dict = None, initial: bool = False):
        if not initial:
            self._capture_visible_edits()
        self.catalog = catalog if isinstance(catalog, dict) else {}
        if isinstance(config, dict):
            self.config = config

        guilds = self.catalog.get("guilds", []) or []
        current_gid = self.catalog.get("current_guild_id") or self.catalog.get("last_guild_id") or self.config.get("discord_last_guild_id") or ""
        channels_by_guild = self.catalog.get("channels_by_guild", {}) or {}
        channel_meta = self.catalog.get("channel_meta", {}) or {}

        # Check if watched channels span multiple servers or lie outside known guilds
        watched_gids = set()
        for cid in self._draft_watched:
            g = (channel_meta.get(cid) or {}).get("guild_id") or (self.config.get("discord_channel_names_cache", {}).get(cid) or {}).get("guild_id")
            if g:
                watched_gids.add(str(g))
        show_all_watched_opt = len(watched_gids) > 1 or (bool(self._draft_watched) and not guilds)

        prev_selected = self._current_view_gid

        self.guild_combo.blockSignals(True)
        self.guild_combo.clear()
        for g in guilds:
            self.guild_combo.addItem(str(g.get("name") or g["id"]), str(g["id"]))

        # Include any guild IDs found in channels_by_guild even if GET_GUILDS hasn't returned them
        known_gids = {str(g["id"]) for g in guilds if g.get("id")}
        for gid in channels_by_guild.keys():
            if str(gid) not in known_gids:
                self.guild_combo.addItem(f"Server {gid}", str(gid))
                known_gids.add(str(gid))

        if show_all_watched_opt:
            self.guild_combo.addItem(
                tr("discord_channels.all_watched", "All watched channels"),
                self._ALL_WATCHED_GUILD_ID,
            )

        target_gid = prev_selected
        if not target_gid:
            if current_gid and self.guild_combo.findData(str(current_gid)) >= 0:
                target_gid = str(current_gid)
            elif self.guild_combo.count() > 0:
                target_gid = self.guild_combo.itemData(0)

        idx = self.guild_combo.findData(target_gid) if target_gid else -1
        if idx >= 0:
            self.guild_combo.setCurrentIndex(idx)
            self._current_view_gid = target_gid
        elif self.guild_combo.count() > 0:
            self.guild_combo.setCurrentIndex(0)
            self._current_view_gid = self.guild_combo.itemData(0)
        self.guild_combo.blockSignals(False)

        self._populate_channels_list()

    def _populate_channels_list(self):
        self.channels_list.blockSignals(True)
        self.channels_list.clear()

        gid = self._current_view_gid
        current_cid = str(self.catalog.get("current_channel_id") or "")
        channels_by_guild = self.catalog.get("channels_by_guild", {}) or {}
        channel_meta = self.catalog.get("channel_meta", {}) or {}
        names_cache = self.config.get("discord_channel_names_cache", {}) or {}
        guild_names = {str(g["id"]): str(g.get("name") or g["id"]) for g in (self.catalog.get("guilds") or []) if g.get("id")}

        entries = []
        if gid == self._ALL_WATCHED_GUILD_ID:
            all_ids = list(self._draft_watched)
            if current_cid and current_cid not in self._draft_watched:
                all_ids.append(current_cid)
            for cid in all_ids:
                meta = channel_meta.get(cid) or names_cache.get(cid) or {}
                g_id = str(meta.get("guild_id") or "")
                g_prefix = f"[{guild_names[g_id]}] " if g_id in guild_names else ""
                cname = str(meta.get("name") or f"Channel {cid}")
                cnt = None
                for ch in channels_by_guild.get(g_id, []):
                    if str(ch.get("id")) == cid:
                        cnt = ch.get("member_count")
                        break
                entries.append({
                    "id": cid,
                    "name": f"{g_prefix}{cname}",
                    "position": int(meta.get("position", 0) or 0),
                    "member_count": cnt,
                })
        elif gid and gid in channels_by_guild:
            for ch in channels_by_guild[gid]:
                entries.append(dict(ch))
        elif self._draft_watched:
            for cid in self._draft_watched:
                meta = channel_meta.get(cid) or names_cache.get(cid) or {}
                entries.append({
                    "id": cid,
                    "name": str(meta.get("name") or f"Channel {cid}"),
                    "position": int(meta.get("position", 0) or 0),
                    "member_count": None,
                })

        order_rank = {cid: idx for idx, cid in enumerate(self._draft_order)}
        entries.sort(key=lambda ch: (order_rank.get(str(ch["id"]), 10**6), ch.get("position", 0), str(ch.get("name", "")).lower()))

        cur_tag = tr("tray.discord_current_tag", "Current")
        for ch in entries:
            cid = str(ch["id"])
            cname = str(ch.get("name") or f"Channel {cid}")
            cnt = ch.get("member_count")
            label = cname
            if cnt is not None:
                label += f" ({cnt})"
            if current_cid and cid == current_cid:
                label += f" [{cur_tag}]"

            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, cid)
            item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsDragEnabled
            )
            item.setCheckState(Qt.CheckState.Checked if cid in self._draft_watched else Qt.CheckState.Unchecked)
            self.channels_list.addItem(item)

        self.channels_list.blockSignals(False)

    def _on_save(self):
        self._capture_visible_edits()
        # Preserve clean deduplicated order and watched list
        seen_o = set()
        clean_order = []
        for cid in self._draft_order:
            if cid and cid not in seen_o:
                seen_o.add(cid)
                clean_order.append(cid)

        # Order watched list according to clean_order first
        order_rank = {cid: idx for idx, cid in enumerate(clean_order)}
        clean_watched = sorted(self._draft_watched, key=lambda cid: (order_rank.get(cid, 10**6), cid))

        self.channels_config_saved.emit({
            "watched_channels": clean_watched,
            "channel_order": clean_order,
            "current_channel_first": self.current_first_cb.isChecked(),
            "show_empty_channels": self.show_empty_cb.isChecked(),
        })
        self.close()
