# Hermes ↔ AI Memory

Configuração portátil para o [Hermes Agent](https://github.com/NousResearch/hermes-agent)
usar o mesmo AI Memory em qualquer máquina da LAN.

## O que esta pasta contém

| Arquivo | Função |
|---------|--------|
| `mcp_servers.yaml` | Registro MCP `ai-memory` → `http://127.0.0.1:49374/mcp` |
| `hooks.yaml` | Hooks `pre_tool_call` / `post_tool_call` no host |
| `SKILL.md` | Skill Hermes `note-taking/ai-memory` |

## Por que a outra máquina “não acha o .hermes”

`~/.hermes` é **só disco local**. O lan-sync copia páginas do AI Memory, não a pasta home.
Por isso a config Hermes também é publicada no store:

- workspace `default` / project `hermes` / paths `hermes/*`

## Aplicar nesta máquina (a partir do repo)

```bash
./scripts/apply-hermes-ai-memory.sh
```

## Publicar no AI Memory (máquina que define a config)

```bash
./scripts/publish-hermes-to-ai-memory.sh
# pack + profiles (config.yaml, MEMORY.md, USER.md)
# ./scripts/publish-hermes-to-ai-memory.sh --no-profiles
```

Profiles publicados em `hermes/profiles/<nome>/` (sem `.env` / `auth.json`).

Skill-packs (`~/.hermes/skill-packs`) → `hermes/skill-packs/<profile>/manifest.yaml`
+ conteúdo em `hermes/skill-packs/skills/<nome>/` (recria skills em
`~/.agents/skills` / `~/.cursor/skills-cursor` e os symlinks).

## Na outra máquina (depois do lan-sync trazer `hermes/*`)

```bash
./scripts/apply-hermes-from-ai-memory.sh
```

Painel gráfico: **Publicar no AI Memory** / **Baixar do AI Memory e aplicar**.

## Fluxo entre duas máquinas

```
Máquina A                         Máquina B
edita agents/hermes/
publish → AI Memory (hermes/*)
AI Memory LAN ◄──── lan-sync ────► AI Memory local
                                  apply-hermes-from-ai-memory
                                  ~/.hermes atualizado
Hermes → localhost:49374          Hermes → localhost:49374
```

## Verificar

```bash
hermes mcp list
hermes mcp test ai-memory
curl -sS http://127.0.0.1:49374/api/v1/workspaces
```

Reinicie a sessão do Hermes após aplicar.
