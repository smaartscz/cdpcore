"""Persistent preferred USB output, applied at the next playback start."""
import json
import os
import threading
from pathlib import Path

_lock = threading.RLock()
VALID_RESAMPLING = ("default", "hq")
VALID_SAMPLERATES = ("auto", "44100", "48000", "88200", "96000")


def config_file():
    override = os.environ.get("CDPCORE_CONFIG_DIR")
    directory = Path(override) if override else Path.home() / ".config" / "cdpcore-backend"
    return directory / "audio.conf"


def get_preferred():
    with _lock:
        try:
            data = json.loads(config_file().read_text(encoding="ascii"))
            preferred = data.get("preferred") if isinstance(data, dict) else None
            if not isinstance(preferred, dict):
                return None
            card_id = preferred.get("card_id")
            usb_id = preferred.get("usb_id")
            name = preferred.get("name")
            if not isinstance(card_id, str) or not card_id.strip():
                return None
            if usb_id is not None and not isinstance(usb_id, str):
                return None
            if not isinstance(name, str):
                return None
            return {"card_id": card_id, "usb_id": usb_id, "name": name}
        except (OSError, ValueError):
            return None


def _read_raw():
    try:
        data = json.loads(config_file().read_text(encoding="ascii"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_data(data):
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".conf.tmp")
    try:
        temporary.write_text(json.dumps(data) + "\n", encoding="ascii")
        if os.name != "nt":
            os.chmod(temporary, 0o600)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _write(preferred):
    data = _read_raw()
    data["preferred"] = preferred
    _write_data(data)


def get_resampling() -> str:
    with _lock:
        val = _read_raw().get("resampling")
        if val == "48k_hq":
            return "hq"
        return val if val in VALID_RESAMPLING else "hq"


def set_resampling(mode: str) -> str:
    if mode not in VALID_RESAMPLING:
        raise ValueError(f"Invalid resampling mode: {mode}")
    with _lock:
        data = _read_raw()
        data["resampling"] = mode
        _write_data(data)
    return mode


def get_samplerate() -> str:
    with _lock:
        val = str(_read_raw().get("samplerate", "auto"))
        return val if val in VALID_SAMPLERATES else "auto"


def set_samplerate(rate: str) -> str:
    rate_str = str(rate)
    if rate_str not in VALID_SAMPLERATES:
        raise ValueError(f"Invalid sample rate: {rate}")
    with _lock:
        data = _read_raw()
        data["samplerate"] = rate_str
        _write_data(data)
    return rate_str


def get_volume() -> int:
    with _lock:
        val = _read_raw().get("volume", 100)
        try:
            return max(0, min(100, int(val)))
        except (TypeError, ValueError):
            return 100


def set_volume(volume: int) -> int:
    vol = max(0, min(100, int(volume)))
    with _lock:
        data = _read_raw()
        data["volume"] = vol
        _write_data(data)
    return vol


def get_muted() -> bool:
    with _lock:
        return bool(_read_raw().get("muted", False))


def set_muted(muted: bool) -> bool:
    flag = bool(muted)
    with _lock:
        data = _read_raw()
        data["muted"] = flag
        _write_data(data)
    return flag


def set_preferred(device_dict):
    preferred = {"card_id": device_dict["card_id"],
                 "usb_id": device_dict.get("usb_id"), "name": device_dict["name"]}
    with _lock:
        _write(preferred)
    return preferred


def clear_preferred():
    with _lock:
        _write(None)
