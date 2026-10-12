from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .client import AiMemoryClient, AiMemoryHttpError
from .hermes_apply import (
    apply_hermes_ai_memory,
    default_hermes_home,
    project_agents_hermes,
)

try:
    import yaml
except ImportError as exc:  # pragma: no cover
    raise SystemExit("PyYAML é necessário") from exc

log = logging.getLogger(__name__)

# Escopo dedicado no AI Memory — aparece no sync entre máquinas
HERMES_WORKSPACE = "default"
HERMES_PROJECT = "hermes"
HERMES_PAGES = (
    ("hermes/README.md", "README.md", "Hermes ↔ AI Memory (índice)"),
    ("hermes/mcp_servers.yaml", "mcp_servers.yaml", "Hermes MCP servers (ai-memory)"),
    ("hermes/hooks.yaml", "hooks.yaml", "Hermes hooks (ai-memory)"),
    ("hermes/SKILL.md", "SKILL.md", "Hermes skill ai-memory"),
    ("hermes/HOW_TO_APPLY.md", None, "Como aplicar Hermes a partir do AI Memory"),
)

# Arquivos de profile publicados (nunca .env / auth.json / caches)
PROFILE_FILES = (
    ("config.yaml", "config"),
    ("memories/MEMORY.md", "MEMORY"),
    ("memories/USER.md", "USER"),
)


HOW_TO_APPLY = """# Como aplicar a config Hermes a partir do AI Memory

Esta página (e as irmãs em `hermes/*` e `hermes/profiles/*`) vivem no AI Memory
para o **lan-sync** copiá-las entre máquinas. O diretório `~/.hermes` **não**
é sincronizado sozinho.

Não entram no store: `.env`, `auth.json`, caches, logs.

## Nesta máquina (depois do sync)

```bash
cd ~/Documentos/ai-memory-lan-sync
./scripts/apply-hermes-from-ai-memory.sh
```

## Publicar de novo

```bash
./scripts/publish-hermes-to-ai-memory.sh
```

Escopo: workspace `default` / project `hermes` /
`hermes/*` + `hermes/profiles/<nome>/config.yaml` (+ MEMORY/USER se existirem).
"""


@dataclass
class HermesMemoryResult:
    written: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    message: str = ""

    def summary(self) -> str:
        if self.message:
            return self.message
        return f"páginas={len(self.written)} erros={len(self.errors)}"


def _write(
    client: AiMemoryClient,
    result: HermesMemoryResult,
    path: str,
    body: str,
    title: str,
) -> None:
    if not body.endswith("\n"):
        body += "\n"
    try:
        client.write_page(
            workspace=HERMES_WORKSPACE,
            project=HERMES_PROJECT,
            path=path,
            body=body,
            title=title,
        )
        result.written.append(f"{HERMES_WORKSPACE}/{HERMES_PROJECT}/{path}")
        log.info("publicada %s", path)
    except AiMemoryHttpError as exc:
        result.errors.append(f"{path}: {exc}")
        log.error("falha ao publicar %s: %s", path, exc)


def _sanitize_profile_config(raw: str) -> str:
    """Remove headers Authorization de mcp_servers; mantém o restante."""
    data = yaml.safe_load(raw)
    if not isinstance(data, dict):
        return raw if raw.endswith("\n") else raw + "\n"
    servers = data.get("mcp_servers")
    if isinstance(servers, dict):
        for _name, entry in servers.items():
            if isinstance(entry, dict) and "headers" in entry:
                headers = entry.get("headers")
                if isinstance(headers, dict):
                    headers = {
                        k: v
                        for k, v in headers.items()
                        if not re.search(r"authorization", str(k), re.I)
                    }
                    if headers:
                        entry["headers"] = headers
                    else:
                        entry.pop("headers", None)
    return yaml.safe_dump(
        data, allow_unicode=True, default_flow_style=False, sort_keys=False
    )


