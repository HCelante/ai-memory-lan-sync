from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import threading
from pathlib import Path

from .config import default_config_path, load_config, save_example
from .sync import SyncEngine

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
    parser.add_argument("--config", type=Path, help="Caminho do config.toml")
    parser.add_argument(
        "--once", action="store_true", help="Executa uma sincronização e sai"
    )
    parser.add_argument(
        "--no-tray", action="store_true", help="Não mostra ícone no tray"
    )
    parser.add_argument(
        "--no-gui", action="store_true", help="Não cria a interface gráfica"
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="Abre o painel ao iniciar",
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

    use_gui = not args.no_gui and not os.environ.get("AI_MEMORY_LAN_SYNC_NO_GUI")
    use_tray = (
        config.tray.enabled
        and not args.no_tray
        and not os.environ.get("AI_MEMORY_LAN_SYNC_NO_TRAY")
    )

    if use_gui or use_tray:
        return _run_with_ui(engine, args, use_gui=use_gui, use_tray=use_tray)

    return _run_headless(engine, args)


def _run_headless(engine: SyncEngine, args) -> int:
    import time

    stop = threading.Event()

    def handle_stop(*_a) -> None:
        log.info("encerrando…")
        stop.set()

    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    log.info(
        "sync headless a cada %ss | remoto=%s | local=%s",
        engine.config.sync.interval_seconds,
        engine.config.remote.base_url,
        engine.config.local.base_url,
    )
    engine.sync_once()
    while not stop.wait(engine.config.sync.interval_seconds):
        try:
            engine.reload(load_config(args.config))
        except Exception as exc:  # noqa: BLE001
            log.warning("não foi possível recarregar config: %s", exc)
        engine.sync_once()
    return 0


def _run_with_ui(engine: SyncEngine, args, *, use_gui: bool, use_tray: bool) -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk

    import dbus.mainloop.glib

    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)

    panel = None
    tray = None
    sync_source = None
    icon = icon_path()

    def open_panel() -> None:
        log.info("tray Activate → abrir painel")
        if panel is not None:
            panel.show()
        else:
            log.warning("painel gráfico não disponível")

    def do_sync_async() -> None:
        def worker() -> None:
            stats = engine.sync_once()
            if panel is not None:
                GLib.idle_add(panel.refresh_status, stats)
            if tray is not None:
                GLib.idle_add(tray.update_tooltip, engine.config.tray.tooltip)

        threading.Thread(target=worker, name="bg-sync", daemon=True).start()

    def quit_app(*_a) -> None:
        log.info("encerrando…")
        Gtk.main_quit()

    signal.signal(signal.SIGINT, quit_app)
    signal.signal(signal.SIGTERM, quit_app)

    if use_gui:
        from .gui import SyncPanel

        panel = SyncPanel(
            engine=engine,
            icon_file=icon,
            on_quit=quit_app,
            config_path_hint=engine.config.path,
        )
        engine.on_stats = lambda stats: GLib.idle_add(panel.refresh_status, stats)

    if use_tray:
        from .tray_sni import StatusNotifierTray

        tray = StatusNotifierTray(
            icon_path=icon,
            tooltip=engine.config.tray.tooltip,
            on_activate=open_panel if panel else do_sync_async,
            on_sync=lambda: panel.start_sync() if panel else do_sync_async(),
            on_quit=quit_app,
            status_text=lambda: engine.last_stats.summary(),
        )
        if not tray.attach():
            tray = None
        else:
            log.info("tray iniciado com ícone %s", icon)

    def schedule_sync() -> None:
        nonlocal sync_source

        def tick() -> bool:
            # recarrega config do disco (salvo pelo painel)
            try:
                engine.reload(load_config(args.config))
            except Exception as exc:  # noqa: BLE001
                log.warning("não foi possível recarregar config: %s", exc)
            do_sync_async()
            # reprograma com intervalo atual
            schedule_sync()
            return False

        if sync_source is not None:
            GLib.source_remove(sync_source)
        interval_ms = max(5, engine.config.sync.interval_seconds) * 1000
        sync_source = GLib.timeout_add(interval_ms, tick)

    log.info(
        "sync a cada %ss | remoto=%s | local=%s",
        engine.config.sync.interval_seconds,
        engine.config.remote.base_url,
        engine.config.local.base_url,
    )

    # primeira sync + agenda
    do_sync_async()
    schedule_sync()

    if args.show and panel is not None:
        panel.show()

    Gtk.main()
    return 0
