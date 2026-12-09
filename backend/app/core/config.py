"""Local configuration never executes shell syntax or logs secret values."""

import os
import re
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[3]
TZ = ZoneInfo("Asia/Shanghai")


def load_env() -> dict[str, str]:
    values: dict[str, str] = {}
    path = ROOT / ".env.local"
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line.startswith("export "):
                line = line[7:].strip()
            key, sep, value = line.partition("=")
            if line.startswith("#") or not sep:
                continue
            value = value.strip()
            if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            values[key.strip()] = value
    return values | dict(os.environ)


ENV = load_env()
SCHEMA = ENV.get("APP_DB_SCHEMA", "linlin_dev")


def allowed_schema(value: str) -> bool:
    return value == "yunying_uat" or bool(re.fullmatch(r"linlin_[a-z0-9_]{1,48}", value))


if not allowed_schema(SCHEMA):
    raise RuntimeError("APP_DB_SCHEMA must be an isolated linlin_ namespace or yunying_uat")
SECURE_COOKIE = ENV.get("APP_COOKIE_SECURE", "true").lower() == "true"
ORIGINS = set(ENV.get("APP_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(","))
PRIVATE = ROOT / ".secrets" / "application"
PRIVATE.mkdir(mode=0o700, parents=True, exist_ok=True)
