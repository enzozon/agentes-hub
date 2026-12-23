---
date: 2026-11-27
type: referencia
tags: [orquestrador, comandos, agentes]
ai-first: true
fonte: ~/code/agentes-hub/docs/comandos-orquestrador.md (copiado pelo install.sh — edite lá)
---

# Comandos do Orquestrador

Você digita **só na janela do Orquestrador** (esquerda). A janela `crm-dev` (direita) é para olhar: painel ao vivo em cima, executores embaixo. Voltar: [[Home]] · [[guia-rapido]] · [[agentes-hub]]

## Abrir e fechar
| Comando (terminal Ubuntu) | O que faz |
|---|---|
| `dev` | Abre as duas janelas lado a lado (Orquestrador + crm-dev). Já abertas? Não duplica |
| `dev ~/code/<projeto>` | Mesmo, para outro projeto |
| `tmux-claude2` | Acrescenta só o painel claude2 à `crm-dev` já aberta, sem mexer nos outros. Repetir não duplica. Desfazer: feche só esse painel (`tmux kill-pane`) |
| `tmux kill-session -t orq; tmux kill-session -t crm-dev` | Fecha tudo |

## Falando com o Orquestrador (em português, no terminal dele)
| Você diz | Ele faz |
|---|---|
| *"implemente a issue #11"* | Planeja, divide em tarefas, delega (claude/claude2/codex/agy), valida, abre PR e faz o merge (críticas pedem seu ok) |
| `status` | Quem está fazendo o quê, o que travou, próximo passo |
| `fila` | Tarefas esperando e a ordem |
| `mensagens T3` | Pedido, resultado e eventos da tarefa T3 |
| `pausa codex` · `pausa agy` · `pausa claude` | Interrompe o agente e segura a fila |
| `retoma codex` | Volta a delegar (reenvia a tarefa interrompida) |
| `cancela T3` | Cancela: para o agente, remove o worktree/branch/banco da tarefa |
| `reinicia agy` | Fecha e abre o agente com contexto zerado |

## Atalhos na janela crm-dev
`Alt+0` painel · `Alt+1` claude (executor) · `Alt+2` codex · `Alt+3` agy · `Alt+4` agy2 · `Alt+5` logs · `Alt+6` dia · `Alt+7` claude2 (Claude na conta 2). Repetir volta à grade. Emergência: dá para digitar direto num executor, mas o normal é só o Orquestrador.

## O que o painel mostra
- **Semáforo** de cada agente: 🟢 trabalhando · 🟡 esperando você (pedido de permissão na tela) · ⚪ ocioso · 🔴 erro · ✕ ausente.
- **Contexto** de cada agente (amarelo 70%, vermelho 85%) e a **tarefa atual**.
- **Fila de tarefas** e **mensagens** orquestrador ⇄ agentes (linha do tempo do `.orq/eventos.jsonl`).
- **Cota** das contas (Claude 5h/7d, Codex 5h/7d) com a **idade do dado** — a cota só atualiza quando algum agente fala com a API; depois do horário de reset, zera sozinha.
- **PRs/CI** abertos e **cards do Project** em andamento.

## Limites de contexto
| Agente | Limite |
|---|---|
| Orquestrador | compacta a 300 mil tokens; `/compact` quando passar de ~60% |
| Claude executor e claude2 | compacta a 200 mil; `/clear` antes de cada tarefa |
| Codex | compacta a 200 mil (`model_auto_compact_token_limit`); `/new` antes de cada tarefa |
| agy | sem opção de compactação; `/clear` antes de cada tarefa |

## Modelo por tarefa (nível)
- O pedido pode ter a linha `nivel: leve|medio|pesado`; `orq-task <agente> <id> --nivel <n>` vale mais que ela; sem nenhum, `medio`.
- Depois do `/clear`, o `orq-task` digita no painel o comando de troca de `config/modelos.toml` (`/model <id>` em claude, claude2, agy e agy2; `/model <id> --reasoning=<esforço>` no codex) e registra o evento `modelo`. Com `--manter-contexto` só troca se vier `--nivel`.
- Quando usar: **leve** = protótipo, texto, doc, ajuste pequeno · **medio** = CRUD, tela, testes · **pesado** = regra de negócio, segurança, migração crítica, depuração difícil.
- Mapa padrão (edite o arquivo; `comando = ""` deixa o agente sem troca):

| Agente | leve | medio | pesado |
|---|---|---|---|
| claude e claude2 | haiku | sonnet | opus |
| codex | gpt-6-luna (medium) | gpt-6.2-sol (medium) | gpt-6.2-astra (high) |
| agy | gemini-4-hydrogen-low | gemini-4-hydrogen-high | gemini-4-carbon-high |
| agy2 | claude-sonnet-5-5-low | claude-sonnet-5-5-medium | claude-opus-5-5-high |

## Limite de cota e fallback
- Quem detecta: o `agentes-vigia` (a cada 1 min, mesmo sem ninguém num `orq-wait`) e o `orq-wait` (a cada ~30 s). Mensagem de cota esgotada (Claude Code, Codex, agy/Gemini) → grava `.orq/limites.json` com a hora de volta (de "Resets in 3h8m", "resets at 5pm", "try again at 2:06 PM"; sem hora na mensagem: +60 min), evento `limite` e linha no daily log do DevVault (seção *Limites dos provedores (orq)*).
- Os dois chamam o mesmo código: `bin/orq_limite.py repassa <id> --de <agente> [--autor a]`. A tarefa passa ao próximo agente **livre** (sem cota bloqueada e sem outra tarefa em andamento; ordem codex → agy → agy2 → claude2 → claude; nunca para quem implementou, se houver `.orq/tarefas/<id>.autor`). O pedido ganha a seção *Continuação (repasse automático)* ("o agente X parou sem cota; confira `git status`/`git log` e termine"), o painel do antigo recebe Escape + `/clear`, evento `fallback` e `notificar`.
- Lock por tarefa (`.orq/tarefas/<id>.repasse.lock`): vigia e `orq-wait` juntos repassam uma vez só; quem chega depois vê o `.agente` já trocado e não faz nada (código 3).
- Ninguém livre: evento, aviso do Windows e a tarefa fica em `.orq/tarefas/<id>.aguardando` (epoch da menor volta). Vigia/`orq-wait` tentam de novo depois dessa hora; se a cota do próprio agente voltou, reenvia a ele com `--manter-contexto`.
- Painel (`agents-dash`): agente bloqueado aparece como "sem cota até HH:MM" (não "trabalhando"); a tarefa dele, como "aguardando cota" ou "repassada → Y".
- **Contas do Claude:** `claude` divide a cota com o orquestrador (conta 1); `claude2` usa só a conta 2 (`~/.claude-conta2`). O bloqueio de um não bloqueia o outro.
- Antes de enviar a codex ou claude2, o `orq-task` confere a janela de 5 h: acima de 50% recusa `pesado`; acima de 80%, só aceita `leve`.
- `orq-task` recusa (código 3) agente sem cota. Consultas: `bin/orq_limite.py livre [--excluir a,b]` · `bin/orq_limite.py status <agente>`.

## Avisos
Quando precisar de você (spec/merge de tarefa crítica, permissão fora do worktree, teste falhando 3 vezes, cota acabando), o Orquestrador manda um **aviso do Windows** (`notificar`) e registra na linha do tempo.

## Arquivos (`<repo>/.orq/`, fora do git)
`tarefas/<id>.md` (pedido) · `tarefas/<id>.resultado.md` (resposta ≤ 30 linhas) · `eventos.jsonl` (linha do tempo).
