from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        "PyYAML é necessário (python3-yaml ou pip install pyyaml)"
    ) from exc


def project_agents_hermes() -> Path:
    return Path(__file__).resolve().parents[2] / "agents" / "hermes"


def default_hermes_home() -> Path:
    return Path.home() / ".hermes"


@dataclass
class HermesApplyResult:
    updated: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    backups: list[str] = field(default_factory=list)
    message: str = ""

    def summary(self) -> str:
        if self.message:
            return self.message
        return (
            f"atualizados={len(self.updated)} "
            f"ignorados={len(self.skipped)} "
            f"backups={len(self.backups)}"
        )


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _dump_yaml(path: Path, data: dict[str, Any]) -> None:
    text = yaml.safe_dump(
        data,
        allow_unicode=True,
        default_flow_style=False,
        sort_keys=False,
    )
    path.write_text(text, encoding="utf-8")


def _backup(path: Path) -> Path | None:
    if not path.is_file():
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = path.with_name(f"{path.name}.bak-{stamp}")
    shutil.copy2(path, dest)
    return dest


def _mcp_entry(url: str, auth_token: str = "") -> dict[str, Any]:
    entry: dict[str, Any] = {"enabled": True, "url": url}
    token = (auth_token or "").strip()
    if token:
        entry["headers"] = {"Authorization": f"Bearer {token}"}
    return entry


def _merge_mcp(data: dict[str, Any], url: str, auth_token: str = "") -> bool:
    servers = data.setdefault("mcp_servers", {})
    if not isinstance(servers, dict):
        servers = {}
        data["mcp_servers"] = servers
    new_entry = _mcp_entry(url, auth_token)
    old = servers.get("ai-memory")
    if old == new_entry:
        return False
    servers["ai-memory"] = new_entry
    return True


def _merge_hooks(data: dict[str, Any], hooks_src: dict[str, Any], server_url: str) -> bool:
    """Merge only ai-memory tool hooks; replace previous ai-memory hook commands."""
    desired = hooks_src.get("hooks") if isinstance(hooks_src.get("hooks"), dict) else hooks_src
    if not isinstance(desired, dict):
        return False

    # rewrite server-url in commands to match local base
    rewritten: dict[str, Any] = {}
    for event, items in desired.items():
        if not isinstance(items, list):
            rewritten[event] = items
            continue
        new_items = []
        for item in items:
            if not isinstance(item, dict):
                new_items.append(item)
                continue
            cmd = str(item.get("command", ""))
            if "--server-url" in cmd:
                # replace existing --server-url value
                parts = cmd.split()
                out = []
                skip = False
                for i, p in enumerate(parts):
                    if skip:
                        skip = False
                        continue
                    if p == "--server-url" and i + 1 < len(parts):
                        out.extend(["--server-url", server_url])
                        skip = True
                    else:
                        out.append(p)
                cmd = " ".join(out)
            elif "ai-memory hook" in cmd:
                cmd = f"{cmd.rstrip()} --server-url {server_url}"
            cloned = dict(item)
            cloned["command"] = cmd
            new_items.append(cloned)
        rewritten[event] = new_items

    current = data.setdefault("hooks", {})
    if not isinstance(current, dict):
        current = {}
        data["hooks"] = current

    changed = False
    for event, items in rewritten.items():
        existing = current.get(event, [])
        if not isinstance(existing, list):
            existing = []
        # drop previous ai-memory hook lines for this event
        kept = [
            it
            for it in existing
            if not (
                isinstance(it, dict)
                and "ai-memory hook" in str(it.get("command", ""))
            )
        ]
        merged = kept + (items if isinstance(items, list) else [])
        if merged != existing:
            current[event] = merged
            changed = True
    return changed


def read_hermes_ai_memory_status(hermes_home: Path | None = None) -> dict[str, Any]:
    home = hermes_home or default_hermes_home()
    root = _load_yaml(home / "config.yaml")
    mcp = ((root.get("mcp_servers") or {}) if isinstance(root, dict) else {}).get(
        "ai-memory"
    )
    profiles = []
    profiles_dir = home / "profiles"
    if profiles_dir.is_dir():
        for cfg in sorted(profiles_dir.glob("*/config.yaml")):
            data = _load_yaml(cfg)
            entry = ((data.get("mcp_servers") or {}) if isinstance(data, dict) else {}).get(
                "ai-memory"
            )
            profiles.append(
                {
                    "name": cfg.parent.name,
                    "url": (entry or {}).get("url") if isinstance(entry, dict) else None,
                    "enabled": (entry or {}).get("enabled")
                    if isinstance(entry, dict)
                    else None,
                }
            )
    skill = home / "skills" / "note-taking" / "ai-memory" / "SKILL.md"
    return {
        "hermes_home": str(home),
        "root_url": (mcp or {}).get("url") if isinstance(mcp, dict) else None,
        "root_enabled": (mcp or {}).get("enabled") if isinstance(mcp, dict) else None,
        "has_hooks": bool(root.get("hooks")) if isinstance(root, dict) else False,
        "skill_installed": skill.is_file(),
        "profiles": profiles,
    }


def apply_hermes_ai_memory(
    *,
    mcp_url: str = "http://127.0.0.1:49374/mcp",
    auth_token: str = "",
    hermes_home: Path | None = None,
    agents_dir: Path | None = None,
    include_profiles: bool = True,
    include_hooks: bool = True,
    include_skill: bool = True,
    dry_run: bool = False,
) -> HermesApplyResult:
    home = hermes_home or default_hermes_home()
    agents = agents_dir or project_agents_hermes()
    result = HermesApplyResult()

    if not home.is_dir():
        result.message = f"Hermes não encontrado em {home}"
        return result

    mcp_url = mcp_url.strip().rstrip("/")
    if not mcp_url.endswith("/mcp"):
        mcp_url = mcp_url + "/mcp"
    server_url = mcp_url[: -len("/mcp")] if mcp_url.endswith("/mcp") else mcp_url

    hooks_src = _load_yaml(agents / "hooks.yaml")
    targets: list[Path] = [home / "config.yaml"]
    if include_profiles:
        profiles_dir = home / "profiles"
        if profiles_dir.is_dir():
            targets.extend(sorted(profiles_dir.glob("*/config.yaml")))

    for path in targets:
        data = _load_yaml(path)
        changed = _merge_mcp(data, mcp_url, auth_token)
        if include_hooks and path.name == "config.yaml" and path.parent == home:
            # hooks só no config raiz (profiles normalmente herdados / sem hooks)
            changed = _merge_hooks(data, hooks_src, server_url) or changed
        if not changed:
            result.skipped.append(str(path))
            continue
        if dry_run:
            result.updated.append(f"{path} (dry-run)")
            continue
        bak = _backup(path)
        if bak is not None:
            result.backups.append(str(bak))
        path.parent.mkdir(parents=True, exist_ok=True)
        _dump_yaml(path, data)
        result.updated.append(str(path))

    if include_skill:
        skill_src = agents / "SKILL.md"
        skill_dst = home / "skills" / "note-taking" / "ai-memory" / "SKILL.md"
        if skill_src.is_file():
            if dry_run:
                result.updated.append(f"{skill_dst} (dry-run)")
            else:
                skill_dst.parent.mkdir(parents=True, exist_ok=True)
                if skill_dst.is_file():
                    bak = _backup(skill_dst)
                    if bak is not None:
                        result.backups.append(str(bak))
                shutil.copy2(skill_src, skill_dst)
                result.updated.append(str(skill_dst))
        else:
            result.skipped.append(str(skill_src))

    result.message = result.summary()
    return result
