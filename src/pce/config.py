"""One settings loader for everyone (SUBMISSION.md 3.3, rule 6).

Order: environment variables (developers, from .env) first, then
%APPDATA%\\PriceChangeExplainer\\settings.json (the installed system).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

APP_NAME = "PriceChangeExplainer"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
FROZEN = getattr(sys, "frozen", False)          # True inside the PyInstaller build


def resource_root() -> Path:
    """Where the read-only files we ship (prompts, sample data) live.
    Installed: next to PriceChangeExplainer.exe in the install folder (SUBMISSION.md 3.2)."""
    return Path(sys.executable).resolve().parent if FROZEN else PROJECT_ROOT


def user_data_dir() -> Path:
    """The user's own data folder, outside the install folder (SUBMISSION.md 3.3)."""
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / APP_NAME


def settings_file() -> Path:
    return user_data_dir() / "settings.json"


def read_settings() -> dict:
    try:
        return json.loads(settings_file().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_settings(values: dict) -> None:
    """Write settings.json (merging with what is there). Only this file is ever written."""
    data = read_settings()
    data.update({k: v for k, v in values.items() if v is not None})
    path = settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)                            # all or nothing: never a half-written file


def _load_dotenv(path: Path) -> dict[str, str]:
    """Tiny .env reader: KEY=value lines, # comments. No extra library needed."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


# Other names people commonly use for the same setting.
ALIASES = {"LLM_API_KEY": ["OPENAI_API_KEY"]}


def get(name: str, default: str | None = None) -> str | None:
    """Look a setting up (and its aliases): real environment, then .env, then settings.json."""
    for alt in [name] + ALIASES.get(name, []):
        value = _get_one(alt)
        if value:
            return value
    return default


def _get_one(name: str) -> str | None:
    if os.environ.get(name):
        return os.environ[name]
    # .env is for developers only; the installed system never reads one (it ships without it)
    dotenv = {} if FROZEN else _load_dotenv(PROJECT_ROOT / ".env")
    if dotenv.get(name):
        return dotenv[name]
    sf = settings_file()
    if sf.is_file():
        try:
            data = json.loads(sf.read_text(encoding="utf-8"))
            if data.get(name):
                return str(data[name])
        except (OSError, json.JSONDecodeError):
            pass
    return None


def masked(secret: str | None) -> str:
    """Show a secret safely: only its last four characters."""
    return "(not set)" if not secret else f"****{secret[-4:]}"
