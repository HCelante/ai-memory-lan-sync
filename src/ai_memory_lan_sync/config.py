from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

try:
    import tomli_w
except ImportError:  # pragma: no cover
    tomli_w = None


APP_NAME = "ai-memory-lan-sync"


@dataclass
class RemoteConfig:
    host: str
    port: int = 49374
    auth_token: str = ""

    @property
    def base_url(self) -> str:
        host = self.host.strip()
        if host.startswith("http://") or host.startswith("https://"):
            return host.rstrip("/")
        return f"http://{host}:{self.port}"


@dataclass
class LocalConfig:
    base_url: str = "http://127.0.0.1:49374"
    auth_token: str = ""


@dataclass
class SyncConfig:
    interval_seconds: int = 60
    overwrite_older: bool = False
    timeout_seconds: int = 30


@dataclass
class TrayConfig:
    enabled: bool = True
    tooltip: str = "AI Memory LAN Sync"


@dataclass
class AppConfig:
    remote: RemoteConfig
    local: LocalConfig
    sync: SyncConfig
    tray: TrayConfig
    path: Path

    def as_dict(self) -> dict:
        return {
            "remote": {
                "host": self.remote.host,
                "port": self.remote.port,
                "auth_token": self.remote.auth_token,
            },
            "local": {
                "base_url": self.local.base_url,
                "auth_token": self.local.auth_token,
            },
            "sync": {
                "interval_seconds": self.sync.interval_seconds,
                "overwrite_older": self.sync.overwrite_older,
                "timeout_seconds": self.sync.timeout_seconds,
            },
            "tray": {
                "enabled": self.tray.enabled,
                "tooltip": self.tray.tooltip,
            },
        }


def default_config_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / APP_NAME / "config.toml"
    return Path.home() / ".config" / APP_NAME / "config.toml"


def candidate_paths() -> list[Path]:
    env = os.environ.get("AI_MEMORY_LAN_SYNC_CONFIG")
    paths: list[Path] = []
    if env:
        paths.append(Path(env))
    paths.append(Path.cwd() / "config.toml")
    paths.append(default_config_path())
    return paths


def load_config(path: Path | None = None) -> AppConfig:
    cfg_path = path
    if cfg_path is None:
        for candidate in candidate_paths():
            if candidate.is_file():
                cfg_path = candidate
                break
        else:
            cfg_path = default_config_path()

    if not cfg_path.is_file():
        raise FileNotFoundError(
            f"Config não encontrada: {cfg_path}\n"
            f"Copie config.example.toml para {default_config_path()}"
        )

    with cfg_path.open("rb") as fh:
        raw = tomllib.load(fh)

    remote_raw = raw.get("remote", {})
    local_raw = raw.get("local", {})
    sync_raw = raw.get("sync", {})
    tray_raw = raw.get("tray", {})

    host = str(remote_raw.get("host", "")).strip()
    if not host:
        raise ValueError("remote.host é obrigatório no config.toml")

    return AppConfig(
        remote=RemoteConfig(
            host=host,
            port=int(remote_raw.get("port", 49374)),
            auth_token=str(remote_raw.get("auth_token", "") or ""),
        ),
        local=LocalConfig(
            base_url=str(local_raw.get("base_url", "http://127.0.0.1:49374")).rstrip(
                "/"
            ),
            auth_token=str(local_raw.get("auth_token", "") or ""),
        ),
        sync=SyncConfig(
            interval_seconds=max(5, int(sync_raw.get("interval_seconds", 60))),
            overwrite_older=bool(sync_raw.get("overwrite_older", False)),
            timeout_seconds=max(5, int(sync_raw.get("timeout_seconds", 30))),
        ),
        tray=TrayConfig(
            enabled=bool(tray_raw.get("enabled", True)),
            tooltip=str(tray_raw.get("tooltip", "AI Memory LAN Sync")),
        ),
        path=cfg_path,
    )


def save_config(config: AppConfig) -> Path:
    """Persiste o AppConfig no path atual (ou default)."""
    if tomli_w is None:
        raise RuntimeError("tomli-w é necessário para salvar a configuração")
    dest = config.path
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("wb") as fh:
        tomli_w.dump(config.as_dict(), fh)
    return dest


def save_example(dest: Path) -> None:
    example = Path(__file__).resolve().parents[2] / "config.example.toml"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if example.is_file():
        dest.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
        return
    if tomli_w is None:
        raise RuntimeError("tomli-w não instalado e config.example.toml ausente")
    tomli_w.dump(
        {
            "remote": {"host": "192.168.18.10", "port": 49374},
            "local": {"base_url": "http://127.0.0.1:49374"},
            "sync": {"interval_seconds": 60, "overwrite_older": False},
            "tray": {"enabled": True},
        },
        dest.open("wb"),
    )