def publish_hermes_pack_to_memory(
    *,
    base_url: str = "http://127.0.0.1:49374",
    auth_token: str = "",
    agents_dir: Path | None = None,
    hermes_home: Path | None = None,
    include_profiles: bool = True,
    timeout: float = 30.0,
) -> HermesMemoryResult:
    """Grava o pack agents/hermes (+ profiles) no AI Memory (default/hermes)."""
    agents = agents_dir or project_agents_hermes()
    home = hermes_home or default_hermes_home()
    client = AiMemoryClient(
        base_url, auth_token=auth_token, timeout=timeout, label="local"
    )
    result = HermesMemoryResult()

    for path, filename, title in HERMES_PAGES:
        if filename is None:
            body = HOW_TO_APPLY
        else:
            src = agents / filename
            if not src.is_file():
                result.errors.append(f"ausente: {src}")
                continue
            body = src.read_text(encoding="utf-8")
        _write(client, result, path, body, title)

    if include_profiles:
        profiles_result = publish_hermes_profiles_to_memory(
            client=client, hermes_home=home
        )
        result.written.extend(profiles_result.written)
        result.errors.extend(profiles_result.errors)

    result.message = result.summary()
    return result


def publish_hermes_profiles_to_memory(
    *,
    client: AiMemoryClient | None = None,
    base_url: str = "http://127.0.0.1:49374",
    auth_token: str = "",
    hermes_home: Path | None = None,
    timeout: float = 30.0,
) -> HermesMemoryResult:
    """Publica ~/.hermes/profiles/*/config.yaml (+ MEMORY/USER) no AI Memory."""
    home = hermes_home or default_hermes_home()
    if client is None:
        client = AiMemoryClient(
            base_url, auth_token=auth_token, timeout=timeout, label="local"
        )
    result = HermesMemoryResult()
    profiles_dir = home / "profiles"
    if not profiles_dir.is_dir():
        result.errors.append(f"sem profiles em {profiles_dir}")
        result.message = result.summary()
        return result

    names: list[str] = []
    for profile_dir in sorted(p for p in profiles_dir.iterdir() if p.is_dir()):
        name = profile_dir.name
        names.append(name)
        for rel, label in PROFILE_FILES:
            src = profile_dir / rel
            if not src.is_file():
                continue
            raw = src.read_text(encoding="utf-8")
            if rel == "config.yaml":
                body = _sanitize_profile_config(raw)
            else:
                body = raw
            page_path = f"hermes/profiles/{name}/{Path(rel).name}"
            _write(
                client,
                result,
                page_path,
                body,
                f"Hermes profile {name} — {label}",
            )

    index = (
        "# Hermes profiles publicados\n\n"
        "Profiles sincronizáveis via lan-sync (sem `.env` / `auth.json`).\n\n"
        + "\n".join(f"- `{n}` → `hermes/profiles/{n}/config.yaml`" for n in names)
        + "\n\nAplicar: `./scripts/apply-hermes-from-ai-memory.sh`\n"
    )
    _write(client, result, "hermes/profiles/README.md", index, "Hermes profiles (índice)")
    result.message = result.summary()
    return result


def pull_hermes_pack_from_memory(
    *,
    base_url: str = "http://127.0.0.1:49374",
    auth_token: str = "",
    dest_dir: Path | None = None,
    include_profiles: bool = True,
    hermes_home: Path | None = None,
    timeout: float = 30.0,
) -> HermesMemoryResult:
    """Baixa páginas hermes/* do AI Memory para agents/hermes + profiles."""
    dest = dest_dir or project_agents_hermes()
    dest.mkdir(parents=True, exist_ok=True)
    client = AiMemoryClient(
        base_url, auth_token=auth_token, timeout=timeout, label="local"
    )
    result = HermesMemoryResult()

    mapping = {
        "hermes/mcp_servers.yaml": "mcp_servers.yaml",
        "hermes/hooks.yaml": "hooks.yaml",
        "hermes/SKILL.md": "SKILL.md",
        "hermes/README.md": "README.md",
    }

    for page_path, filename in mapping.items():
        try:
            page = client.get_page(HERMES_WORKSPACE, HERMES_PROJECT, page_path)
        except AiMemoryHttpError as exc:
            result.errors.append(f"{page_path}: {exc}")
            continue
        if page is None:
            result.errors.append(f"não encontrada: {page_path}")
            continue
        body = str(page.get("body_markdown") or page.get("body") or "")
        if filename.endswith(".yaml") and "```" in body:
            body = _extract_fenced(body) or body
        out = dest / filename
        out.write_text(body if body.endswith("\n") else body + "\n", encoding="utf-8")
        result.written.append(str(out))

    if include_profiles:
        pr = pull_hermes_profiles_from_memory(
            client=client, hermes_home=hermes_home or default_hermes_home()
        )
        result.written.extend(pr.written)
        result.errors.extend(pr.errors)

    result.message = result.summary()
    return result


