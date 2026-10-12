from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Callable

from .client import AiMemoryClient
from .config import AppConfig, LocalConfig, RemoteConfig, SyncConfig, TrayConfig, save_config
from .sync import SyncEngine, SyncStats

log = logging.getLogger(__name__)


class SyncPanel:
    """Painel GTK do AI Memory LAN Sync."""

    def __init__(
        self,
        *,
        engine: SyncEngine,
        icon_file: Path,
        on_quit: Callable[[], None],
        config_path_hint: Path | None = None,
    ) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import GdkPixbuf, GLib, Gtk

        self._Gtk = Gtk
        self._GLib = GLib
        self._engine = engine
        self._on_quit = on_quit
        self._config_path_hint = config_path_hint
        self._syncing = False

        self.window = Gtk.Window(title="AI Memory LAN Sync")
        self.window.set_default_size(540, 720)
        self.window.set_border_width(0)
        self.window.connect("delete-event", self._on_delete)

        if icon_file.is_file():
            try:
                self.window.set_icon_from_file(str(icon_file))
                self._pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_size(
                    str(icon_file), 72, 72
                )
            except Exception:  # noqa: BLE001
                self._pixbuf = None
        else:
            self._pixbuf = None

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.window.add(root)

        # Header
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        header.set_margin_top(18)
        header.set_margin_bottom(12)
        header.set_margin_start(18)
        header.set_margin_end(18)
        root.pack_start(header, False, False, 0)

        if self._pixbuf is not None:
            img = Gtk.Image.new_from_pixbuf(self._pixbuf)
            header.pack_start(img, False, False, 0)

        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title = Gtk.Label(label="AI Memory LAN Sync")
        title.set_xalign(0)
        title.get_style_context().add_class("title")
        try:
            title.set_markup('<span size="x-large" weight="bold">AI Memory LAN Sync</span>')
        except Exception:  # noqa: BLE001
            pass
        subtitle = Gtk.Label(
            label="Copia páginas remotas que ainda não existem no local"
        )
        subtitle.set_xalign(0)
        subtitle.set_opacity(0.75)
        titles.pack_start(title, False, False, 0)
        titles.pack_start(subtitle, False, False, 0)
        header.pack_start(titles, True, True, 0)

        root.pack_start(Gtk.Separator(), False, False, 0)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body.set_margin_top(16)
        body.set_margin_bottom(16)
        body.set_margin_start(18)
        body.set_margin_end(18)
        root.pack_start(body, True, True, 0)

        # Remoto
        body.pack_start(self._section_label("Remoto (origem)"), False, False, 0)
        grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        body.pack_start(grid, False, False, 0)

        self.host_entry = Gtk.Entry()
        self.host_entry.set_placeholder_text("192.168.18.10")
        self.port_spin = Gtk.SpinButton.new_with_range(1, 65535, 1)
        self.port_spin.set_value(49374)

        grid.attach(Gtk.Label(label="IP / host", xalign=0), 0, 0, 1, 1)
        grid.attach(self.host_entry, 1, 0, 1, 1)
        grid.attach(Gtk.Label(label="Porta", xalign=0), 0, 1, 1, 1)
        grid.attach(self.port_spin, 1, 1, 1, 1)
        self.host_entry.set_hexpand(True)

        # Local
        body.pack_start(self._section_label("Local (destino)"), False, False, 0)
        self.local_entry = Gtk.Entry()
        self.local_entry.set_placeholder_text("http://127.0.0.1:49374")
        body.pack_start(self.local_entry, False, False, 0)

        # Sync options
        body.pack_start(self._section_label("Sincronização"), False, False, 0)
        opts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        body.pack_start(opts, False, False, 0)

        opts.pack_start(Gtk.Label(label="Intervalo (s)", xalign=0), False, False, 0)
        self.interval_spin = Gtk.SpinButton.new_with_range(5, 3600, 5)
        self.interval_spin.set_value(60)
        opts.pack_start(self.interval_spin, False, False, 0)

        self.overwrite_check = Gtk.CheckButton(
            label="Atualizar se o remoto for mais novo"
        )
        opts.pack_start(self.overwrite_check, False, False, 0)

        # Actions
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        body.pack_start(actions, False, False, 0)

        self.save_btn = Gtk.Button(label="Salvar config")
        self.save_btn.connect("clicked", self._on_save)
        actions.pack_start(self.save_btn, False, False, 0)

        self.sync_btn = Gtk.Button(label="Sincronizar agora")
        self.sync_btn.get_style_context().add_class("suggested-action")
        self.sync_btn.connect("clicked", self._on_sync_clicked)
        actions.pack_start(self.sync_btn, False, False, 0)

        self.test_btn = Gtk.Button(label="Testar conexão")
        self.test_btn.connect("clicked", self._on_test)
        actions.pack_start(self.test_btn, False, False, 0)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        actions.pack_start(spacer, True, True, 0)

        quit_btn = Gtk.Button(label="Encerrar serviço")
        quit_btn.connect("clicked", lambda *_: self._on_quit())
        actions.pack_end(quit_btn, False, False, 0)

        # Hermes
        body.pack_start(self._section_label("Hermes / AI Memory"), False, False, 0)
        hermes_help = Gtk.Label(
            label="Mesma config MCP+hooks+skill nas outras máquinas (agents/hermes/)",
            xalign=0,
        )
        hermes_help.set_opacity(0.75)
        hermes_help.set_line_wrap(True)
        body.pack_start(hermes_help, False, False, 0)

        hermes_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        body.pack_start(hermes_grid, False, False, 0)
        hermes_grid.attach(Gtk.Label(label="MCP URL", xalign=0), 0, 0, 1, 1)
        self.hermes_url_entry = Gtk.Entry()
        self.hermes_url_entry.set_placeholder_text("http://127.0.0.1:49374/mcp")
        self.hermes_url_entry.set_hexpand(True)
        hermes_grid.attach(self.hermes_url_entry, 1, 0, 1, 1)

        hermes_opts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        body.pack_start(hermes_opts, False, False, 0)
        self.hermes_profiles_check = Gtk.CheckButton(label="Aplicar em todos os profiles")
        self.hermes_profiles_check.set_active(True)
        self.hermes_hooks_check = Gtk.CheckButton(label="Incluir hooks")
        self.hermes_hooks_check.set_active(True)
        hermes_opts.pack_start(self.hermes_profiles_check, False, False, 0)
        hermes_opts.pack_start(self.hermes_hooks_check, False, False, 0)

        hermes_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        body.pack_start(hermes_actions, False, False, 0)
        self.hermes_publish_btn = Gtk.Button(label="Publicar no AI Memory")
        self.hermes_publish_btn.connect("clicked", self._on_hermes_publish)
        hermes_actions.pack_start(self.hermes_publish_btn, False, False, 0)
        self.hermes_from_mem_btn = Gtk.Button(label="Baixar do AI Memory e aplicar")
        self.hermes_from_mem_btn.connect("clicked", self._on_hermes_from_memory)
        hermes_actions.pack_start(self.hermes_from_mem_btn, False, False, 0)
        self.hermes_apply_btn = Gtk.Button(label="Aplicar local → ~/.hermes")
        self.hermes_apply_btn.connect("clicked", self._on_hermes_apply)
        hermes_actions.pack_start(self.hermes_apply_btn, False, False, 0)
        self.hermes_refresh_btn = Gtk.Button(label="Status")
        self.hermes_refresh_btn.connect("clicked", lambda *_: self.refresh_hermes_status())
        hermes_actions.pack_start(self.hermes_refresh_btn, False, False, 0)

        self.hermes_status = Gtk.Label(label="Hermes: —", xalign=0)
        self.hermes_status.set_line_wrap(True)
        body.pack_start(self.hermes_status, False, False, 0)

        # Status
        body.pack_start(self._section_label("Status"), False, False, 0)
        self.status_remote = Gtk.Label(label="Remoto: —", xalign=0)
        self.status_local = Gtk.Label(label="Local: —", xalign=0)
        self.status_last = Gtk.Label(label="Última sync: ainda não sincronizou", xalign=0)
        self.status_last.set_line_wrap(True)
        for w in (self.status_remote, self.status_local, self.status_last):
            body.pack_start(w, False, False, 0)

        self.details = Gtk.TextView()
        self.details.set_editable(False)
        self.details.set_cursor_visible(False)
        self.details.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_height(140)
        scroll.add(self.details)
        body.pack_start(scroll, True, True, 0)

        self._toast = Gtk.Label(xalign=0)
        self._toast.set_opacity(0.8)
        body.pack_start(self._toast, False, False, 0)

        self.load_from_config(engine.config)
        self.refresh_status(engine.last_stats)
        self.refresh_hermes_status()

        # Realiza widgets uma vez (Wayland/COSMIC) e esconde até o clique no tray
        self.window.show_all()
        self.window.hide()

    def _section_label(self, text: str):
        lbl = self._Gtk.Label(label=text)
        lbl.set_xalign(0)
        try:
            lbl.set_markup(f"<b>{text}</b>")
        except Exception:  # noqa: BLE001
            pass
        return lbl

    def load_from_config(self, config: AppConfig) -> None:
        self.host_entry.set_text(config.remote.host)
        self.port_spin.set_value(config.remote.port)
        self.local_entry.set_text(config.local.base_url)
        self.interval_spin.set_value(config.sync.interval_seconds)
        self.overwrite_check.set_active(config.sync.overwrite_older)
        mcp = config.local.base_url.rstrip("/") + "/mcp"
        self.hermes_url_entry.set_text(mcp)

    def build_config_from_form(self) -> AppConfig:
        current = self._engine.config
        host = self.host_entry.get_text().strip()
        if not host:
            raise ValueError("Informe o IP/host remoto")
        path = current.path
        if self._config_path_hint is not None:
            path = self._config_path_hint
        return AppConfig(
            remote=RemoteConfig(
                host=host,
                port=int(self.port_spin.get_value()),
                auth_token=current.remote.auth_token,
            ),
            local=LocalConfig(
                base_url=self.local_entry.get_text().strip().rstrip("/")
                or "http://127.0.0.1:49374",
                auth_token=current.local.auth_token,
            ),
            sync=SyncConfig(
                interval_seconds=int(self.interval_spin.get_value()),
                overwrite_older=self.overwrite_check.get_active(),
                timeout_seconds=current.sync.timeout_seconds,
            ),
            tray=TrayConfig(
                enabled=current.tray.enabled,
                tooltip=current.tray.tooltip,
            ),
            path=path,
        )

    def show(self) -> None:
        def _show() -> bool:
            log.info("abrindo painel gráfico")
            self.window.show_all()
            self.window.deiconify()
            self.window.present()
            try:
                self.window.set_keep_above(True)
                self._GLib.timeout_add(300, lambda: self.window.set_keep_above(False) or False)
            except Exception:  # noqa: BLE001
                pass
            return False

        self._GLib.idle_add(_show)

    def hide(self) -> None:
        self._GLib.idle_add(self.window.hide)

    def _on_delete(self, *_args):
        self.window.hide()
        return True  # não destrói — volta ao tray

    def _set_toast(self, text: str) -> None:
        self._toast.set_text(text)

    def _on_save(self, *_args) -> None:
        try:
            cfg = self.build_config_from_form()
            save_config(cfg)
            self._engine.reload(cfg)
            self._set_toast(f"Salvo em {cfg.path}")
            log.info("config salva em %s", cfg.path)
        except Exception as exc:  # noqa: BLE001
            self._set_toast(f"Erro ao salvar: {exc}")
            log.exception("save failed")

    def _on_sync_clicked(self, *_args) -> None:
        self.start_sync()

    def start_sync(self) -> None:
        if self._syncing:
            self._set_toast("Sync já em andamento…")
            return
        self._syncing = True
        self.sync_btn.set_sensitive(False)
        self._set_toast("Sincronizando…")

        def worker() -> None:
            try:
                # aplica formulário sem exigir salvar
                try:
                    cfg = self.build_config_from_form()
                    self._engine.reload(cfg)
                except Exception as exc:  # noqa: BLE001
                    log.warning("form inválido na sync: %s", exc)
                stats = self._engine.sync_once()
            except Exception as exc:  # noqa: BLE001
                stats = SyncStats(message=f"erro: {exc}", errors=1)
                log.exception("sync failed")
            self._GLib.idle_add(self._after_sync, stats)

        threading.Thread(target=worker, name="gui-sync", daemon=True).start()

    def _after_sync(self, stats: SyncStats) -> bool:
        self._syncing = False
        self.sync_btn.set_sensitive(True)
        self.refresh_status(stats)
        self._set_toast(stats.summary())
        return False

    def refresh_status(self, stats: SyncStats | None = None) -> None:
        if stats is None:
            stats = self._engine.last_stats
        finished = stats.finished_at or "—"
        self.status_last.set_text(f"Última sync ({finished}): {stats.summary()}")
        buf = self.details.get_buffer()
        if stats.details:
            buf.set_text("\n".join(stats.details[:40]))
        else:
            buf.set_text(stats.summary())

    def _on_test(self, *_args) -> None:
        try:
            cfg = self.build_config_from_form()
        except Exception as exc:  # noqa: BLE001
            self._set_toast(str(exc))
            return

        self.test_btn.set_sensitive(False)
        self._set_toast("Testando…")

        def worker() -> None:
            remote = AiMemoryClient(
                cfg.remote.base_url,
                auth_token=cfg.remote.auth_token,
                timeout=cfg.sync.timeout_seconds,
                label="remote",
            )
            local = AiMemoryClient(
                cfg.local.base_url,
                auth_token=cfg.local.auth_token,
                timeout=cfg.sync.timeout_seconds,
                label="local",
            )
            r_ok = remote.health()
            l_ok = local.health()
            self._GLib.idle_add(self._after_test, r_ok, l_ok, cfg)

        threading.Thread(target=worker, name="gui-test", daemon=True).start()

    def _after_test(self, remote_ok: bool, local_ok: bool, cfg: AppConfig) -> bool:
        self.test_btn.set_sensitive(True)
        self.status_remote.set_text(
            f"Remoto: {'OK' if remote_ok else 'FALHA'} — {cfg.remote.base_url}"
        )
        self.status_local.set_text(
            f"Local: {'OK' if local_ok else 'FALHA'} — {cfg.local.base_url}"
        )
        if remote_ok and local_ok:
            self._set_toast("Conexões OK")
        else:
            self._set_toast("Falha em uma ou ambas as conexões")
        return False

    def refresh_hermes_status(self) -> None:
        try:
            from .hermes_apply import read_hermes_ai_memory_status

            st = read_hermes_ai_memory_status()
        except Exception as exc:  # noqa: BLE001
            self.hermes_status.set_text(f"Hermes: erro — {exc}")
            return
        url = st.get("root_url") or "não configurado"
        enabled = st.get("root_enabled")
        skill = "sim" if st.get("skill_installed") else "não"
        n_prof = len(st.get("profiles") or [])
        self.hermes_status.set_text(
            f"Hermes MCP: {url} (enabled={enabled}) | skill={skill} | profiles={n_prof}"
        )

    def _on_hermes_apply(self, *_args) -> None:
        url = self.hermes_url_entry.get_text().strip()
        if not url:
            self._set_toast("Informe a MCP URL do Hermes")
            return
        self.hermes_apply_btn.set_sensitive(False)
        self._set_toast("Aplicando config no Hermes…")

        include_profiles = self.hermes_profiles_check.get_active()
        include_hooks = self.hermes_hooks_check.get_active()

        def worker() -> None:
            try:
                from .hermes_apply import apply_hermes_ai_memory

                result = apply_hermes_ai_memory(
                    mcp_url=url,
                    include_profiles=include_profiles,
                    include_hooks=include_hooks,
                    include_skill=True,
                )
                msg = result.summary()
            except Exception as exc:  # noqa: BLE001
                msg = f"erro Hermes: {exc}"
                log.exception("hermes apply failed")
            self._GLib.idle_add(self._after_hermes_apply, msg)

        threading.Thread(target=worker, name="hermes-apply", daemon=True).start()

    def _after_hermes_apply(self, msg: str) -> bool:
        self.hermes_apply_btn.set_sensitive(True)
        self.refresh_hermes_status()
        self._set_toast(msg + " — reinicie a sessão do Hermes")
        return False

    def _on_hermes_publish(self, *_args) -> None:
        try:
            cfg = self.build_config_from_form()
        except Exception as exc:  # noqa: BLE001
            self._set_toast(str(exc))
            return
        self.hermes_publish_btn.set_sensitive(False)
        self._set_toast("Publicando Hermes no AI Memory…")

        def worker() -> None:
            try:
                from .hermes_memory import publish_hermes_pack_to_memory

                r = publish_hermes_pack_to_memory(
                    base_url=cfg.local.base_url,
                    auth_token=cfg.local.auth_token,
                )
                msg = r.summary()
                if r.errors:
                    msg += " | " + "; ".join(r.errors[:3])
            except Exception as exc:  # noqa: BLE001
                msg = f"erro publicar: {exc}"
                log.exception("hermes publish failed")
            self._GLib.idle_add(self._after_hermes_publish, msg)

        threading.Thread(target=worker, name="hermes-publish", daemon=True).start()

    def _after_hermes_publish(self, msg: str) -> bool:
        self.hermes_publish_btn.set_sensitive(True)
        self._set_toast(msg + " — outra máquina: sync + Baixar do AI Memory")
        return False

    def _on_hermes_from_memory(self, *_args) -> None:
        try:
            cfg = self.build_config_from_form()
        except Exception as exc:  # noqa: BLE001
            self._set_toast(str(exc))
            return
        self.hermes_from_mem_btn.set_sensitive(False)
        self._set_toast("Baixando Hermes do AI Memory…")
        url = self.hermes_url_entry.get_text().strip() or (cfg.local.base_url + "/mcp")
        include_profiles = self.hermes_profiles_check.get_active()
        include_hooks = self.hermes_hooks_check.get_active()

        def worker() -> None:
            try:
                from .hermes_memory import apply_hermes_from_memory

                pull, applied = apply_hermes_from_memory(
                    base_url=cfg.local.base_url,
                    auth_token=cfg.local.auth_token,
                    mcp_url=url,
                    include_profiles=include_profiles,
                    include_hooks=include_hooks,
                    include_skill_packs=True,
                )
                if applied is None:
                    msg = "falha: " + ("; ".join(pull.errors) or pull.summary())
                else:
                    msg = f"pull={pull.summary()} apply={applied.summary()}"
            except Exception as exc:  # noqa: BLE001
                msg = f"erro baixar/aplicar: {exc}"
                log.exception("hermes from memory failed")
            self._GLib.idle_add(self._after_hermes_from_memory, msg)

        threading.Thread(target=worker, name="hermes-from-mem", daemon=True).start()

    def _after_hermes_from_memory(self, msg: str) -> bool:
        self.hermes_from_mem_btn.set_sensitive(True)
        self.refresh_hermes_status()
        self._set_toast(msg + " — reinicie a sessão do Hermes")
        return False
