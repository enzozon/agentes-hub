# agentes-hub

Cockpit dos agentes no WSL: Claude Code + OpenAI Codex + Antigravity (`agy`) lado a lado no tmux, com painel ao vivo e orquestração pelo `/maestro`.

## O que tem

| Arquivo | Para quê |
|---|---|
| `bin/tmux-dev <sessão> <dir>` | Sessão tmux: janelas `painel`, `dia`, `main` (claude, codex, agy) e `logs` |
| `bin/agents-dash [sessão]` | Painel ao vivo em 6 abas: Agentes, Fila, Mensagens, PRs, Project, Cotas. Com `--dia`: tela do Dia |
| `bin/cockpit_lib.py` | Coleta compartilhada do painel e log de erros (`~/.local/state/agentes-hub/erros.jsonl`, 7 dias) |
| `bin/dia-coleta` | Coleta sem IA para `~/.cache/agents-dash/dia.json` (timer a cada 2 min, definido no claude-config em `bootstrap/80-sempre-ligado.sh`, PR separado) |
| `bin/dia-resumo --motivo {agenda,ci,manual}` | Resumo do dia com Haiku (`claude -p`); grava `dia-resumo.json` e a seção `## Cockpit do dia` do daily do DevVault |
| `bin/erro-registra <origem> <nível> <texto…>` | Registra um erro no log do cockpit |
| `bin/claude-statusline` | Statusline do Claude (modelo, contexto, limites 5 h/7 d) + snapshot para o painel |
| `bin/tmux-focus <papel>` | Foca/amplia um painel pelo papel (usado por `Alt+0..6` e pelo painel) |
| `bin/agy-task <Tn>` / `bin/agy-wait <Tn>` | Delegam `.tasks/<Tn>.md` ao painel do agy e esperam o `.done` |
| `bin/agentes-vigia` / `bin/orq_limite.py` | Vigia (timer de 1 min): relança agentes caídos, reanima parados e, se um agente fica sem cota, repassa a tarefa ao próximo livre (`orq_limite.py repassa`, lock por tarefa; o `orq-wait` usa o mesmo código). Painel mostra "sem cota até HH:MM". Detalhes em `docs/comandos-orquestrador.md` |
| `bin/agentes-limpar [--tudo]` | Encerra processos órfãos do Codex (brokers de worktrees apagados; `--tudo` inclui o daemon) |
| `tmux/agentes-hub.conf` | Cores por agente, barra de atalhos, `Alt+0` painel, `Alt+1..4` agentes, `Alt+5` logs, `Alt+6` dia |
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

- `Alt+1` claude · `Alt+2` codex (janela `agentes1`) · `Alt+3` agy · `Alt+4` agy2 (janela `agentes2`) · `Alt+5` logs: foca e amplia; de novo volta às 2 colunas da janela
- `Alt+0`: painel de controle (janela `painel`). `Alt+6`: tela do Dia (janela `dia`). Também funcionam na sessão `orq` (trocam a janela do `crm-dev`).
- No painel: `1`–`6` escolhem a aba (Agentes, Fila, Mensagens, PRs, Project, Cotas), `Tab`/`Shift+Tab` alternam, `j`/`k`, `PgUp`/`PgDn` e a roda do mouse rolam, `q` sai.
- Sessão antiga não ganha a janela `dia`: `tmux kill-session -t crm-dev` e `dev` de novo.

## Cockpit do dia

`agents-dash [sessão] --dia` (`Alt+6`) mostra o que fazer primeiro, PRs quebrados, issues paradas há mais de 2 dias e erros das últimas 24 h; `r` refaz o resumo. O `dia-coleta` junta os dados sem IA; o `dia-resumo` chama o Haiku, usa trava (ci 1 h, manual 60 s), pula se o Claude estiver acima de 85% (7 d) ou 90% (5 h), mascara CPF/e-mail e grava em `99-Daily-Logs/AAAA-MM-DD.md` (`DEVVAULT_DIR` troca o caminho).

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

## Modelo por tarefa
O `orq-task` troca o modelo do executor pelo nível da tarefa: linha `nivel: leve|medio|pesado` no pedido ou `--nivel <n>` (padrão `medio`). **leve**: protótipo, texto, doc, ajuste pequeno · **medio**: CRUD, tela, testes · **pesado**: regra de negócio, segurança, migração crítica, depuração difícil. O mapa agente × nível fica em `config/modelos.toml` (editável); detalhes em `docs/comandos-orquestrador.md`.

## Revezamento do orquestrador
O `bin/orq-revezar` (chamado pelo `agentes-vigia` a cada minuto) vigia o contexto do painel "orquestrador" (ou `ORQ_PAINEL`). A partir de `ORQ_REVEZAR_PCT` (padrão 70) ele pede para salvar `.orq/estado.md` e o relatório; quando o orquestrador responde `REVEZAR-PRONTO`, o estado mudou e o painel está ocioso, manda `/clear` e o prompt de retomada. Nunca envia nada com caixa de permissão aberta; 45 min sem resposta geram um lembrete (sem forçar). Desligar: `ORQ_REVEZAR=0`. Estado em `~/.cache/orq-revezar/`; o snapshot da statusline passou a guardar `tmux_pane`.

## Fluxo de mudanças

Branch `feat/<issue>-<slug>` → PR → check `ci` (shellcheck, ruff, tmux, gitleaks) + revisão do Codex → merge automático (`gh pr merge --auto --squash`). Push direto na `main` é bloqueado.

## Limites conhecidos

- Os arquivos lidos pelo painel (transcripts do Claude, rollouts do Codex, `history.jsonl` do agy) são internos de cada ferramenta e podem mudar de formato.
- O agy não grava o uso do plano em arquivo: veja com `/usage` no painel dele.
- O uso do plano do Claude aparece depois da primeira resposta de uma sessão com a statusline ativa.