def pull_hermes_profiles_from_memory(
    *,
    client: AiMemoryClient | None = None,
    base_url: str = "http://127.0.0.1:49374",
    auth_token: str = "",
    hermes_home: Path | None = None,
    timeout: float = 30.0,
) -> HermesMemoryResult:
    """Baixa hermes/profiles/* para ~/.hermes/profiles/<nome>/."""
    home = hermes_home or default_hermes_home()
    if client is None:
        client = AiMemoryClient(
            base_url, auth_token=auth_token, timeout=timeout, label="local"
        )
    result = HermesMemoryResult()
    try:
        pages = client.list_pages(HERMES_WORKSPACE, HERMES_PROJECT)
    except AiMemoryHttpError as exc:
        result.errors.append(f"list profiles: {exc}")
        result.message = result.summary()
        return result

    for meta in pages:
        path = str(meta.get("path") or "")
        if not path.startswith("hermes/profiles/") or path.endswith("README.md"):
            continue
        # hermes/profiles/<name>/<file>
        parts = path.split("/")
        if len(parts) < 4:
            continue
        name, filename = parts[2], parts[3]
        if filename == "config.yaml":
            dest = home / "profiles" / name / "config.yaml"
        elif filename in ("MEMORY.md", "USER.md"):
            dest = home / "profiles" / name / "memories" / filename
        else:
            continue
        page = client.get_page(HERMES_WORKSPACE, HERMES_PROJECT, path)
        if page is None:
            result.errors.append(f"não encontrada: {path}")
            continue
        body = str(page.get("body_markdown") or page.get("body") or "")
        dest.parent.mkdir(parents=True, exist_ok=True)
        # backup se existir
        if dest.is_file():
            from datetime import datetime, timezone

            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            bak = dest.with_name(f"{dest.name}.bak-{stamp}")
            bak.write_text(dest.read_text(encoding="utf-8"), encoding="utf-8")
        dest.write_text(body if body.endswith("\n") else body + "\n", encoding="utf-8")
        result.written.append(str(dest))

    result.message = result.summary()
    return result


def apply_hermes_from_memory(
    *,
    base_url: str = "http://127.0.0.1:49374",
    auth_token: str = "",
    mcp_url: str | None = None,
    include_profiles: bool = True,
    include_hooks: bool = True,
) -> tuple[HermesMemoryResult, object]:
    """Pull do AI Memory + apply MCP/hooks/skill em ~/.hermes (+ profiles)."""
    pull = pull_hermes_pack_from_memory(
        base_url=base_url,
        auth_token=auth_token,
        include_profiles=include_profiles,
    )
    if pull.errors and not pull.written:
        return pull, None
    url = mcp_url or (base_url.rstrip("/") + "/mcp")
    # MCP merge nos profiles já baixados (garante ai-memory url)
    applied = apply_hermes_ai_memory(
        mcp_url=url,
        include_profiles=include_profiles,
        include_hooks=include_hooks,
        include_skill=True,
    )
    return pull, applied


def _extract_fenced(text: str) -> str | None:
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip().startswith("```"):
            if start is None:
                start = i + 1
            else:
                return "\n".join(lines[start:i]) + "\n"
    return None
