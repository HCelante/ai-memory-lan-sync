from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import threading
import time
from pathlib import Path

from .config import default_config_path, load_config, save_example
from .sync import SyncEngine
from .tray_sni import StatusNotifierTray

log = logging.getLogger(__name__)


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def icon_path() -> Path:
    root = project_root()
    for candidate in (
        root / "assets" / "icon-64.png",
        root / "assets" / "icon.png",
        Path.home() / "Documentos" / "White Octopus Vector Emblem.png",
    ):
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("ícone do tray não encontrado em assets/")


def setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ai-memory-lan-sync",
        description="Copia páginas não sobrepostas do AI Memory remoto para o local",
    )
    parser.add_argument(
        "--config",
        type=Path,
        help="Caminho do config.toml",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Executa uma sincronização e sai",
    )
    parser.add_argument(
        "--no-tray",
        action="store_true",
        help="Não mostra ícone no tray",
    )
    parser.add_argument(
        "--init-config",
        action="store_true",
        help="Cria ~/.config/ai-memory-lan-sync/config.toml a partir do exemplo",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    setup_logging(args.verbose)

    if args.init_config:
        dest = default_config_path()
        if dest.exists():
            print(f"já existe: {dest}")
            return 0
        save_example(dest)
        print(f"criado: {dest}")
        print("Edite remote.host / remote.port e rode o serviço novamente.")
        return 0

    try:
        config = load_config(args.config)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"config inválido: {exc}", file=sys.stderr)
        return 2

    engine = SyncEngine(config)

    if args.once:
        stats = engine.sync_once()
        print(stats.summary())
        return 1 if stats.errors and stats.copied == 0 and stats.updated == 0 else 0

    stop = threading.Event()

    def handle_stop(*_args) -> None:
        log.info("encerrando…")
        stop.set()

    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    tray = None
    use_tray = config.tray.enabled and not args.no_tray and not os.environ.get(
        "AI_MEMORY_LAN_SYNC_NO_TRAY"
    )
    if use_tray:
        try:
            tray = StatusNotifierTray(
                icon_path=icon_path(),
                tooltip=config.tray.tooltip,
                on_sync=lambda: threading.Thread(
                    target=engine.sync_once, name="manual-sync", daemon=True
                ).start(),
                on_quit=handle_stop,
                status_text=lambda: engine.last_stats.summary(),
            )
            tray.start()
            log.info("tray iniciado com ícone %s", icon_path())
        except Exception:  # noqa: BLE001
            log.exception("falha ao iniciar tray — continuando só com sync")
            tray = None

    log.info(
        "sync a cada %ss | remoto=%s | local=%s",
        config.sync.interval_seconds,
        config.remote.base_url,
        config.local.base_url,
    )

    # primeira sync imediata
    engine.sync_once()
    if tray is not None:
        tray.update_tooltip(config.tray.tooltip)

    while not stop.wait(config.sync.interval_seconds):
        # recarrega config a cada ciclo (permite mudar IP sem reiniciar)
        try:
            config = load_config(args.config)
            engine.reload(config)
        except Exception as exc:  # noqa: BLE001
            log.warning("não foi possível recarregar config: %s", exc)
        engine.sync_once()
        if tray is not None:
            tray.update_tooltip(config.tray.tooltip)

    if tray is not None:
        tray.stop()
    return 0
