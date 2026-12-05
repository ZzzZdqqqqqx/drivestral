"""Environment-driven configuration for ClickHouse access."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ENV_FILE = REPO_ROOT / ".env"


class ConfigError(RuntimeError):
    """Raised when the environment is not usable (missing keys, bad values)."""


@dataclass(frozen=True)
class CHSettings:
    host: str
    port: int = 8443
    user: str = "default"
    password: str = ""
    database: str = "drivestral"
    secure: bool = True

    def masked(self) -> str:
        """Human-readable summary with the password hidden."""
        return (
            f"{self.user}@{self.host}:{self.port}/{self.database} "
            f"(password={'set' if self.password else 'empty'}, secure={self.secure})"
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "host": self.host,
            "port": self.port,
            "user": self.user,
            "database": self.database,
            "secure": self.secure,
        }


def _require(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ConfigError(
            f"Missing {name}. Copy .env.example to .env and fill in your "
            "ClickHouse Cloud credentials."
        )
    return value


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def load_settings(env_file: str | Path | None = None) -> CHSettings:
    """Load ClickHouse settings from .env / environment variables.

    Raises:
        ConfigError: if the required keys are absent or the port is not an int.
    """
    env_path = Path(env_file) if env_file else DEFAULT_ENV_FILE
    if env_path.exists():
        load_dotenv(env_path, override=False)

    secure = _as_bool(os.getenv("CLICKHOUSE_SECURE"), default=True)
    raw_port = os.getenv("CLICKHOUSE_PORT", "").strip() or ("8443" if secure else "8123")
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise ConfigError(f"CLICKHOUSE_PORT must be an integer, got {raw_port!r}.") from exc

    return CHSettings(
        host=_require("CLICKHOUSE_HOST"),
        port=port,
        user=os.getenv("CLICKHOUSE_USER", "").strip() or "default",
        password=os.getenv("CLICKHOUSE_PASSWORD", ""),
        database=os.getenv("CLICKHOUSE_DATABASE", "").strip() or "drivestral",
        secure=secure,
    )
