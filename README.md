# AI Memory LAN Sync

Serviço de sistema que **puxa** páginas do [AI Memory](https://github.com/akitaonrails/ai-memory) de outra máquina na rede local e **copia só o que ainda não existe** na instância local (sem sobrescrever).

- Sync a cada **1 minuto** (configurável)
- Inicia com o login do usuário (`systemd --user`)
- Ícone no tray: `White Octopus Vector Emblem.png`

## Requisitos

- Linux com Python 3.11+
- `python3-venv`, `python3-dbus`, `python3-gi`
- AI Memory rodando localmente (`http://127.0.0.1:49374`)
- Na máquina remota: AI Memory exposto na LAN (script incluso)

## Instalação rápida

```bash
git clone git@github.com:HCelante/ai-memory-lan-sync.git
cd ai-memory-lan-sync
chmod +x scripts/*.sh
./scripts/install.sh
```

Edite o IP/porta remotos:

```bash
$EDITOR ~/.config/ai-memory-lan-sync/config.toml
```

```toml
[remote]
host = "192.168.18.10"   # IP da outra máquina
port = 49374
```

Reinicie o serviço:

```bash
systemctl --user restart ai-memory-lan-sync
```

## Expor o AI Memory na LAN (máquina servidora)

Por padrão o container escuta só em `127.0.0.1`. Na máquina que **serve**:

```bash
./scripts/expose-ai-memory-lan.sh
```

Isso recria o container em `0.0.0.0:49374` e atualiza `AI_MEMORY_ALLOWED_HOSTS`.

## Uso manual

```bash
# uma sync e sai
./.venv/bin/python -m ai_memory_lan_sync --once -v

# foreground com tray
./.venv/bin/python -m ai_memory_lan_sync
```

## Interface gráfica + Tray

Com o serviço ativo, o ícone do polvo fica no system tray.

- **Clique no ícone:** abre o painel (IP/porta, intervalo, sync, teste de conexão)
- Menu: abrir painel / sincronizar / sair
- Fechar a janela só esconde o painel — o serviço continua no tray

Abrir o painel na inicialização:

```bash
./.venv/bin/python -m ai_memory_lan_sync --show
```

Se o ícone não aparecer no COSMIC/GNOME, confirme suporte a StatusNotifier / AppIndicator.

## Hermes (mesma config nas outras máquinas)

`~/.hermes` **não** viaja no sync. A config fica em [`agents/hermes/`](agents/hermes/) e também no AI Memory (`default` / `hermes` / `hermes/*`), incluindo **profiles** e **skill-packs**.

```bash
# Máquina A — publica pack + profiles + skill-packs
./scripts/publish-hermes-to-ai-memory.sh

# Máquina B — após sync
./scripts/apply-hermes-from-ai-memory.sh
```

Painel: **Publicar no AI Memory** / **Baixar do AI Memory e aplicar**.

Detalhes: [`agents/hermes/README.md`](agents/hermes/README.md).

## Política de merge

| Situação | Comportamento |
|----------|---------------|
| Página só no remoto | Copia para o local via `/admin/write-page` |
| Página já existe no local | **Não toca** (padrão) |
| `overwrite_older = true` | Atualiza local se o remoto for mais novo |

Não apaga nada local. Não abre o SQLite/wiki direto — usa a API pública.

## Logs

```bash
journalctl --user -u ai-memory-lan-sync -f
```

## Estrutura

```
src/ai_memory_lan_sync/   # app
agents/hermes/            # MCP + hooks + skill portáveis
assets/icon*.png          # ícone do tray
scripts/install.sh
scripts/apply-hermes-ai-memory.sh
scripts/expose-ai-memory-lan.sh
systemd/ai-memory-lan-sync.service
config.example.toml
```
