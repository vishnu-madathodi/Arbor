import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"
CONFIG_FILE = CONFIG_DIR / "paths.json"

DEFAULT_SIGNATURE = (
    "Best Regards,\n"
    "Vishnu MR\n"
    "DXC IT Security Team\n"
    "☎️: 040 20205417, 040 20205409\n"
    "✉️: ITSECURITY.HP@bankofbaroda.bank.in"
)

DEFAULT_CONFIG = {
    "whitelist_path": "",
    "blacklist_path": "",
    "output_dir": str(BASE_DIR / "output"),
    "mail_signature": DEFAULT_SIGNATURE,
}


def load_config() -> dict:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_FILE.exists():
        save_config(DEFAULT_CONFIG)
        return DEFAULT_CONFIG.copy()
    try:
        content = CONFIG_FILE.read_text(encoding="utf-8").strip()
        if not content:
            save_config(DEFAULT_CONFIG)
            return DEFAULT_CONFIG.copy()
        data = json.loads(content)
        for key, val in DEFAULT_CONFIG.items():
            data.setdefault(key, val)
        return data
    except (json.JSONDecodeError, OSError):
        save_config(DEFAULT_CONFIG)
        return DEFAULT_CONFIG.copy()


def save_config(data: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")