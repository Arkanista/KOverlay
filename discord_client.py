import os
import sys
import time
import json
import uuid
import queue
import struct
import socket
import urllib.request
from PyQt6.QtCore import QThread, pyqtSignal

# Standard StreamKit Overlay Client ID
DISCORD_CLIENT_ID = "207646673902501888"
DEFAULT_CLIENT_ID = DISCORD_CLIENT_ID
TOKEN_ENDPOINT = "https://streamkit.discord.com/overlay/token"

class DiscordIpcTransport:
    """Cross-platform transport for Discord IPC (UNIX Domain Socket on Linux/macOS, Named Pipe on Windows)."""
    def __init__(self):
        self.sock = None
        self.win_handle = None
        self.timeout = 2.0
        self._closing = False

    def connect(self):
        self.close()
        self._closing = False
        if sys.platform == "win32":
            return self._connect_windows()
        else:
            return self._connect_unix()

    def _connect_unix(self):
        candidates = []
        runtime_dir = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}" if hasattr(os, "getuid") else "/tmp")
        ipc_dirs = [
            runtime_dir,
            os.path.join(runtime_dir, "app", "com.discordapp.Discord"),
            os.path.join(runtime_dir, "app", "com.discordapp.DiscordCanary"),
            os.path.join(runtime_dir, "app", "com.discordapp.DiscordPTB"),
            os.path.join(runtime_dir, "app", "dev.vencord.Vesktop"),
            os.path.join(runtime_dir, "snap.discord"),
            "/tmp",
        ]
        for d in ipc_dirs:
            for i in range(10):
                candidates.append(os.path.join(d, f"discord-ipc-{i}"))

        for path in candidates:
            if os.path.exists(path):
                try:
                    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    s.settimeout(3.0)
                    s.connect(path)
                    s.settimeout(2.0)
                    self.sock = s
                    return True
                except Exception:
                    continue
        return False

    def _connect_windows(self):
        import ctypes
        from ctypes import wintypes

        GENERIC_READ = 0x80000000
        GENERIC_WRITE = 0x40000000
        OPEN_EXISTING = 3
        FILE_ATTRIBUTE_NORMAL = 0x80
        INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

        kernel32 = ctypes.windll.kernel32
        kernel32.CreateFileW.restype = wintypes.HANDLE
        kernel32.CreateFileW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
            ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE
        ]

        for i in range(10):
            pipe_path = f"\\\\.\\pipe\\discord-ipc-{i}"
            handle = kernel32.CreateFileW(
                pipe_path,
                GENERIC_READ | GENERIC_WRITE,
                0,
                None,
                OPEN_EXISTING,
                FILE_ATTRIBUTE_NORMAL,
                None
            )
            if handle != INVALID_HANDLE_VALUE and handle != -1 and handle != 0:
                self.win_handle = handle
                self._closing = False
                return True
        return False

    def send_raw(self, data: bytes):
        if self.sock:
            self.sock.sendall(data)
        elif self.win_handle:
            import ctypes
            from ctypes import wintypes
            kernel32 = ctypes.windll.kernel32
            kernel32.WriteFile.argtypes = [
                wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p
            ]
            kernel32.WriteFile.restype = wintypes.BOOL
            written = wintypes.DWORD()
            success = kernel32.WriteFile(self.win_handle, data, len(data), ctypes.byref(written), None)
            if not success:
                raise OSError("Failed to write to Windows named pipe")
        else:
            raise OSError("Not connected to Discord IPC")

    def recv_exact(self, length: int) -> bytes:
        received = b""
        if self.sock:
            while len(received) < length:
                chunk = self.sock.recv(min(4096, length - len(received)))
                if not chunk:
                    raise ConnectionResetError("Discord IPC socket closed")
                received += chunk
            return received
        elif self.win_handle:
            import ctypes
            from ctypes import wintypes
            kernel32 = ctypes.windll.kernel32
            kernel32.PeekNamedPipe.argtypes = [
                wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD)
            ]
            kernel32.PeekNamedPipe.restype = wintypes.BOOL
            kernel32.ReadFile.argtypes = [
                wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p
            ]
            kernel32.ReadFile.restype = wintypes.BOOL

            start_time = time.time()
            avail = wintypes.DWORD()
            while len(received) < length:
                handle = self.win_handle
                if self._closing or not handle:
                    raise ConnectionResetError("Discord IPC handle closed")

                success = kernel32.PeekNamedPipe(
                    handle, None, 0, None, ctypes.byref(avail), None
                )
                if not success:
                    raise ConnectionResetError("Discord IPC named pipe broken")

                if avail.value == 0:
                    if self.timeout is not None and (time.time() - start_time) >= self.timeout:
                        raise TimeoutError("Discord IPC read timed out")
                    time.sleep(0.02)
                    continue

                to_read = min(avail.value, length - len(received))
                buf = ctypes.create_string_buffer(to_read)
                read_bytes = wintypes.DWORD()
                success = kernel32.ReadFile(handle, buf, to_read, ctypes.byref(read_bytes), None)
                if not success or read_bytes.value == 0:
                    raise ConnectionResetError("Discord IPC named pipe closed")
                received += buf.raw[:read_bytes.value]
                start_time = time.time()
            return received
        else:
            raise OSError("Not connected to Discord IPC")

    def set_timeout(self, timeout_sec: float):
        self.timeout = timeout_sec
        if self.sock:
            self.sock.settimeout(timeout_sec)

    send = send_raw
    recv = recv_exact

    def close(self):
        self._closing = True
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None
        if self.win_handle:
            handle = self.win_handle
            self.win_handle = None
            try:
                import ctypes
                from ctypes import wintypes
                kernel32 = ctypes.windll.kernel32
                kernel32.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
                kernel32.CancelIoEx.restype = wintypes.BOOL
                kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
                kernel32.CloseHandle.restype = wintypes.BOOL
                kernel32.CancelIoEx(handle, None)
                kernel32.CloseHandle(handle)
            except Exception:
                pass


