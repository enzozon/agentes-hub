# agentes-hub

Cockpit dos agentes no WSL: Claude Code + OpenAI Codex + Antigravity (`agy`) lado a lado no tmux, com painel ao vivo e orquestração pelo `/maestro`.

## O que tem

| Arquivo | Para quê |
|---|---|
| `bin/tmux-dev <sessão> <dir>` | Sessão tmux: janela `main` com 4 painéis (claude, codex, agy, logs) e janela `painel` |
| `bin/agents-dash [sessão]` | Painel ao vivo: uso de cada conta, o que cada agente roda, subagentes, jobs, `.tasks`, worktrees, RAM/disco/Postgres |
| `bin/claude-statusline` | Statusline do Claude (modelo, contexto, limites 5 h/7 d) + snapshot para o painel |
| `bin/tmux-focus <papel>` | Foca/amplia um painel pelo papel (usado por `Alt+1..4` e pelo painel) |
| `bin/agy-task <Tn>` / `bin/agy-wait <Tn>` | Delegam `.tasks/<Tn>.md` ao painel do agy e esperam o `.done` |
| `bin/agentes-limpar [--tudo]` | Encerra processos órfãos do Codex (brokers de worktrees apagados; `--tudo` inclui o daemon) |
| `tmux/agentes-hub.conf` | Cores por agente, barra de atalhos, `Alt+1..4` / `Alt+0` |
| `skills/maestro/SKILL.md` | Skill `/maestro` (copiar para `.claude/skills/maestro/` de cada projeto) |

## Instalar

```bash
git clone git@github.com:enzozon/agentes-hub.git ~/code/agentes-hub
~/code/agentes-hub/install.sh
```

O `install.sh` é idempotente: liga `bin/*` em `~/.local/bin`, faz o `~/.tmux.conf` carregar `tmux/agentes-hub.conf`, ativa os git hooks e cria o espelho no Windows.

A statusline é ligada no `settings.json` do Claude (no claude-config):
`"statusLine": {"type": "command", "command": "~/.local/bin/claude-statusline", "refreshInterval": 30}`.

## Atalhos

- `Alt+1` claude · `Alt+2` codex · `Alt+3` agy · `Alt+4` logs: foca e amplia; de novo volta à grade
- `Alt+0`: painel de controle. Dentro dele, `1`–`4` levam ao agente e `q` sai.

## Espelho no Windows

O [claude-config](https://github.com/enzozon/claude-config) espelha todos os repositórios (inclusive este) em `C:\Users\<usuário>\Dev` a cada 20 s (`bootstrap/75-espelho-windows.sh`). O espelho próprio por git hooks (`scripts/espelho-windows.sh`, para `C:\Users\<usuário>\ferramentas`) ficou opcional: `AGENTES_HUB_ESPELHO=1 ./install.sh`. Em qualquer caso a cópia é só leitura: edite no WSL.

## Painel

Painel web (`painel/`) que mostra, ao vivo e em 3D, os agentes (Claude, Codex, agy) lendo e escrevendo notas dos vaults Obsidian. É a base visual do futuro terminal multi-provedor.

- `bin/painel [--vault V] [--orq D] [--port P]` sobe o servidor em `127.0.0.1:8788` e imprime a URL (não abre o navegador). Padrões: vault `Schmid-Conhecimento` no Windows; `--orq` = `.orq` do repositório atual, se existir.
- Baralho em `/`; páginas em `/page.html?id=<id>`. Por padrão usa dados simulados; `?src=live` usa `/api/notes` + `/api/events` (junta `<vault>/.tools/events.jsonl` e `.orq/eventos.jsonl`).
- Teclas do baralho: `←`/`→` navegam, `A` alterna o auto-avanço, `F` tela cheia.
- LGPD: nenhum conteúdo de nota sai do vault. `/api/notes` lê só o `type` do frontmatter; o servidor descarta campos fora da lista e mascara CPF e e-mail em `query`/`text`.
- Testes: `cd painel && uv run --with pytest pytest -q`.
- Fumaça das 10 páginas (Windows, Node ≥ 22, Chrome; notebook na tomada, senão o fps fica limitado a 30): com o painel no ar, `node painel/tests/smoke.mjs [--live] [--base http://127.0.0.1:8788] [--secs 5] [--only id,id] [--out dir]` abre um Chrome novo por página e imprime `id fps=… p95=… erros=…`; sai com 1 se alguma página tiver menos de 50 fps ou qualquer erro de console.

## Fluxo de mudanças

Branch `feat/<issue>-<slug>` → PR → check `ci` (shellcheck, ruff, tmux, gitleaks) + revisão do Codex → merge automático (`gh pr merge --auto --squash`). Push direto na `main` é bloqueado.

## Limites conhecidos

- Os arquivos lidos pelo painel (transcripts do Claude, rollouts do Codex, `history.jsonl` do agy) são internos de cada ferramenta e podem mudar de formato.
- O agy não grava o uso do plano em arquivo: veja com `/usage` no painel dele.
- O uso do plano do Claude aparece depois da primeira resposta de uma sessão com a statusline ativa.
