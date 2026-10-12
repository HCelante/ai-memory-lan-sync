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

Esta página (e as irmãs em `hermes/*`, `hermes/profiles/*`, `hermes/skill-packs/*`)
vivem no AI Memory para o **lan-sync** copiá-las entre máquinas.
O diretório `~/.hermes` **não** é sincronizado sozinho.

Não entram no store: `.env`, `auth.json`, caches, logs, binários.

## Nesta máquina (depois do sync)

```bash
cd ~/Documentos/ai-memory-lan-sync
./scripts/apply-hermes-from-ai-memory.sh
```

## Publicar de novo

```bash
./scripts/publish-hermes-to-ai-memory.sh
```

Escopo: `default` / `hermes` /
`hermes/*` + profiles + skill-packs (manifest + skills).
"""

SKIP_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".mp4",
    ".zip",
    ".tar",
    ".gz",
    ".whl",
    ".pyc",
    ".so",
    ".dylib",
}
MAX_SKILL_FILE_BYTES = 200_000


def _skill_root_kind(target: Path) -> str:
    s = str(target)
    if "/.cursor/skills-cursor/" in s or s.endswith("/.cursor/skills-cursor"):
        return "cursor"
    if "/.agents/skills/" in s or s.endswith("/.agents/skills"):
        return "agents"
    return "agents"


def _skill_install_dir(kind: str, name: str) -> Path:
    if kind == "cursor":
        return Path.home() / ".cursor" / "skills-cursor" / name
    return Path.home() / ".agents" / "skills" / name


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
    include_skill_packs: bool = True,
    timeout: float = 30.0,
) -> HermesMemoryResult:
    """Grava o pack agents/hermes (+ profiles + skill-packs) no AI Memory."""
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

    if include_skill_packs:
        packs_result = publish_hermes_skill_packs_to_memory(
            client=client, hermes_home=home
        )
        result.written.extend(packs_result.written)
        result.errors.extend(packs_result.errors)

    result.message = result.summary()
    return result


def publish_hermes_skill_packs_to_memory(
    *,
    client: AiMemoryClient | None = None,
    base_url: str = "http://127.0.0.1:49374",
    auth_token: str = "",
    hermes_home: Path | None = None,
    timeout: float = 30.0,
) -> HermesMemoryResult:
    """Publica ~/.hermes/skill-packs (manifests + conteúdo das skills apontadas)."""
    home = hermes_home or default_hermes_home()
    if client is None:
        client = AiMemoryClient(
            base_url, auth_token=auth_token, timeout=timeout, label="local"
        )
    result = HermesMemoryResult()
    packs_dir = home / "skill-packs"
    if not packs_dir.is_dir():
        result.errors.append(f"sem skill-packs em {packs_dir}")
        result.message = result.summary()
        return result

    # name -> {root, path}
    unique_skills: dict[str, dict[str, Any]] = {}
    manifests: dict[str, list[dict[str, Any]]] = {}
    missing: list[str] = []

    for profile_dir in sorted(p for p in packs_dir.iterdir() if p.is_dir()):
        profile = profile_dir.name
        entries: list[dict[str, Any]] = []
        for link in sorted(profile_dir.iterdir()):
            if not link.is_symlink():
                continue
            raw_target = Path(link.readlink())
            try:
                target = (
                    raw_target.resolve()
                    if raw_target.is_absolute()
                    else (link.parent / raw_target).resolve()
                )
            except Exception:  # noqa: BLE001
                target = raw_target
            kind = _skill_root_kind(target)
            entry = {
                "name": link.name,
                "root": kind,
                "exists": target.exists(),
            }
            entries.append(entry)
            if not target.exists():
                missing.append(f"{profile}/{link.name} -> {raw_target}")
                continue
            # prefer first seen content
            unique_skills.setdefault(
                link.name,
                {"root": kind, "path": target},
            )
        manifests[profile] = entries
        body = yaml.safe_dump(
            {"profile": profile, "skills": entries},
            allow_unicode=True,
            default_flow_style=False,
            sort_keys=False,
        )
        _write(
            client,
            result,
            f"hermes/skill-packs/{profile}/manifest.yaml",
            body,
            f"Hermes skill-pack {profile} (manifest)",
        )

    # publish unique skill files
    for name, meta in sorted(unique_skills.items()):
        target: Path = meta["path"]
        root_kind = meta["root"]
        files_written = 0
        if target.is_file():
            candidates = [target]
            base = target.parent
        else:
            candidates = [
                f
                for f in target.rglob("*")
                if f.is_file() and not f.is_symlink()
            ]
            base = target
        for f in sorted(candidates):
            if f.suffix.lower() in SKIP_SUFFIXES:
                continue
            if f.name.startswith(".") and f.name not in {"SKILL.md"}:
                # skip dotfiles except we might want none
                continue
            try:
                sz = f.stat().st_size
            except OSError:
                continue
            if sz > MAX_SKILL_FILE_BYTES:
                result.errors.append(f"skip grande: {f} ({sz} bytes)")
                continue
            try:
                text = f.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                result.errors.append(f"skip binário: {f}")
                continue
            rel = f.name if f == target else str(f.relative_to(base)).replace("\\", "/")
            page_path = f"hermes/skill-packs/skills/{name}/{rel}"
            _write(
                client,
                result,
                page_path,
                text,
                f"Hermes skill {name}/{rel}",
            )
            files_written += 1
        # meta page
        meta_body = yaml.safe_dump(
            {
                "name": name,
                "root": root_kind,
                "files": files_written,
            },
            allow_unicode=True,
            default_flow_style=False,
        )
        _write(
            client,
            result,
            f"hermes/skill-packs/skills/{name}/_meta.yaml",
            meta_body,
            f"Hermes skill {name} meta",
        )

    index_lines = [
        "# Hermes skill-packs",
        "",
        "Manifests por profile + conteúdo das skills referenciadas.",
        "",
        "## Profiles",
        "",
    ]
    for profile, entries in manifests.items():
        index_lines.append(f"### `{profile}` ({len(entries)} skills)")
        for e in entries:
            mark = "OK" if e.get("exists") else "MISSING"
            index_lines.append(f"- `{e['name']}` → root=`{e['root']}` ({mark})")
        index_lines.append("")
    if missing:
        index_lines.append("## Symlinks quebrados (não publicados)")
        index_lines.append("")
        for m in missing:
            index_lines.append(f"- `{m}`")
        index_lines.append("")
    index_lines.append("Aplicar: `./scripts/apply-hermes-from-ai-memory.sh`")
    index_lines.append("")
    _write(
        client,
        result,
        "hermes/skill-packs/README.md",
        "\n".join(index_lines),
        "Hermes skill-packs (índice)",
    )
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
    include_skill_packs: bool = True,
    hermes_home: Path | None = None,
    timeout: float = 30.0,
) -> HermesMemoryResult:
    """Baixa páginas hermes/* do AI Memory para agents/hermes + profiles + skill-packs."""
    dest = dest_dir or project_agents_hermes()
    dest.mkdir(parents=True, exist_ok=True)
    home = hermes_home or default_hermes_home()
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
        pr = pull_hermes_profiles_from_memory(client=client, hermes_home=home)
        result.written.extend(pr.written)
        result.errors.extend(pr.errors)

    if include_skill_packs:
        sp = pull_hermes_skill_packs_from_memory(client=client, hermes_home=home)
        result.written.extend(sp.written)
        result.errors.extend(sp.errors)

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


def pull_hermes_skill_packs_from_memory(
    *,
    client: AiMemoryClient | None = None,
    base_url: str = "http://127.0.0.1:49374",
    auth_token: str = "",
    hermes_home: Path | None = None,
    timeout: float = 30.0,
) -> HermesMemoryResult:
    """Restaura skills + symlinks de ~/.hermes/skill-packs a partir do AI Memory."""
    home = hermes_home or default_hermes_home()
    if client is None:
        client = AiMemoryClient(
            base_url, auth_token=auth_token, timeout=timeout, label="local"
        )
    result = HermesMemoryResult()
    try:
        pages = client.list_pages(HERMES_WORKSPACE, HERMES_PROJECT)
    except AiMemoryHttpError as exc:
        result.errors.append(f"list skill-packs: {exc}")
        result.message = result.summary()
        return result

    # 1) skill files
    skill_meta: dict[str, str] = {}  # name -> root kind
    for meta in pages:
        path = str(meta.get("path") or "")
        if path.startswith("hermes/skill-packs/skills/") and path.endswith("/_meta.yaml"):
            page = client.get_page(HERMES_WORKSPACE, HERMES_PROJECT, path)
            if not page:
                continue
            body = str(page.get("body_markdown") or "")
            data = yaml.safe_load(body) or {}
            name = str(data.get("name") or path.split("/")[3])
            skill_meta[name] = str(data.get("root") or "agents")

    for meta in pages:
        path = str(meta.get("path") or "")
        if not path.startswith("hermes/skill-packs/skills/"):
            continue
        if path.endswith("/_meta.yaml") or path.endswith("README.md"):
            continue
        parts = path.split("/")
        # hermes/skill-packs/skills/<name>/<rel...>
        if len(parts) < 5:
            continue
        name = parts[3]
        rel = "/".join(parts[4:])
        root = skill_meta.get(name, "agents")
        dest = _skill_install_dir(root, name) / rel
        page = client.get_page(HERMES_WORKSPACE, HERMES_PROJECT, path)
        if page is None:
            result.errors.append(f"não encontrada: {path}")
            continue
        body = str(page.get("body_markdown") or page.get("body") or "")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(body if body.endswith("\n") else body + "\n", encoding="utf-8")
        result.written.append(str(dest))

    # 2) manifests → symlinks
    packs_root = home / "skill-packs"
    for meta in pages:
        path = str(meta.get("path") or "")
        if not (
            path.startswith("hermes/skill-packs/")
            and path.endswith("/manifest.yaml")
        ):
            continue
        profile = path.split("/")[2]
        page = client.get_page(HERMES_WORKSPACE, HERMES_PROJECT, path)
        if page is None:
            result.errors.append(f"não encontrada: {path}")
            continue
        data = yaml.safe_load(str(page.get("body_markdown") or "")) or {}
        skills = data.get("skills") or []
        profile_dir = packs_root / profile
        profile_dir.mkdir(parents=True, exist_ok=True)
        # limpa symlinks antigos do pack (não apaga dirs reais)
        for old in profile_dir.iterdir():
            if old.is_symlink() or old.is_file():
                old.unlink()
        for entry in skills:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "")
            root = str(entry.get("root") or skill_meta.get(name) or "agents")
            if not name:
                continue
            target = _skill_install_dir(root, name)
            link = profile_dir / name
            if link.exists() or link.is_symlink():
                link.unlink()
            link.symlink_to(target)
            result.written.append(f"{link} -> {target}")

    result.message = result.summary()
    return result


def apply_hermes_from_memory(
    *,
    base_url: str = "http://127.0.0.1:49374",
    auth_token: str = "",
    mcp_url: str | None = None,
    include_profiles: bool = True,
    include_hooks: bool = True,
    include_skill_packs: bool = True,
) -> tuple[HermesMemoryResult, object]:
    """Pull do AI Memory + apply MCP/hooks/skill em ~/.hermes (+ profiles + packs)."""
    pull = pull_hermes_pack_from_memory(
        base_url=base_url,
        auth_token=auth_token,
        include_profiles=include_profiles,
        include_skill_packs=include_skill_packs,
    )
    if pull.errors and not pull.written:
        return pull, None
    url = mcp_url or (base_url.rstrip("/") + "/mcp")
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
