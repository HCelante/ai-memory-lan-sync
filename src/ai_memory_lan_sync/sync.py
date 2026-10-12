from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from .client import AiMemoryClient, AiMemoryHttpError
from .config import AppConfig

log = logging.getLogger(__name__)


@dataclass
class SyncStats:
    scanned: int = 0
    copied: int = 0
    skipped_exists: int = 0
    skipped_same: int = 0
    updated: int = 0
    errors: int = 0
    message: str = ""
    finished_at: str = ""
    details: list[str] = field(default_factory=list)

    def summary(self) -> str:
        if self.message:
            return self.message
        return (
            f"copiadas={self.copied} atualizadas={self.updated} "
            f"já existiam={self.skipped_exists} erros={self.errors} "
            f"varridas={self.scanned}"
        )


class SyncEngine:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._lock = threading.Lock()
        self._running = False
        self.last_stats = SyncStats(message="ainda não sincronizou")
        self.on_stats: Callable[[SyncStats], None] | None = None

    def reload(self, config: AppConfig) -> None:
        self.config = config

    def sync_once(self) -> SyncStats:
        with self._lock:
            if self._running:
                stats = SyncStats(message="sync já em andamento")
                self._emit(stats)
                return stats
            self._running = True

        try:
            stats = self._do_sync()
        finally:
            with self._lock:
                self._running = False

        self.last_stats = stats
        self._emit(stats)
        return stats

    def _emit(self, stats: SyncStats) -> None:
        if self.on_stats:
            try:
                self.on_stats(stats)
            except Exception:  # noqa: BLE001
                log.exception("on_stats callback failed")

    def _do_sync(self) -> SyncStats:
        cfg = self.config
        stats = SyncStats()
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

        try:
            workspaces = remote.list_workspaces()
        except AiMemoryHttpError as exc:
            stats.errors += 1
            stats.message = f"falha ao listar workspaces remotos: {exc}"
            stats.finished_at = _now()
            log.error(stats.message)
            return stats

        if not local.health():
            stats.errors += 1
            stats.message = f"AI Memory local inacessível em {cfg.local.base_url}"
            stats.finished_at = _now()
            log.error(stats.message)
            return stats

        for ws_item in workspaces:
            workspace = str(ws_item.get("workspace_name") or ws_item.get("name") or "")
            if not workspace:
                continue
            try:
                projects = remote.list_projects(workspace)
            except AiMemoryHttpError as exc:
                stats.errors += 1
                stats.details.append(f"projects {workspace}: {exc}")
                log.warning("projects %s: %s", workspace, exc)
                continue

            for proj_item in projects:
                project = str(
                    proj_item.get("project_name")
                    or proj_item.get("name")
                    or proj_item.get("project")
                    or ""
                )
                if not project:
                    continue
                try:
                    pages = remote.list_pages(workspace, project)
                except AiMemoryHttpError as exc:
                    stats.errors += 1
                    stats.details.append(f"pages {workspace}/{project}: {exc}")
                    log.warning("pages %s/%s: %s", workspace, project, exc)
                    continue

                for page_meta in pages:
                    path = str(page_meta.get("path") or "")
                    if not path:
                        continue
                    stats.scanned += 1
                    try:
                        self._sync_page(
                            remote,
                            local,
                            workspace,
                            project,
                            path,
                            page_meta,
                            stats,
                        )
                    except Exception as exc:  # noqa: BLE001
                        stats.errors += 1
                        stats.details.append(f"{workspace}/{project}/{path}: {exc}")
                        log.exception(
                            "erro sync %s/%s/%s", workspace, project, path
                        )

        stats.finished_at = _now()
        stats.message = stats.summary()
        log.info("sync concluído: %s", stats.message)
        return stats

    def _sync_page(
        self,
        remote: AiMemoryClient,
        local: AiMemoryClient,
        workspace: str,
        project: str,
        path: str,
        page_meta: dict,
        stats: SyncStats,
    ) -> None:
        local_page = local.get_page(workspace, project, path)
        remote_updated = str(page_meta.get("updated_at") or "")

        if local_page is not None and not self.config.sync.overwrite_older:
            stats.skipped_exists += 1
            return

        if local_page is not None and self.config.sync.overwrite_older:
            local_updated = str(local_page.get("updated_at") or "")
            if not _is_newer(remote_updated, local_updated):
                stats.skipped_same += 1
                return

        remote_page = remote.get_page(workspace, project, path)
        if remote_page is None:
            stats.errors += 1
            stats.details.append(f"remoto sumiu: {workspace}/{project}/{path}")
            return

        body = remote_page.get("body_markdown")
        if body is None:
            body = remote_page.get("body") or ""
        title = remote_page.get("title") or page_meta.get("title")

        local.write_page(
            workspace=workspace,
            project=project,
            path=path,
            body=str(body),
            title=str(title) if title else None,
        )

        if local_page is None:
            stats.copied += 1
            log.info("copiada %s/%s/%s", workspace, project, path)
        else:
            stats.updated += 1
            log.info("atualizada %s/%s/%s", workspace, project, path)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_newer(remote_ts: str, local_ts: str) -> bool:
    if not remote_ts:
        return False
    if not local_ts:
        return True
    try:
        r = datetime.fromisoformat(remote_ts.replace("Z", "+00:00"))
        l = datetime.fromisoformat(local_ts.replace("Z", "+00:00"))
        return r > l
    except ValueError:
        return remote_ts > local_ts
