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

## Trocar a conta do Orquestrador (conta 1 ⇄ conta 2)
| Situação | Comando (terminal Ubuntu) |
|---|---|
| Ver a conta atual | `orq-conta` |
| Ida para a conta 2 (`~/.claude-conta2`) | `orq-conta 2` |
| Volta para a conta 1 (`~/.claude`) | `orq-conta 1` |
| Emergência (orquestrador atual já sem cota ou sem resposta) | `orq-conta 2 --emergencia` · `orq-conta 1 --emergencia` |
| Seguir se a leitura de cota do destino estiver velha ou ausente | acrescentar `--aceitar-cota-velha` |

- Com o orquestrador vivo, `orq-conta` pede para salvar, valida as travas do `orq-revezar`, fecha o processo antigo e só então abre conversa nova na outra conta (sem `--resume` da conta anterior), mandando reler `.orq/`, recriar os lembretes de `.orq/crons.md` e ler o `MEMORY.md` da conta 1. No modo `--emergencia`, usa a última cópia de `.orq/fila-copias/` e avisa o que pode faltar.
- Recusa se o destino estiver sem login ou sem cota (5 h ou semana), ou se houver publicação, migração ou gravação em curso. Se a nova sessão não abrir na conta certa, volta à conta e à escolha anteriores. Se uma troca for interrompida (Ctrl-C, SIGTERM, SIGHUP ou SIGKILL), `orq-conta`, `dev` e `agentes-vigia` conferem e encerram o processo anterior antes de reabrir outro; um segundo Ctrl-C não interrompe a volta à conta anterior. Em troca parada sem confirmação (ex.: `/login`), o `agentes-vigia` avisa, e `orq-conta <1|2> --emergencia` força a volta.
- Rode `orq-conta <1|2>` (especialmente `--emergencia`) em outro terminal fora do painel do orquestrador: executado de dentro do painel `orq`, ele recusa a troca para não fechar o próprio processo no meio.
- A escolha fica guardada em `~/.config/agentes-hub/conta-orquestrador` (vale no `dev`, no `agentes-vigia` e ao reiniciar o notebook), e a reserva de 80% das 5 h passa a proteger o executor que divide a conta com o orquestrador (`claude` na conta 1, `claude2` na conta 2).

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
- Os dois chamam o mesmo código: `bin/orq_limite.py repassa <id> --de <agente> [--autor a]`. A tarefa passa ao próximo agente **livre** (sem cota bloqueada e sem outra tarefa em andamento; ordem codex → agy → agy2 → claude2 → claude; o executor que divide a conta com o orquestrador não entra a partir de 80% das 5 h; nunca para quem implementou, se houver `autor:` no pedido ou `.orq/tarefas/<id>.autor`). Pedido com `agentes:`, `critica:` ou `commit:` no cabeçalho segue essas regras também no repasse. O pedido ganha a seção *Continuação (repasse automático)* ("o agente X parou sem cota; confira `git status`/`git log` e termine"), o painel do antigo recebe Escape + `/clear`, evento `fallback` e `notificar`.
- Antes de passar a outro, o painel do dono é conferido. Se ele voltou a trabalhar (limite passageiro), a tarefa continua com ele e o limite é apagado. Se não dá para saber (captura falhou, pedido de permissão ou tela sem a mensagem de limite), ninguém mais recebe: sai um aviso só, e a tarefa espera o painel esclarecer ou a cota dele voltar.
- No máximo 2 repasses por tarefa. No terceiro ela para (`.orq/tarefas/<id>.repasse-limite`), sai evento, aviso do Windows e Telegram, e o `orq-wait` termina com 125. Para seguir, **pare antes o agente antigo** (Escape e `/clear` no painel dele), porque ele pode retomar sozinho quando a cota voltar. Depois reenvie com `orq-task <agente> <id>`, que zera a conta e, neste caso, aceita trocar de agente mesmo se o envio foi do vigia.
- Lock por tarefa (`.orq/tarefas/<id>.envio.lock`): vigia e `orq-wait` juntos repassam uma vez só; quem chega depois vê o `.agente` já trocado e não faz nada (código 3).
- Ninguém livre: evento, aviso do Windows e a tarefa fica em `.orq/tarefas/<id>.aguardando` (epoch da menor volta). Vigia/`orq-wait` tentam de novo a cada verificação, sem repetir avisos: o primeiro agente permitido que ficar livre recebe, mesmo antes dessa hora. Se a cota do próprio agente voltou, ele tem preferência e recebe com `--manter-contexto`.
- Painel (`agents-dash`): agente bloqueado aparece como "sem cota até HH:MM" (não "trabalhando"); a tarefa dele, como "aguardando cota" ou "repassada → Y".
- **Contas do Claude:** na conta 1 (`~/.claude`) o `claude` divide a cota com o orquestrador; na conta 2 (`~/.claude-conta2`, após `orq-conta 2`) quem divide é o `claude2`. O bloqueio de uma conta não bloqueia a outra.
- Antes de enviar a codex ou claude2, o `orq-task` confere a janela de 5 h: aceita qualquer nível até 100%; em 100%, recusa e diz a hora da volta.
- `orq-task` recusa (código 3) agente sem cota. Consultas: `bin/orq_limite.py livre [--excluir a,b]` · `bin/orq_limite.py status <agente>`.

