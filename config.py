import json
import os
import sys

APP_VERSION = "1.2.8"

if sys.platform == "win32":
    app_data = os.getenv("APPDATA") or os.path.expanduser("~")
    CONFIG_DIR = os.path.join(app_data, "koverlay")
    CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
    LEGACY_CONFIG_FILE = None
    DOT_CONFIG_DIR = None
else:
    xdg_config = os.getenv("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    CONFIG_DIR = os.path.join(xdg_config, "koverlay")
    CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
    LEGACY_CONFIG_DIR = os.path.expanduser("~/.config/ts3-overlay")
    LEGACY_CONFIG_FILE = os.path.join(LEGACY_CONFIG_DIR, "config.json")

def _migrate_legacy_config():
    if sys.platform == "win32":
        return
    try:
        # Migrate config file if new one does not exist but legacy one does
        if not os.path.exists(CONFIG_FILE):
            if LEGACY_CONFIG_FILE and os.path.exists(LEGACY_CONFIG_FILE):
                os.makedirs(CONFIG_DIR, exist_ok=True)
                import shutil
                shutil.copy2(LEGACY_CONFIG_FILE, CONFIG_FILE)
                print(f"[KOverlay] Migrated configuration from {LEGACY_CONFIG_FILE} to {CONFIG_FILE}")
            elif os.path.exists(os.path.expanduser("~/.koverlay/config.json")) and not os.path.islink(os.path.expanduser("~/.koverlay")):
                os.makedirs(CONFIG_DIR, exist_ok=True)
                import shutil
                shutil.copy2(os.path.expanduser("~/.koverlay/config.json"), CONFIG_FILE)

        # Remove any lingering ~/.koverlay symlink if present
        dot_symlink = os.path.expanduser("~/.koverlay")
        if os.path.islink(dot_symlink):
            try:
                os.unlink(dot_symlink)
            except Exception:
                pass
    except Exception as e:
        print(f"[KOverlay] Note during config migration: {e}")

def load_config():
    _migrate_legacy_config()
    default_config = {
        "language": "en",
        "setup_completed": False,
        "voice_backend": "ts3",
        "api_key": "",
        "mumble_port": 25640,
        "discord_client_id": "207646673902501888",
        "discord_access_token": "",
        "opacity": 0.8,
        "sort_order": "alphabetical_fading_top",
        "recent_speakers_first": False,
        "speaker_fade_duration": 5,
        "limit_users_enabled": False,
        "limit_users_count": "10",
        "strip_bracket_tags": False,
        "nickname_prefixes": [],
        "line_height": 0,
        "polling_interval_ms": 250,
        "tts_audio_player": "auto",
        "tts_ducking_enabled": True,
        "tts_duck_volume_pct": 25,
        "tts_duck_release_ms": 80,
        "dynamic_width": True,
        "dynamic_width_right_anchor": False,
        "fixed_width": 200,
        "text_color_whisper": "#ff9900",
        "discord_show_status_icons": True,
        "discord_status_icons_position": "right",
        "discord_watched_channels": [],
        "discord_channel_order": [],
        "discord_current_channel_first": True,
        "discord_show_empty_channels": True,
        "discord_last_guild_id": "",
        "discord_channel_names_cache": {},
        "discord_other_channel_font_size": 0,
        "discord_other_channel_text_color": "#96ffffff",
        "discord_channel_name_font_size": 0,
        "discord_channel_name_color": "#ffffffff",
        "discord_other_channel_name_color": "#d8ffffff",
        "tts_lowercase": True,
        "tts_replace_digits": True,
        "tts_digit_replacements": {
            "0": "o",
            "1": "i",
            "2": "z",
            "3": "e",
            "4": "a",
            "5": "s",
            "6": "b",
            "7": "t",
            "8": "b",
            "9": "g"
        }
    }
    if not os.path.exists(CONFIG_FILE):
        return default_config
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
            # Ensure defaults for newly introduced keys
            if "language" not in cfg:
                cfg["language"] = "en"
            # Existing users upgrading from older versions should not be interrupted by the wizard
            if "setup_completed" not in cfg:
                cfg["setup_completed"] = True
            elif not isinstance(cfg.get("setup_completed"), bool):
                raw_sc = cfg.get("setup_completed")
                if isinstance(raw_sc, str):
                    cfg["setup_completed"] = raw_sc.strip().lower() in ("true", "1", "yes")
                elif raw_sc is None:
                    cfg["setup_completed"] = False
                else:
                    cfg["setup_completed"] = bool(raw_sc)
            if "voice_backend" not in cfg:
                cfg["voice_backend"] = "ts3"
            if "mumble_port" not in cfg:
                cfg["mumble_port"] = 25640
            if "discord_client_id" not in cfg:
                cfg["discord_client_id"] = "207646673902501888"
            if "discord_access_token" not in cfg:
                cfg["discord_access_token"] = ""
            if "sort_order" not in cfg or cfg.get("sort_order") == "voice":
                if cfg.get("recent_speakers_first", False) and cfg.get("sort_order") != "voice":
                    cfg["sort_order"] = "recent_speakers"
                else:
                    cfg["sort_order"] = "alphabetical_fading_top"
            if "recent_speakers_first" not in cfg:
                cfg["recent_speakers_first"] = (cfg.get("sort_order") == "recent_speakers")
            if "speaker_fade_duration" not in cfg:
                cfg["speaker_fade_duration"] = 5
            if "limit_users_enabled" not in cfg:
                cfg["limit_users_enabled"] = False
            if "limit_users_count" not in cfg:
                cfg["limit_users_count"] = "10"
            if "strip_bracket_tags" not in cfg:
                cfg["strip_bracket_tags"] = False
            if "nickname_prefixes" not in cfg:
                cfg["nickname_prefixes"] = []
            if "line_height" not in cfg:
                cfg["line_height"] = 0
            if "polling_interval_ms" not in cfg or (sys.platform != "win32" and cfg.get("polling_interval_ms", 250) < 200):
                cfg["polling_interval_ms"] = 250
            if "tts_audio_player" not in cfg:
                cfg["tts_audio_player"] = "auto"
            if "tts_ducking_enabled" not in cfg:
                cfg["tts_ducking_enabled"] = True
            if "tts_duck_volume_pct" not in cfg:
                cfg["tts_duck_volume_pct"] = 25
            if "tts_duck_release_ms" not in cfg:
                cfg["tts_duck_release_ms"] = 80
            if "dynamic_width" not in cfg:
                cfg["dynamic_width"] = True
            if "dynamic_width_right_anchor" not in cfg:
                cfg["dynamic_width_right_anchor"] = False
            if "fixed_width" not in cfg:
                cfg["fixed_width"] = 200
            if "text_color_whisper" not in cfg:
                cfg["text_color_whisper"] = "#ff9900"
            if "discord_show_status_icons" not in cfg:
                cfg["discord_show_status_icons"] = True
            if "discord_status_icons_position" not in cfg or cfg.get("discord_status_icons_position") not in ("left", "right"):
                cfg["discord_status_icons_position"] = "right"
            if not isinstance(cfg.get("discord_watched_channels"), list):
                cfg["discord_watched_channels"] = []
            else:
                cfg["discord_watched_channels"] = [str(x) for x in cfg["discord_watched_channels"] if x is not None and str(x).strip()]
            if not isinstance(cfg.get("discord_channel_order"), list):
                cfg["discord_channel_order"] = []
            else:
                cfg["discord_channel_order"] = [str(x) for x in cfg["discord_channel_order"] if x is not None and str(x).strip()]
            if not isinstance(cfg.get("discord_current_channel_first"), bool):
                cfg["discord_current_channel_first"] = True
            if not isinstance(cfg.get("discord_show_empty_channels"), bool):
                cfg["discord_show_empty_channels"] = True
            if not isinstance(cfg.get("discord_last_guild_id"), str):
                cfg["discord_last_guild_id"] = str(cfg.get("discord_last_guild_id") or "")
            if not isinstance(cfg.get("discord_channel_names_cache"), dict):
                cfg["discord_channel_names_cache"] = {}
            else:
                clean_cache = {}
                for k, v in cfg["discord_channel_names_cache"].items():
                    if k is not None and isinstance(v, dict):
                        clean_cache[str(k)] = {
                            "name": str(v.get("name", "")),
                            "guild_id": str(v.get("guild_id", "")),
                        }
                cfg["discord_channel_names_cache"] = clean_cache
            for size_key in ("discord_other_channel_font_size", "discord_channel_name_font_size"):
                raw_sz = cfg.get(size_key, 0)
                try:
                    sz = int(raw_sz) if raw_sz is not None else 0
                except (ValueError, TypeError):
                    sz = 0
                if sz <= 0:
                    cfg[size_key] = 0
                else:
                    cfg[size_key] = max(6, min(72, sz))
            for col_key, col_default in (
                ("discord_other_channel_text_color", "#96ffffff"),
                ("discord_channel_name_color", "#ffffffff"),
                ("discord_other_channel_name_color", "#d8ffffff"),
            ):
                val = cfg.get(col_key)
                if not isinstance(val, str) or not val.strip():
                    cfg[col_key] = col_default
                else:
                    cfg[col_key] = val.strip()
            if "tts_lowercase" not in cfg:
                cfg["tts_lowercase"] = True
            if "tts_replace_digits" not in cfg:
                cfg["tts_replace_digits"] = True
            if "tts_digit_replacements" not in cfg or not isinstance(cfg.get("tts_digit_replacements"), dict):
                cfg["tts_digit_replacements"] = {
                    "0": "o",
                    "1": "i",
                    "2": "z",
                    "3": "e",
                    "4": "a",
                    "5": "s",
                    "6": "b",
                    "7": "t",
                    "8": "b",
                    "9": "g"
                }
            return cfg
    except Exception as e:
        print(f"Error loading config: {e}")
        return default_config

import re

def clean_nickname(name: str, config: dict) -> str:
    """
    Cleans tags and prefixes from a nickname according to configuration:
    - strip_bracket_tags: strips leading tags in [...], (...), {...}
    - nickname_prefixes: list of custom prefix strings to strip from the beginning
      (if "[]", "()", or "{}" is included in the list, it acts as bracket stripping)
    """
    if not name:
        return name
        
    strip_brackets = config.get("strip_bracket_tags", False)
    prefixes = config.get("nickname_prefixes", [])
    
    strip_square = strip_brackets or any(p.strip() in ("[]", "[...]", "[*]") for p in prefixes)
    strip_round = strip_brackets or any(p.strip() in ("()", "(...)", "(*)") for p in prefixes)
    strip_curly = strip_brackets or any(p.strip() in ("{}", "{...}", "{*}") for p in prefixes)

    cleaned = name
    for _ in range(5):
        prev = cleaned
        if strip_square:
            cleaned = re.sub(r'^\s*\[[^\]]*\]\s*', '', cleaned)
        if strip_round:
            cleaned = re.sub(r'^\s*\([^\)]*\)\s*', '', cleaned)
        if strip_curly:
            cleaned = re.sub(r'^\s*\{[^\}]*\}\s*', '', cleaned)
            
        for p in prefixes:
            p_strip = p.strip()
            if not p_strip or p_strip in ("[]", "[...]", "[*]", "()", "(...)", "(*)", "{}", "{...}", "{*}"):
                continue
            if cleaned.lower().startswith(p_strip.lower()):
                cleaned = cleaned[len(p_strip):].lstrip()

        if cleaned == prev:
            break

    cleaned = cleaned.strip()
    return cleaned if cleaned else name

def save_config(config_data):
    os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config_data, f, indent=4, ensure_ascii=False)
    except Exception as e:
        print(f"Error saving config: {e}")
