from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from .client import AiMemoryClient, AiMemoryHttpError
from .hermes_apply import apply_hermes_ai_memory, project_agents_hermes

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


HOW_TO_APPLY = """# Como aplicar a config Hermes a partir do AI Memory

Esta página (e as irmãs em `hermes/*`) vivem no AI Memory para o **lan-sync**
copiá-las entre máquinas. O diretório `~/.hermes` **não** é sincronizado sozinho.

## Nesta máquina (depois do sync)

```bash
cd ~/Documentos/ai-memory-lan-sync   # ou onde clonou o repo
./scripts/apply-hermes-from-ai-memory.sh
```

Ou no painel: **Hermes / AI Memory** → **Baixar do AI Memory e aplicar**.

## Publicar de novo (máquina que edita a config)

```bash
./scripts/publish-hermes-to-ai-memory.sh
```

Escopo no store: workspace `default` / project `hermes` / paths `hermes/*`.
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


def publish_hermes_pack_to_memory(
    *,
    base_url: str = "http://127.0.0.1:49374",
    auth_token: str = "",
    agents_dir: Path | None = None,
    timeout: float = 30.0,
) -> HermesMemoryResult:
    """Grava o pack agents/hermes no AI Memory (default/hermes)."""
    agents = agents_dir or project_agents_hermes()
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
            # YAML/skill raw — round-trip limpo no apply-from-memory
            body = src.read_text(encoding="utf-8")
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
            log.info("publicada %s/%s/%s", HERMES_WORKSPACE, HERMES_PROJECT, path)
        except AiMemoryHttpError as exc:
            result.errors.append(f"{path}: {exc}")
            log.error("falha ao publicar %s: %s", path, exc)

    result.message = result.summary()
    return result


def pull_hermes_pack_from_memory(
    *,
    base_url: str = "http://127.0.0.1:49374",
    auth_token: str = "",
    dest_dir: Path | None = None,
    timeout: float = 30.0,
) -> HermesMemoryResult:
    """Baixa páginas hermes/* do AI Memory para agents/hermes (ou dest)."""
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
        # Se publicamos yaml dentro de fence, extrai
        if filename.endswith(".yaml") and "```" in body:
            body = _extract_fenced(body) or body
        out = dest / filename
        out.write_text(body if body.endswith("\n") else body + "\n", encoding="utf-8")
        result.written.append(str(out))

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
    """Pull do AI Memory + apply em ~/.hermes."""
    pull = pull_hermes_pack_from_memory(base_url=base_url, auth_token=auth_token)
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