## Listas do Enzo na troca e na publicação
Se o projeto tem `.orq/testar-crm.md` ou `.orq/pendencias-enzo.md` (`bin/orq_listas.py`), o texto de retomada já traz o bloco da primeira mensagem, a troca copia as listas para `.orq/fila-copias/` e o `orq-revezar confere` acusa item sumido sem registro no `FILA-historico.md` ou total de cabeçalho errado. Nada disso impede a troca.

Depois de publicar: `orq-revezar publicacao <versão anterior> <versão nova>`. Aponta cada `feat`, `fix` ou `perf` sem item na `testar-crm.md`, casando pela PR ou tarefa citada na lista ou na linha do item na FILA. Só lê.

## Distribuição automática
O `agentes-vigia` entrega as tarefas prontas aos agentes livres, a cada minuto e sem gastar IA. **Nasce desligada.**

| Para | Comando |
|---|---|
| Ligar | `systemctl --user set-environment ORQ_DISTRIBUIR=1` (vale na próxima rodada, até reiniciar o WSL) |
| Ligar também depois de reiniciar | `mkdir -p ~/.config/environment.d && echo ORQ_DISTRIBUIR=1 > ~/.config/environment.d/orq.conf` |
| Desligar | `systemctl --user unset-environment ORQ_DISTRIBUIR; rm -f ~/.config/environment.d/orq.conf` |
| Ver a fila e o que segura cada tarefa | `~/code/agentes-hub/bin/orq_fila.py mostra` (não envia nada) |

Desligar não interrompe o que já foi enviado.

**Reserva vazia.** Executor livre, com cota lida e painel pronto, sem tarefa `pronta: sim` para agora nem para depois de uma dependência: sai o evento `reserva` e um aviso do Windows, um só até ele receber tarefa. Sem leitura de cota (hoje o agy e o agy2), não avisa.

**Cabeçalho.** Fica logo abaixo do título, sem linha em branco no meio, e termina na primeira linha em branco:

```markdown
# <título>
pronta: sim
agentes: codex, claude2
critica: nao
commit: sim
frente: justos
depende: t083
autor: codex
nivel: medio

Contexto, worktree, arquivos, critério de pronto...
```

