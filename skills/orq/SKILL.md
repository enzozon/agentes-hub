---
name: orq
description: Comandos de controle do orquestrador sobre os executores (claude, claude2, codex, agy, agy2) na sessão crm-dev — status, fila, mensagens, pausa, cancela, reinicia, retoma. Use quando o usuário pedir status/fila/pausar/cancelar/reiniciar agentes, ou ao digitar /orq.
---

# /orq — controle dos executores

Painéis: `claude`, `claude2` (conta 2), `codex`, `agy`, `agy2` na sessão `ORQ_SESSION` (padrão `crm-dev`). Estado em `<repo>/.orq/`.

| Comando do usuário | O que fazer |
|---|---|
| `status` | `orq-status 20` e um resumo de 5 linhas: quem faz o quê, o que travou, próximo passo |
| `fila` | `orq-status 0` (só tarefas) e a ordem que você pretende seguir |
| `mensagens <id>` | mostre `.orq/tarefas/<id>.md`, o `.resultado.md` e os eventos da tarefa (`grep '"tarefa": "<id>"' .orq/eventos.jsonl`) |
| `pausa <agente>` | `tmux send-keys -t <pane> Escape` no painel do agente; `orq-evento pausa "<agente> pausado"`; não envie novas tarefas a ele |
| `retoma <agente>` | volte a delegar; se havia tarefa interrompida, reenvie com `orq-task <agente> <id> --manter-contexto` |
| `cancela <id>` | pause o agente da tarefa; `touch .orq/tarefas/<id>.cancelada`; `git worktree remove .worktrees/<id>` **sem --force** — se houver mudanças não commitadas, NÃO apague: avise o usuário e mostre `git -C .worktrees/<id> status --short`; só com o worktree limpo apague a branch e faça `wt-db drop` se houver banco; mova `.orq/tarefas/<id>.*` para `.orq/canceladas/`; `orq-evento cancela "<id>"` |
| `reinicia <agente>` | no painel: `Ctrl+C` duas vezes, depois relance (`claude --append-system-prompt-file ~/code/agentes-hub/prompts/executor.md --autocompact 300000 -n executor` · no claude2, `CLAUDE_CONFIG_DIR=$HOME/.claude-conta2 claude --append-system-prompt-file ~/code/agentes-hub/prompts/executor.md --autocompact 300000 -n executor2` · `codex` · `agy` · `agy --model claude-opus-5-5-high` no agy2); `orq-evento reinicia "<agente>"` |

Painel de um agente: `tmux list-panes -s -t "${ORQ_SESSION:-crm-dev}" -F '#{pane_id} #{@role}' | awk '$2=="<agente>"{print $1}'`.

Responda sempre curto. Nunca aprove prompts de permissão dos executores.