class DiscordClientThread(QThread):
    clients_updated = pyqtSignal(list, object)
    channels_catalog_updated = pyqtSignal(dict)
    discord_channels_state_updated = pyqtSignal(dict)
    error_occurred = pyqtSignal(str)
    token_updated = pyqtSignal(str)

    def __init__(
        self,
        client_id=DISCORD_CLIENT_ID,
        access_token="",
        token_save_callback=None,
        watched_channels=None,
        last_guild_id="",
        parent=None,
    ):
        super().__init__(parent)
        self.client_id = client_id or DISCORD_CLIENT_ID
        self.access_token = access_token or ""
        self.token_save_callback = token_save_callback
        if token_save_callback is not None:
            self.token_updated.connect(token_save_callback)
        self.running = True
        self.transport = DiscordIpcTransport()
        self.local_user_id = None
        self.current_channel_id = None
        self.current_channel_name = ""
        self.current_guild_id = None
        self.last_guild_id = str(last_guild_id or "")
        self._channel_synced = False
        self.channel_members = {}  # {user_id: {"clid": user_id, "name": nick, "talking": False, "is_self": bool, "status_icons": [...]}}

        # Multi-channel state
        self.watched_channel_ids = self._normalize_id_list(watched_channels)
        self._cmd_queue = queue.Queue()
        self.guilds = []  # [{"id": str, "name": str}]
        self.channels_by_guild = {}  # {gid: [{"id", "name", "type", "position", "member_count"}]}
        self.channel_meta = {}  # {cid: {"id", "name", "guild_id", "type", "position"}}
        self.watched_members = {}  # {cid: {uid: member_dict}}
        self._subscribed_speaking_cid = None
        self._subscribed_voice_state_cids = set()
        self._pending_get_channels = {}  # {nonce: gid}
        self._pending_get_channel = {}  # {nonce: cid}
        self._pending_resync_at = None
        self._last_periodic_sync = 0.0

    @staticmethod
    def _normalize_id_list(ids) -> list:
        seen = set()
        out = []
        for x in (ids or []):
            if x is None:
                continue
            sx = str(x).strip()
            if sx and sx not in seen:
                seen.add(sx)
                out.append(sx)
        return out

    def set_watched_channels(self, channel_ids: list):
        self._cmd_queue.put(("set_watched_channels", self._normalize_id_list(channel_ids)))

    def request_guild_channels(self, guild_id=None):
        self._cmd_queue.put(("request_guild_channels", str(guild_id) if guild_id else None))

    def request_refresh_all(self):
        self._cmd_queue.put(("refresh_all", None))

    def _send_packet(self, opcode: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        header = struct.pack("<II", opcode, len(body))
        self.transport.send_raw(header + body)

    def _recv_packet(self, timeout=None):
        if timeout is not None:
            self.transport.set_timeout(timeout)
        try:
            while self.running:
                hdr = self.transport.recv_exact(8)
                opcode, length = struct.unpack("<II", hdr)
                body = self.transport.recv_exact(length)
                data = json.loads(body.decode("utf-8", errors="replace")) if length > 0 else {}
                if opcode == 2:
                    # CLOSE frame from Discord IPC
                    raise ConnectionResetError("Discord IPC closed by server")
                if opcode == 3:
                    # PING frame from Discord IPC -> reply with PONG (opcode 4)
                    try:
                        self._send_packet(4, data if isinstance(data, dict) else {})
                    except Exception:
                        pass
                    continue
                return opcode, data
            return None, None
        except (socket.timeout, TimeoutError):
            return None, None

    def _sleep_interruptible(self, seconds: float):
        deadline = time.time() + seconds
        while self.running and time.time() < deadline:
            time.sleep(0.05)

    def _send_cmd(self, cmd: str, args=None, evt=None):
        nonce = str(uuid.uuid4())
        packet = {"cmd": cmd, "nonce": nonce}
        if args is not None:
            packet["args"] = args
        if evt is not None:
            packet["evt"] = evt
        self._send_packet(1, packet)
        return nonce

    def _extract_display_name(self, state_or_user, fallback_user=None):
        """Extracts guild nickname, global name, or username."""
        if not isinstance(state_or_user, dict):
            state_or_user = {}
        nick = state_or_user.get("nick")
        if nick and str(nick).strip():
            return str(nick).strip()

        user = state_or_user.get("user") if isinstance(state_or_user.get("user"), dict) else (fallback_user or {})
        global_name = user.get("global_name")
        if global_name and str(global_name).strip():
            return str(global_name).strip()

        username = user.get("username")
        if username and str(username).strip():
            return str(username).strip()

        return "Unknown"

    def _extract_status_info(self, st: dict, fallback_user: dict = None):
        """
        Extracts Discord voice state flags and returns (status_icons_list, can_speak_bool).
        Available icons:
        - 'server_mute' / 'mute'
        - 'server_deaf' / 'deaf'
        - 'suppress'
        - 'stream'
        - 'video'
        - 'bot'
        """
        if not isinstance(st, dict):
            st = {}
        vs = st.get("voice_state")
        if not isinstance(vs, dict):
            vs = st
        u = st.get("user") if isinstance(st.get("user"), dict) else (fallback_user or {})

        # Top-level 'mute' in a voice_state wrapper indicates local mute by the client user
        local_mute = bool(st.get("mute", False)) if "voice_state" in st else False
        self_mute = bool(vs.get("self_mute", False) or st.get("self_mute", False))
        server_mute = bool(vs.get("mute", False))
        self_deaf = bool(vs.get("self_deaf", False) or st.get("self_deaf", False))
        server_deaf = bool(vs.get("deaf", False) or st.get("deaf", False))
        suppress = bool(vs.get("suppress", False) or st.get("suppress", False))
        self_video = bool(vs.get("self_video", False) or st.get("self_video", False) or st.get("video", False))
        self_stream = bool(vs.get("self_stream", False) or st.get("self_stream", False) or st.get("stream", False))
        is_bot = bool(u.get("bot", False))

        icons = []
        if server_mute:
            icons.append("server_mute")
        elif self_mute or local_mute:
            icons.append("mute")

        if server_deaf:
            icons.append("server_deaf")
        elif self_deaf:
            icons.append("deaf")

        if suppress:
            icons.append("suppress")
        if self_stream:
            icons.append("stream")
        if self_video:
            icons.append("video")
        if is_bot:
            icons.append("bot")

        can_speak = not (server_mute or self_mute or local_mute or server_deaf or self_deaf or suppress)
        return icons, can_speak

    def _build_member_entry(self, uid: str, st: dict, u: dict, prev_entry: dict = None) -> dict:
        nick = self._extract_display_name(st, u)
        if nick == "Unknown" and prev_entry and prev_entry.get("name"):
            nick = prev_entry["name"]
        icons, can_speak = self._extract_status_info(st, u)
        was_talking = bool(prev_entry.get("talking", False)) if prev_entry else False
        return {
            "clid": str(uid),
            "name": nick,
            "talking": was_talking and can_speak,
            "is_self": bool(self.local_user_id and str(uid) == str(self.local_user_id)),
            "status_icons": icons,
            "platform": "discord",
        }

    def _exchange_code_for_token(self, code: str) -> str:
        req = urllib.request.Request(
            TOKEN_ENDPOINT,
            data=json.dumps({"code": code}).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "KOverlay"}
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            return data.get("access_token", "")

    def _authenticate(self):
        if not self.access_token:
            return False

        nonce = self._send_cmd("AUTHENTICATE", args={"access_token": self.access_token})
        deadline = time.time() + 5.0
        while self.running and time.time() < deadline:
            op, resp = self._recv_packet(timeout=max(0.2, deadline - time.time()))
            if not resp or not isinstance(resp, dict):
                continue
            if resp.get("cmd") == "AUTHENTICATE" or (nonce and resp.get("nonce") == nonce):
                if resp.get("evt") != "ERROR":
                    user_obj = (resp.get("data") or {}).get("user") or {}
                    if user_obj.get("id"):
                        self.local_user_id = str(user_obj.get("id"))
                    return True
                else:
                    # Explicit authentication rejection from Discord (token expired or revoked)
                    self.access_token = ""
                    self.token_updated.emit("")
                    return False

        # Timed out waiting for AUTHENTICATE response (do NOT wipe saved token on transient timeout)
        return False

    def _subscribe_speaking_events(self, channel_id):
        if not channel_id:
            return
        for evt in ["SPEAKING_START", "SPEAKING_STOP"]:
            self._send_cmd("SUBSCRIBE", args={"channel_id": channel_id}, evt=evt)

    def _unsubscribe_speaking_events(self, channel_id):
        if not channel_id:
            return
        for evt in ["SPEAKING_START", "SPEAKING_STOP"]:
            try:
                self._send_cmd("UNSUBSCRIBE", args={"channel_id": channel_id}, evt=evt)
            except Exception:
                pass

    def _subscribe_voice_state_events(self, channel_id):
        if not channel_id:
            return
        for evt in ["VOICE_STATE_CREATE", "VOICE_STATE_DELETE", "VOICE_STATE_UPDATE"]:
            self._send_cmd("SUBSCRIBE", args={"channel_id": channel_id}, evt=evt)

    def _unsubscribe_voice_state_events(self, channel_id):
        if not channel_id:
            return
        for evt in ["VOICE_STATE_CREATE", "VOICE_STATE_DELETE", "VOICE_STATE_UPDATE"]:
            try:
                self._send_cmd("UNSUBSCRIBE", args={"channel_id": channel_id}, evt=evt)
            except Exception:
                pass

    def _reconcile_subscriptions(self):
        desired_speaking = self.current_channel_id
        if self._subscribed_speaking_cid != desired_speaking:
            if self._subscribed_speaking_cid:
                self._unsubscribe_speaking_events(self._subscribed_speaking_cid)
                self._subscribed_speaking_cid = None
            if desired_speaking:
                self._subscribe_speaking_events(desired_speaking)
                self._subscribed_speaking_cid = desired_speaking

        desired_vs = set(self.watched_channel_ids)
        if self.current_channel_id:
            desired_vs.add(self.current_channel_id)

        to_unsub = self._subscribed_voice_state_cids - desired_vs
        to_sub = desired_vs - self._subscribed_voice_state_cids

        for cid in list(to_unsub):
            self._unsubscribe_voice_state_events(cid)
            self._subscribed_voice_state_cids.discard(cid)

        for cid in list(to_sub):
            self._subscribe_voice_state_events(cid)
            self._subscribed_voice_state_cids.add(cid)

    def _fetch_guild_channels(self, gid: str):
        if not gid:
            return
        gid_str = str(gid)
        nonce = self._send_cmd("GET_CHANNELS", args={"guild_id": gid_str})
        self._pending_get_channels[nonce] = gid_str

    def _fetch_channel(self, cid: str):
        if not cid:
            return
        cid_str = str(cid)
        nonce = self._send_cmd("GET_CHANNEL", args={"channel_id": cid_str})
        self._pending_get_channel[nonce] = cid_str

    def _schedule_resync(self, delay_sec: float = 0.06):
        target = time.time() + max(0.0, delay_sec)
        if self._pending_resync_at is None or target < self._pending_resync_at:
            self._pending_resync_at = target

    def _perform_resync(self):
        if self.current_channel_id:
            self._send_cmd("GET_SELECTED_VOICE_CHANNEL")
        for cid in self.watched_channel_ids:
            if cid != self.current_channel_id:
                self._fetch_channel(cid)

    def _process_cmd_queue(self):
        while True:
            try:
                action, payload = self._cmd_queue.get_nowait()
            except queue.Empty:
                break

            if action == "set_watched_channels":
                old_set = set(self.watched_channel_ids)
                new_list = list(payload)
                new_set = set(new_list)
                self.watched_channel_ids = new_list
                for old_cid in list(self.watched_members.keys()):
                    if old_cid not in new_set:
                        del self.watched_members[old_cid]
                self._reconcile_subscriptions()
                for cid in new_list:
                    if cid not in old_set and cid != self.current_channel_id:
                        self._fetch_channel(cid)
                self._emit_channels_state()
                self._emit_catalog()

            elif action == "request_guild_channels":
                self._send_cmd("GET_GUILDS")
                target_gid = payload or self.current_guild_id or self.last_guild_id
                if target_gid:
                    self._fetch_guild_channels(target_gid)

            elif action == "refresh_all":
                self._send_cmd("GET_GUILDS")
                target_gid = self.current_guild_id or self.last_guild_id
                if target_gid:
                    self._fetch_guild_channels(target_gid)
                self._perform_resync()

    def _emit_clients(self):
        clients = list(self.channel_members.values())
        self.clients_updated.emit(clients, self.current_channel_id)

    def _emit_catalog(self):
        channels_by_guild_copy = {}
        for gid, ch_list in self.channels_by_guild.items():
            enriched = []
            for ch in ch_list:
                cid = ch["id"]
                if cid == self.current_channel_id and self._channel_synced:
                    cnt = len(self.channel_members)
                elif cid in self.watched_members:
                    cnt = len(self.watched_members[cid])
                else:
                    cnt = ch.get("member_count")
                enriched.append({
                    "id": cid,
                    "name": ch["name"],
                    "type": ch.get("type", 2),
                    "position": ch.get("position", 0),
                    "member_count": cnt,
                })
            channels_by_guild_copy[gid] = enriched

        catalog = {
            "guilds": [dict(g) for g in self.guilds],
            "current_guild_id": self.current_guild_id,
            "last_guild_id": self.last_guild_id,
            "current_channel_id": self.current_channel_id,
            "channels_by_guild": channels_by_guild_copy,
            "channel_meta": {cid: dict(meta) for cid, meta in self.channel_meta.items()},
        }
        self.channels_catalog_updated.emit(catalog)

    def _emit_channels_state(self):
        channels_payload = {}
        if self.current_channel_id:
            cid = self.current_channel_id
            meta = self.channel_meta.get(cid, {})
            channels_payload[cid] = {
                "id": cid,
                "name": self.current_channel_name or meta.get("name", ""),
                "guild_id": self.current_guild_id or meta.get("guild_id", ""),
                "is_current": True,
                "synced": bool(self._channel_synced),
                "members": list(self.channel_members.values()),
            }

        for cid in self.watched_channel_ids:
            if cid == self.current_channel_id:
                continue
            meta = self.channel_meta.get(cid, {})
            channels_payload[cid] = {
                "id": cid,
                "name": meta.get("name", ""),
                "guild_id": meta.get("guild_id", ""),
                "is_current": False,
                "synced": (cid in self.watched_members),
                "members": list(self.watched_members.get(cid, {}).values()),
            }

        self.discord_channels_state_updated.emit({
            "current_channel_id": self.current_channel_id,
            "current_channel_name": self.current_channel_name,
            "channels": channels_payload,
        })

    def _reset_current_channel(self, fetch_if_watched: bool = True):
        old_cid = self.current_channel_id
        self.current_channel_id = None
        self.current_channel_name = ""
        self.current_guild_id = None
        self._channel_synced = False
        self.channel_members.clear()
        self._reconcile_subscriptions()
        if fetch_if_watched and old_cid and old_cid in self.watched_channel_ids:
            self._fetch_channel(old_cid)
        self._emit_clients()
        self._emit_channels_state()
        self._emit_catalog()

    def _extract_event_user_id(self, data: dict) -> tuple:
        u = data.get("user") if isinstance(data.get("user"), dict) else {}
        if not u and isinstance(data.get("member"), dict) and isinstance(data["member"].get("user"), dict):
            u = data["member"]["user"]
        uid = str(u.get("id")) if u.get("id") else (str(data.get("user_id")) if data.get("user_id") else None)
        return u, uid

    def _apply_voice_state_to_channel(self, target_cid: str, evt: str, data: dict, u: dict, uid: str) -> bool:
        if target_cid == self.current_channel_id:
            if not self._channel_synced:
                return False
            if evt in ("VOICE_STATE_CREATE", "VOICE_STATE_UPDATE"):
                self.channel_members[uid] = self._build_member_entry(
                    uid, data, u, self.channel_members.get(uid)
                )
                self._emit_clients()
                self._emit_channels_state()
                self._emit_catalog()
                return True
            elif evt == "VOICE_STATE_DELETE":
                if self.local_user_id and uid == str(self.local_user_id):
                    self._reset_current_channel(fetch_if_watched=True)
                    return True
                elif uid in self.channel_members:
                    del self.channel_members[uid]
                    self._emit_clients()
                    self._emit_channels_state()
                    self._emit_catalog()
                    return True
            return False

        if target_cid in self.watched_channel_ids:
            members = self.watched_members.setdefault(target_cid, {})
            if evt in ("VOICE_STATE_CREATE", "VOICE_STATE_UPDATE"):
                members[uid] = self._build_member_entry(uid, data, u, members.get(uid))
                self._emit_channels_state()
                self._emit_catalog()
                return True
            elif evt == "VOICE_STATE_DELETE":
                if uid in members:
                    del members[uid]
                    self._emit_channels_state()
                    self._emit_catalog()
                    return True
        return False

    def _handle_voice_state_event(self, evt: str, data: dict):
        if not isinstance(data, dict):
            return
        u, uid = self._extract_event_user_id(data)
        if not uid:
            return

        vs = data.get("voice_state") if isinstance(data.get("voice_state"), dict) else {}
        raw_cid = data.get("channel_id") or vs.get("channel_id")
        evt_cid = str(raw_cid) if raw_cid else None

        if evt_cid:
            self._apply_voice_state_to_channel(evt_cid, evt, data, u, uid)
            return

        # Missing channel_id quirk in Discord IPC payloads
        if len(self._subscribed_voice_state_cids) <= 1:
            sole_cid = next(iter(self._subscribed_voice_state_cids), None) or self.current_channel_id
            if sole_cid:
                self._apply_voice_state_to_channel(sole_cid, evt, data, u, uid)
            return

        if evt == "VOICE_STATE_UPDATE":
            found_cur = False
            found_watched = False
            if self._channel_synced and uid in self.channel_members:
                self.channel_members[uid] = self._build_member_entry(
                    uid, data, u, self.channel_members.get(uid)
                )
                found_cur = True
            for wcid in self.watched_channel_ids:
                if wcid != self.current_channel_id and uid in self.watched_members.get(wcid, {}):
                    self.watched_members[wcid][uid] = self._build_member_entry(
                        uid, data, u, self.watched_members[wcid].get(uid)
                    )
                    found_watched = True
            if found_cur:
                self._emit_clients()
            if found_cur or found_watched:
                self._emit_channels_state()
                self._emit_catalog()
            else:
                self._schedule_resync(0.06)

        elif evt == "VOICE_STATE_DELETE":
            if self.local_user_id and uid == str(self.local_user_id) and self.current_channel_id:
                self._reset_current_channel(fetch_if_watched=True)
            else:
                changed_cur = False
                changed_watched = False
                if self._channel_synced and uid in self.channel_members:
                    del self.channel_members[uid]
                    changed_cur = True
                for wcid in self.watched_channel_ids:
                    if wcid != self.current_channel_id and uid in self.watched_members.get(wcid, {}):
                        del self.watched_members[wcid][uid]
                        changed_watched = True
                if changed_cur:
                    self._emit_clients()
                if changed_cur or changed_watched:
                    self._emit_channels_state()
                    self._emit_catalog()
            self._schedule_resync(0.08)

        elif evt == "VOICE_STATE_CREATE":
            self._schedule_resync(0.06)

    def run(self):
        while self.running:
            try:
                if not self.access_token:
                    # Not authorized: idle peacefully without connecting or prompting Discord
                    self._sleep_interruptible(1.0)
                    continue

                # Reset per-connection channel subscription state so reconnects always re-subscribe
                self.current_channel_id = None
                self.current_channel_name = ""
                self.current_guild_id = None
                self._channel_synced = False
                self.channel_members.clear()
                self.watched_members.clear()
                self._subscribed_speaking_cid = None
                self._subscribed_voice_state_cids.clear()
                self._pending_get_channels.clear()
                self._pending_get_channel.clear()
                self._pending_resync_at = None
                self._last_periodic_sync = time.time()

                # Connect to Discord IPC
                if not self.transport.connect():
                    self._sleep_interruptible(2.0)
                    continue

                # Handshake
                self._send_packet(0, {"v": 1, "client_id": self.client_id})
                op, ready = self._recv_packet(timeout=5.0)
                if not ready or ready.get("evt") != "READY":
                    raise ConnectionError("Discord IPC handshake failed")

                ready_user = ((ready.get("data") or {}).get("user") or {}) if isinstance(ready, dict) else {}
                if ready_user.get("id"):
                    self.local_user_id = str(ready_user.get("id"))

                # Authenticate silently using saved token
                if not self._authenticate():
                    self.transport.close()
                    self._sleep_interruptible(2.0)
                    continue

                # Subscribe to global voice channel change
                self._send_cmd("SUBSCRIBE", evt="VOICE_CHANNEL_SELECT")

                # Query current active voice channel & guilds
                self._send_cmd("GET_SELECTED_VOICE_CHANNEL")
                self._send_cmd("GET_GUILDS")
                if self.last_guild_id:
                    self._fetch_guild_channels(self.last_guild_id)

                # Subscribe & fetch any pre-configured watched channels
                self._reconcile_subscriptions()
                for wcid in self.watched_channel_ids:
                    self._fetch_channel(wcid)

                # Event loop
                while self.running:
                    self._process_cmd_queue()

                    now = time.time()
                    if self._pending_resync_at is not None and now >= self._pending_resync_at:
                        self._pending_resync_at = None
                        self._perform_resync()

                    if self.watched_channel_ids and (now - self._last_periodic_sync >= 5.0):
                        self._last_periodic_sync = now
                        for wcid in self.watched_channel_ids:
                            if wcid != self.current_channel_id:
                                self._fetch_channel(wcid)

                    op, msg = self._recv_packet(timeout=0.15)
                    if not msg or not isinstance(msg, dict):
                        continue

                    cmd = msg.get("cmd")
                    evt = msg.get("evt")
                    data = msg.get("data")
                    nonce = msg.get("nonce")

                    if cmd == "GET_GUILDS":
                        if evt != "ERROR" and isinstance(data, dict):
                            raw_guilds = data.get("guilds") or []
                            parsed_guilds = []
                            for g in raw_guilds:
                                if isinstance(g, dict) and g.get("id"):
                                    parsed_guilds.append({
                                        "id": str(g["id"]),
                                        "name": str(g.get("name") or f"Server {g['id']}"),
                                    })
                            self.guilds = parsed_guilds
                            if self.last_guild_id and any(g["id"] == self.last_guild_id for g in parsed_guilds):
                                if self.last_guild_id not in self.channels_by_guild:
                                    self._fetch_guild_channels(self.last_guild_id)
                            self._emit_catalog()

                    elif cmd == "GET_CHANNELS":
                        gid = self._pending_get_channels.pop(nonce, None) if nonce else None
                        if evt != "ERROR" and isinstance(data, dict):
                            if not gid and data.get("guild_id"):
                                gid = str(data.get("guild_id"))
                            if gid:
                                prev_counts = {
                                    ch["id"]: ch.get("member_count")
                                    for ch in self.channels_by_guild.get(gid, [])
                                }
                                voice_list = []
                                for c in data.get("channels", []):
                                    if not isinstance(c, dict) or not c.get("id"):
                                        continue
                                    ctype = c.get("type")
                                    if ctype not in (2, 13):
                                        continue
                                    cid_str = str(c["id"])
                                    cname = str(c.get("name") or f"Channel {cid_str}")
                                    cpos = int(c.get("position", 0) or 0)
                                    self.channel_meta[cid_str] = {
                                        "id": cid_str,
                                        "name": cname,
                                        "guild_id": gid,
                                        "type": ctype,
                                        "position": cpos,
                                    }
                                    voice_list.append({
                                        "id": cid_str,
                                        "name": cname,
                                        "type": ctype,
                                        "position": cpos,
                                        "member_count": prev_counts.get(cid_str),
                                    })
                                voice_list.sort(key=lambda ch: (ch.get("position", 0), ch.get("name", "").lower()))
                                self.channels_by_guild[gid] = voice_list
                                self._emit_catalog()
                                self._emit_channels_state()

                    elif cmd == "GET_CHANNEL":
                        req_cid = self._pending_get_channel.pop(nonce, None) if nonce else None
                        if evt == "ERROR":
                            if req_cid:
                                self.watched_members[req_cid] = {}
                                self._emit_channels_state()
                                self._emit_catalog()
                        elif isinstance(data, dict) and data.get("id"):
                            cid_str = str(data["id"])
                            existing_meta = self.channel_meta.get(cid_str, {})
                            gid = str(data.get("guild_id") or existing_meta.get("guild_id") or "")
                            cname = str(data.get("name") or existing_meta.get("name") or f"Channel {cid_str}")
                            ctype = int(data.get("type", existing_meta.get("type", 2)) or 2)
                            cpos = int(data.get("position", existing_meta.get("position", 0)) or 0)
                            self.channel_meta[cid_str] = {
                                "id": cid_str,
                                "name": cname,
                                "guild_id": gid,
                                "type": ctype,
                                "position": cpos,
                            }
                            if gid and gid not in self.channels_by_guild:
                                self._fetch_guild_channels(gid)

                            prev_watched = dict(self.watched_members.get(cid_str, {}))
                            members_map = {}
                            for st in data.get("voice_states", []):
                                if not isinstance(st, dict):
                                    continue
                                u, uid_str = self._extract_event_user_id(st)
                                if uid_str:
                                    members_map[uid_str] = self._build_member_entry(
                                        uid_str, st, u, prev_watched.get(uid_str)
                                    )
                            self.watched_members[cid_str] = members_map
                            self._emit_channels_state()
                            self._emit_catalog()

                    elif cmd == "GET_SELECTED_VOICE_CHANNEL":
                        if isinstance(data, dict) and data.get("id"):
                            new_cid = str(data.get("id"))
                            old_cid = self.current_channel_id
                            gid = str(data.get("guild_id")) if data.get("guild_id") else self.current_guild_id
                            cname = str(data.get("name") or self.channel_meta.get(new_cid, {}).get("name") or "")

                            self.current_channel_id = new_cid
                            self.current_channel_name = cname
                            if gid:
                                self.current_guild_id = gid
                                self.last_guild_id = gid
                                if gid not in self.channels_by_guild:
                                    self._fetch_guild_channels(gid)

                            existing_meta = self.channel_meta.get(new_cid, {})
                            self.channel_meta[new_cid] = {
                                "id": new_cid,
                                "name": cname or existing_meta.get("name", ""),
                                "guild_id": gid or existing_meta.get("guild_id", ""),
                                "type": int(data.get("type", existing_meta.get("type", 2)) or 2),
                                "position": int(data.get("position", existing_meta.get("position", 0)) or 0),
                            }

                            if old_cid and old_cid != new_cid and old_cid in self.watched_channel_ids:
                                self._fetch_channel(old_cid)

                            self._reconcile_subscriptions()

                            prev_members = dict(self.channel_members)
                            self.channel_members.clear()
                            for st in data.get("voice_states", []):
                                if not isinstance(st, dict):
                                    continue
                                u, uid_str = self._extract_event_user_id(st)
                                if uid_str:
                                    self.channel_members[uid_str] = self._build_member_entry(
                                        uid_str, st, u, prev_members.get(uid_str)
                                    )
                            self._channel_synced = True
                            self._emit_clients()
                            self._emit_channels_state()
                            self._emit_catalog()
                        else:
                            self._reset_current_channel(fetch_if_watched=True)

                    elif evt == "VOICE_CHANNEL_SELECT":
                        new_cid = str(data.get("channel_id")) if (isinstance(data, dict) and data.get("channel_id")) else None
                        gid = str(data.get("guild_id")) if (isinstance(data, dict) and data.get("guild_id")) else None
                        if gid:
                            self.current_guild_id = gid
                            self.last_guild_id = gid
                            if gid not in self.channels_by_guild:
                                self._fetch_guild_channels(gid)

                        if new_cid != self.current_channel_id:
                            old_cid = self.current_channel_id
                            self.current_channel_id = new_cid
                            self._channel_synced = False
                            self.channel_members.clear()
                            if old_cid and old_cid in self.watched_channel_ids:
                                self._fetch_channel(old_cid)
                            if new_cid:
                                self.current_channel_name = self.channel_meta.get(new_cid, {}).get("name", "")
                                self._reconcile_subscriptions()
                                self._send_cmd("GET_SELECTED_VOICE_CHANNEL")
                            else:
                                self.current_channel_name = ""
                                self.current_guild_id = None
                                self._reconcile_subscriptions()
                                self._emit_clients()
                                self._emit_channels_state()
                                self._emit_catalog()

                    elif evt == "SPEAKING_START":
                        if not self._channel_synced:
                            continue
                        uid = str(data.get("user_id")) if (isinstance(data, dict) and data.get("user_id")) else None
                        if uid and uid in self.channel_members:
                            self.channel_members[uid]["talking"] = True
                            self._emit_clients()
                            self._emit_channels_state()

                    elif evt == "SPEAKING_STOP":
                        if not self._channel_synced:
                            continue
                        uid = str(data.get("user_id")) if (isinstance(data, dict) and data.get("user_id")) else None
                        if uid and uid in self.channel_members:
                            self.channel_members[uid]["talking"] = False
                            self._emit_clients()
                            self._emit_channels_state()

                    elif evt in ("VOICE_STATE_CREATE", "VOICE_STATE_DELETE", "VOICE_STATE_UPDATE"):
                        self._handle_voice_state_event(evt, data)

            except Exception as e:
                if not self.running:
                    break
                self.error_occurred.emit(f"Discord connection error: {e}")
                self.transport.close()
                had_state = bool(self.current_channel_id is not None or self.channel_members or self.watched_members)
                self.current_channel_id = None
                self.current_channel_name = ""
                self.current_guild_id = None
                self._channel_synced = False
                self.channel_members.clear()
                self.watched_members.clear()
                self._subscribed_speaking_cid = None
                self._subscribed_voice_state_cids.clear()
                self._pending_get_channels.clear()
                self._pending_get_channel.clear()
                self._pending_resync_at = None
                if had_state:
                    self._emit_clients()
                    self._emit_channels_state()
                self._sleep_interruptible(2.0)

    def stop(self):
        self.running = False
        self.transport.close()
        self.wait(2000)


class DiscordAuthThread(QThread):
    auth_success = pyqtSignal(str)
    auth_failed = pyqtSignal(str)

    def __init__(self, client_id=DEFAULT_CLIENT_ID, parent=None):
        super().__init__(parent)
        self.client_id = client_id
        self.transport = DiscordIpcTransport()
        self.running = True

    def _send_packet(self, op: int, payload: dict):
        data = json.dumps(payload).encode("utf-8")
        header = struct.pack("<II", op, len(data))
        self.transport.send_raw(header + data)

    def _recv_packet(self, timeout=5.0):
        if timeout is not None:
            self.transport.set_timeout(timeout)
        try:
            header_data = self.transport.recv_exact(8)
            op, length = struct.unpack("<II", header_data)
            body = self.transport.recv_exact(length)
            return op, json.loads(body.decode("utf-8", errors="replace"))
        except Exception:
            return None, None

    def _send_cmd(self, cmd: str, args: dict = None, evt: str = None):
        payload = {"cmd": cmd, "nonce": str(uuid.uuid4())}
        if args is not None:
            payload["args"] = args
        if evt is not None:
            payload["evt"] = evt
        self._send_packet(1, payload)

    def _exchange_code_for_token(self, code: str) -> str:
        req = urllib.request.Request(
            TOKEN_ENDPOINT,
            data=json.dumps({"code": code}).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "KOverlay"}
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            return data.get("access_token", "")

    def run(self):
        try:
            if not self.transport.connect():
                self.auth_failed.emit("Could not connect to Discord. Make sure the Discord desktop app is running.")
                return

            # Handshake
            self._send_packet(0, {"v": 1, "client_id": self.client_id})
            op, ready = self._recv_packet(timeout=5.0)
            if not ready or ready.get("evt") != "READY":
                self.auth_failed.emit("Discord IPC handshake failed.")
                return

            # Prompt Discord for authorization
            self._send_cmd("AUTHORIZE", args={
                "client_id": self.client_id,
                "scopes": ["rpc", "messages.read"],
                "prompt": "consent"
            })

            start_wait = time.time()
            while self.running and (time.time() - start_wait < 60.0):
                op, resp = self._recv_packet(timeout=1.0)
                if not resp:
                    continue
                if resp.get("cmd") == "AUTHORIZE":
                    if resp.get("evt") == "ERROR":
                        err_msg = resp.get("data", {}).get("message", "Authorization denied in Discord.")
                        self.auth_failed.emit(f"Discord authorization error: {err_msg}")
                        return
                    code = resp.get("data", {}).get("code")
                    if code:
                        token = self._exchange_code_for_token(code)
                        if token:
                            self.auth_success.emit(token)
                            return
                        else:
                            self.auth_failed.emit("Failed to obtain access token from Discord.")
                            return
            if self.running:
                self.auth_failed.emit("Timed out waiting for authorization in Discord.")
        except Exception as e:
            self.auth_failed.emit(str(e))
        finally:
            self.transport.close()

    def cancel(self):
        self.running = False
        self.transport.close()
        self.wait(1000)
