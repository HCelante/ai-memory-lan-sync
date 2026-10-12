# Hermes ↔ AI Memory

Configuração portátil para o [Hermes Agent](https://github.com/NousResearch/hermes-agent)
usar o mesmo AI Memory em qualquer máquina da LAN.

## O que esta pasta contém

| Arquivo | Função |
|---------|--------|
| `mcp_servers.yaml` | Registro MCP `ai-memory` → `http://127.0.0.1:49374/mcp` |
| `hooks.yaml` | Hooks `pre_tool_call` / `post_tool_call` no host |
| `SKILL.md` | Skill Hermes `note-taking/ai-memory` |

## Aplicar nesta máquina

```bash
# a partir da raiz do repo
./scripts/apply-hermes-ai-memory.sh
```

O script:

1. Faz backup timestampado de `~/.hermes/config.yaml`
2. Merge de `mcp_servers.ai-memory` no config raiz **e** em todos os `profiles/*/config.yaml`
3. Merge dos hooks (sem apagar outros hooks)
4. Instala/atualiza `~/.hermes/skills/note-taking/ai-memory/SKILL.md`

Opções:

```bash
./scripts/apply-hermes-ai-memory.sh --url http://127.0.0.1:49374/mcp
./scripts/apply-hermes-ai-memory.sh --no-hooks          # só MCP + skill
./scripts/apply-hermes-ai-memory.sh --no-profiles       # só ~/.hermes/config.yaml
./scripts/apply-hermes-ai-memory.sh --dry-run
```

Também pelo painel gráfico: seção **Hermes / AI Memory** → **Aplicar no Hermes**.

## Fluxo entre duas máquinas

```
Máquina A (serve)          Máquina B (puxa)
AI Memory :49374  ──LAN──►  lan-sync 1/min
Hermes → localhost:49374   Hermes → localhost:49374
```

Cada Hermes aponta para o **AI Memory local**. O sync replica páginas; não aponte o Hermes diretamente para o IP da outra máquina (a menos que queira um único servidor sem cópia local).

## Verificar

```bash
hermes mcp list
hermes mcp test ai-memory
curl -sS http://127.0.0.1:49374/api/v1/workspaces
```

Reinicie a sessão do Hermes após aplicar.