| Chave | Valor |
|---|---|
| `pronta` | `sim` libera a distribuição. Sem ela, a tarefa nunca sai sozinha. Só marque quando o pedido estiver completo |
| `agentes` | Preferido e reservas, em ordem. Um nome só usa as reservas padrão: codex → claude2 → claude; claude → claude2 → codex; claude2 → claude → codex. O agy e o agy2 não têm reserva padrão |
| `critica` | `sim` = só claude, claude2 ou codex, sempre no nível pesado |
| `commit` | O agy2 só recebe `nao` |
| `frente` | Uma tarefa por frente ao mesmo tempo. Vale também em tarefa enviada à mão, se o pedido tiver `frente:` |
| `depende` | Opcional. Ids separados por vírgula. Id que não existe ou tarefa cancelada: sai um aviso só, e a tarefa continua esperando |
| `autor` | Obrigatório em revisão. Quem implementou nunca recebe; se mais de um agente mexeu, liste todos. Trabalho seu: `orquestrador` |
| `nivel` | Opcional: `leve`, `medio` ou `pesado`, sem mais nada na linha. Outro valor segura a tarefa, e o `orq-task` a recusa |

`pronta`, `agentes`, `critica`, `commit` e `frente` são obrigatórias. Chave desconhecida, repetida ou inválida segura a tarefa, com um aviso.

**Depois do merge:** `touch .orq/tarefas/<id>.mesclada`. Só isso libera quem tem `depende: <id>`; a entrega não libera.

**Ordem e escolha:**
- Sai primeiro o pedido com data de alteração mais antiga. Para mandar um para o fim, `touch .orq/tarefas/<id>.md`.
- Preferido sem cota: vai à primeira reserva livre, a não ser que a cota volte em até 15 minutos. Codex e o executor da outra conta do Claude recebem qualquer nível até 100% das 5 h; o executor que divide a conta com o orquestrador (`claude` na conta 1 ou `claude2` na conta 2) recebe até 80% (item abaixo), e a semana dele pode ir até 100%.
- Entre as reservas livres, vai a que tem mais cota sobrando até o seu limite; no empate, a de janela mais perto de zerar. Quem não tem leitura de cota (agy, agy2) fica depois, na ordem da lista. O preferido livre e com cota continua na frente.
- Preferido ocupado ou com o painel indisponível: a reserva pega, se não tiver tarefa própria pronta para sair.
- O executor da conta ativa do orquestrador para de receber a partir de 80% das 5 h. Com uma conta esgotada, codex e o executor da outra conta continuam.
- No máximo 4 executores, e nada novo com menos de 1,5 GB disponível (`ORQ_MEM_MIN_GB`).
- Envio sem confirmação conta como entregue e nunca vai a outro agente.
- O vigia não aprova permissão, não mescla e não publica.

**Onde aparece:** evento `distribuicao` ("tarefa: de quem → para quem · motivo") e linha no alto da aba Agentes. O Telegram avisa só no repasse de tarefa já começada, na parada depois de 2 repasses e quando todos estão parados há 3 minutos com tarefa na fila.

**Reenvio à mão:** se o vigia já enviou a tarefa, o `orq-task` recusa mandá-la a outro agente. Para trocar, pare o agente atual, apague `.orq/tarefas/<id>.vigia` e envie de novo.

**Troca de sessão:** o envio do vigia não anula a confirmação da troca. A tarefa entra no `estado.md` ("enviada pelo vigia: <id> | agente: ...") e precisa estar na FILA, como qualquer tarefa aberta.

## Avisos
Quando precisar de você (spec/merge de tarefa crítica, permissão fora do worktree, teste falhando 3 vezes, cota acabando), o Orquestrador manda um **aviso do Windows** (`notificar`) e registra na linha do tempo.

## Arquivos (`<repo>/.orq/`, fora do git)
`tarefas/<id>.md` (pedido) · `tarefas/<id>.resultado.md` (resposta ≤ 30 linhas) · `tarefas/<id>.mesclada` (merge feito) · `eventos.jsonl` (linha do tempo) · `distribuicao.json` (última rodada do vigia).
