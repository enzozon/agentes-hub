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
| `tmux kill-session -t orq; tmux kill-session -t crm-dev` | Fecha tudo |

## Falando com o Orquestrador (em português, no terminal dele)
| Você diz | Ele faz |
|---|---|
| *"implemente a issue #11"* | Planeja, divide em tarefas, delega (claude/codex/agy), valida, abre PR e faz o merge (críticas pedem seu ok) |
| `status` | Quem está fazendo o quê, o que travou, próximo passo |
| `fila` | Tarefas esperando e a ordem |
| `mensagens T3` | Pedido, resultado e eventos da tarefa T3 |
| `pausa codex` · `pausa agy` · `pausa claude` | Interrompe o agente e segura a fila |
| `retoma codex` | Volta a delegar (reenvia a tarefa interrompida) |
| `cancela T3` | Cancela: para o agente, remove o worktree/branch/banco da tarefa |
| `reinicia agy` | Fecha e abre o agente com contexto zerado |

## Atalhos na janela crm-dev
`Alt+0` painel · `Alt+1` claude (executor) · `Alt+2` codex · `Alt+3` agy · `Alt+4` logs. Repetir volta à grade. Emergência: dá para digitar direto num executor, mas o normal é só o Orquestrador.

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
| Claude executor | compacta a 200 mil; `/clear` antes de cada tarefa |
| Codex | compacta a 200 mil (`model_auto_compact_token_limit`); `/new` antes de cada tarefa |
| agy | sem opção de compactação; `/clear` antes de cada tarefa |

## Modelo por tarefa (nível)
- O pedido pode ter a linha `nivel: leve|medio|pesado`; `orq-task <agente> <id> --nivel <n>` vale mais que ela; sem nenhum, `medio`.
- Depois do `/clear`, o `orq-task` digita no painel o comando de troca de `config/modelos.toml` (`/model <id>` em claude, agy e agy2; `/model <id> --reasoning=<esforço>` no codex) e registra o evento `modelo`. Com `--manter-contexto` só troca se vier `--nivel`.
- Quando usar: **leve** = protótipo, texto, doc, ajuste pequeno · **medio** = CRUD, tela, testes · **pesado** = regra de negócio, segurança, migração crítica, depuração difícil.
- Mapa padrão (edite o arquivo; `comando = ""` deixa o agente sem troca):

| Agente | leve | medio | pesado |
|---|---|---|---|
| claude | haiku | sonnet | opus |
| codex | gpt-6-luna (medium) | gpt-6.2-sol (medium) | gpt-6.2-astra (high) |
| agy | gemini-4-hydrogen-low | gemini-4-hydrogen-high | gemini-4-carbon-high |
| agy2 | claude-sonnet-5-5-low | claude-sonnet-5-5-medium | claude-opus-5-5-high |

## Limite de cota e fallback
- Enquanto espera uma tarefa, o `orq-wait` olha o painel do agente a cada ~30 s (`orq_checa_limite`). Mensagem de cota esgotada (Codex, Claude, agy/Gemini) → grava `.orq/limites.json` com a hora de volta (sem hora na mensagem: +60 min), evento `limite` e linha no daily log do DevVault (seção *Limites dos provedores (orq)*).
- A tarefa passa sozinha ao próximo agente livre (ordem codex → agy → claude, nunca para quem implementou, se houver `.orq/tarefas/<id>.autor`): evento `fallback`. Sem ninguém livre: aviso do Windows e espera até a primeira cota voltar.
- `orq-task` recusa (código 3) agente sem cota. Consultas: `bin/orq_limite.py livre [--excluir a,b]` · `bin/orq_limite.py status <agente>`.

## Avisos
Quando precisar de você (spec/merge de tarefa crítica, permissão fora do worktree, teste falhando 3 vezes, cota acabando), o Orquestrador manda um **aviso do Windows** (`notificar`) e registra na linha do tempo.

## Arquivos (`<repo>/.orq/`, fora do git)
`tarefas/<id>.md` (pedido) · `tarefas/<id>.resultado.md` (resposta ≤ 30 linhas) · `eventos.jsonl` (linha do tempo).
