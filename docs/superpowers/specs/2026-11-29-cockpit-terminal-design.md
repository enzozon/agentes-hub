# Cockpit no terminal: painel em abas (Alt+0) e tela do Dia (Alt+5)

Data: 2026-11-29 · Status: aguardando aprovação do Enzo · Repo: agentes-hub

## Intenção e porquê

O `agents-dash` (`bin/agents-dash.py`, rich.Live) tem as funções certas, mas espreme 8 blocos
(cabeçalho, cotas, 4 cards de agentes, fila, mensagens, PRs/CI, Project) em 60% da janela `main` da
sessão `crm-dev`. Com a fonte do Enzo (~95 colunas × 33 linhas no Windows Terminal) cada bloco fica
com 20–40 colunas: textos quebram ("0 na / fila") ou são cortados com "…", e não dá para ver o que há
dentro. Resultado nas palavras dele: "vira mais uma bagunça do que ajuda".

Ele quer:
1. Terminal segmentado e legível, mantendo todas as funções de hoje.
2. Painel e Dia abrindo em **tela cheia (100%)**, com espaço e **rolagem** para ver tudo.
3. Ver PRs, agentes e **subagentes de cada provedor**.
4. Uma tela nova **Alt+5 — Dia**: quais PRs quebraram, issues paradas, erros que aconteceram e
   "o que fazer primeiro", atualizando sozinha sempre e todos os dias, com a IA já escrevendo o resumo.

Fica no Ubuntu/WSL + tmux (decidido: o limite era o layout, não o sistema). O painel web
(`painel/`) não muda.

## Objetivos

- Alt+0: painel de agentes em abas, janela própria do tmux, tela cheia, rolável.
- Alt+5: tela do Dia, janela própria do tmux, tela cheia, rolável.
- Nenhum texto cortado com "…" nas listas principais: quebra de linha ou `Enter` abre o item inteiro.
- Dados se atualizam sozinhos; o texto da IA nasce às 07:30 e se refaz em eventos, sem gastar cota à toa.
- Resumo do dia salvo no DevVault (`99-Daily-Logs`), para o dia seguinte partir dele.

## Não-objetivos

- Enviar comandos aos agentes pelo painel (continua tudo pelo ORQUESTRADOR).
- Mudar o painel web 3D, o orquestrador ou o formato do `.orq/`.
- Celular, Windows nativo, imagens/ícones gráficos no terminal.

## Anti-objetivos (falha mesmo funcionando)

- Gastar cota do Claude continuamente (o 7d já chegou a 89%).
- Painel que trava ou some se o `gh` estiver lento/offline (hoje o cache em thread evita isso; manter).
- Dado sensível (CPF, e-mail de cliente, conteúdo de nota de cliente) no resumo da IA, no log de erros
  ou no DevVault.
- Perder função que existe hoje (cotas de todos os planos, semáforo, contexto, fila, mensagens,
  PRs/CI, Project, RAM/disco/PG, atalhos 1–4).

## Abordagens consideradas

Layout do Alt+0 (o Enzo viu esboços das 4 e escolheu):

| | Abordagem | Trade-off |
|---|---|---|
| **A** | **Abas** (Agentes, Fila, Mensagens, PRs/CI, Project, Cotas), uma por vez em tela cheia | largura total por assunto; não vê fila e mensagens juntas — **escolhida** |
| B | lista de seções à esquerda + detalhe à direita (estilo lazygit) | resumo por contadores; um passo a mais para navegar |
| C | página longa, tudo empilhado, rolável | mais simples; rola muito |
| D | 2×2 quadrantes roláveis | vê tudo; ~46 colunas por quadrante ainda aperta |

Alt+5: página longa rolável (esboço aprovado, abaixo).

Resumo da IA (escolhido **1**):

| | Abordagem | Trade-off |
|---|---|---|
| **1** | coletor sem IA a cada 2 min + `claude -p` (Haiku) às 07:30, em CI que vira vermelho (máx. 1×/h) e na tecla `r` | barato; texto pode ficar até 1 h atrás dos dados — **escolhida** |
| 2 | IA a cada X min | sempre fresco; gasta cota o dia todo |
| 3 | a sessão do ORQUESTRADOR escreve | sem processo novo; suja o contexto dele e falha quando ele está ocupado/caído |

## Decidido pelo Enzo

- Layout A no Alt+0; página do Dia no Alt+5; ambas em tela cheia e roláveis.
- Resumo da IA pela abordagem 1.
- Conteúdo do Dia: o que fazer primeiro, PRs quebrados, issues paradas, erros.
- **Alt+0/Alt+5 de qualquer sessão:** apertados na `orq` (onde ele digita), trocam a janela que o cliente
  da `crm-dev` mostra (`tmux switch-client`/`select-window` no cliente da `crm-dev`); a `orq` não muda.
  Apertados na própria `crm-dev`, selecionam a janela `painel`/`dia` dela. `tmux-focus` passa a achar o
  alvo pela sessão `$ORQ_SESSION` (padrão `crm-dev`), não só pela sessão atual.
- **Repositórios no Dia:** crm-schmid **e** agentes-hub, em blocos separados por repo dentro de cada
  seção. Lista no `dia.json` por repo; o projeto do `dev` (`ultimo-dev`) vem primeiro.
- **Conta e limite do resumo:** conta pessoal (a do `CLAUDE_CONFIG_DIR` padrão). Antes de chamar a IA, o
  `dia-resumo` lê a cota pelos snapshots da statusline (`cotas_claude`): se 7d > 85% ou 5h > 90%, não
  chama e mostra "resumo pausado: cota alta (7d NN%)"; as seções de dados seguem atualizando.
  Sem snapshot recente (> 1 h), chama normalmente.

### Alt+0 — Painel (abas)

```
 crm-dev · crm-schmid        RAM 3.3/7.8  PG ●  C: 158 GB                       15:37
 [1 Agentes] [2 Fila] [3 Mensagens] [4 PRs/CI] [5 Project] [6 Cotas]     Tab / 1-6
─────────────────────────────────────────────────────────────────────────────────────
 ● ORQUESTRADOR   trabalhando   ctx ██░░░░░░ 14%   0 em andamento · 0 na fila
   › Bash: Sync maestro skill to crm-schmid
     └ subagente Explore  "mapear rotas do backend"           2min
 ● CLAUDE executor  trabalhando  ctx ██░░░░░░ 13%  tarefa B12-fix
 ○ CODEX          ocioso        ctx ██░░░░░░ 13%  última: A13-rev.resultado.md
 ○ AGY            ocioso        ctx n/d           última: Tarefa A13f-fix
                                                                         ▼ rola
```

### Alt+5 — Dia

```
 DIA · sáb 29/11                         resumo da IA: 07:30 · atualizado 15:02   ↻ r
══ O QUE FAZER PRIMEIRO ════════════════════════════════════════════════════════════
 1. PR #27 está com CI vermelho (ruff) há 3h: corrigir antes de abrir trabalho novo.
 2. #10 "Descoberta" está em análise há 4 dias sem commit: decidir ou dividir.
══ PRs QUEBRADOS ═══════════════════════════════════════════════════════════════════
 ✗ #27 chore(maestro): sincroniza skill   ci: ruff · F401 em bin/orq-lib  há 3h
══ ISSUES PARADAS (sem movimento > 2 dias) ═════════════════════════════════════════
 #10 Em análise   4d  Descoberta: módulos, regras e prioridades
══ ERROS 24h ═══════════════════════════════════════════════════════════════════════
 ⚠ 03:12 vigia relançou codex (caiu 2x)     ✗ 14:50 orq-wait timeout A13-rev
```

## Decidido por mim (o Enzo pode corrigir)

- **Textual** no lugar de `rich.Live`, porque o rich sozinho não rola nem tem abas. Entra como
  dependência do cabeçalho `uv` do script (`textual>=…`), sem instalar nada no sistema. As funções de
  coleta que já existem (`dados_claude`, `dados_codex`, `dados_orq`, `gh_prs`, `gh_project`,
  `dados_sistema`, `cotas_claude`, `Cache`) são reaproveitadas, não reescritas.
- **Janelas do tmux:** a sessão `crm-dev` passa a ter as janelas `painel` (Alt+0), `dia` (Alt+5), `main`
  (claude | codex | agy) e `logs`. O painel sai do pane de 60% da `main`; a `main` fica só com os 3
  executores. `tmux-dev`, `tmux-focus`, `agentes-vigia` e `tmux/agentes-hub.conf` são atualizados
  juntos (incluindo a migração: sessão antiga detectada e aviso para recriar, como já é feito hoje).
- **Subagentes por provedor:** Claude já é lido (`<transcript>/subagents`). Codex e agy: mostrar se
  os arquivos locais expuserem subagentes; senão, a linha mostra "n/d (provedor não expõe)", como já
  é feito para o contexto do agy.
- **Coletor** `bin/dia-coleta` (sem IA, a cada 2 min por timer systemd de usuário, como o vigia) grava
  `~/.cache/agents-dash/dia.json`: PRs abertos com status do CI e o check que falhou, itens do Project
  com dias sem movimento, erros das últimas 24 h, fila do `.orq/`.
- **Issue parada:** item do Project fora de "Concluída" sem atualização (issue, PR ligado ou commit na
  branch `feat/<n>-*`) há mais de 2 dias.
- **Log de erros:** `~/.local/state/agentes-hub/erros.jsonl` (`{ts, origem, nivel, texto}`). Escrevem nele:
  `agentes-vigia` (relançou agente, recriou sessão), `orq-wait` (timeout) e o coletor (CI que ficou
  vermelho). Rotação: mantém 7 dias.
- **Resumo da IA** `bin/dia-resumo`: lê só o `dia.json` (metadados: números, títulos, status, nomes de
  check; nunca conteúdo de nota nem logs de aplicação), chama `claude -p --model haiku` com um prompt
  versionado em `prompts/dia-resumo.md` e grava `~/.cache/agents-dash/dia-resumo.md`. Gatilhos: timer
  às 07:30, o coletor quando um PR passa a ter CI vermelho (trava de 1 h) e a tecla `r` no Alt+5. Sem
  rede ou sem cota: mantém o último texto e mostra "resumo de HH:MM (falhou: motivo)".
- **DevVault:** o resumo das 07:30 é acrescentado em `99-Daily-Logs/AAAA-MM-DD.md` numa seção
  `## Cockpit do dia`; as rodadas seguintes atualizam só essa seção. O vault está montado em
  `/mnt/c/Users/user/Documents/DevVault`.
- **Tecla `r`:** refaz o resumo na hora (respeita a trava de 1 min contra cliques repetidos).
- **Testes:** pytest para o coletor (issue parada, PR quebrado, rotação do log) e para a montagem do
  prompt (garante que só campos permitidos entram), mais o check `ci` já existente (shellcheck, ruff,
  gitleaks). Textual tem `App.run_test()` para um teste de fumaça das abas.

- **Teclas:** dentro do Alt+0, `1`–`6` trocam de aba (não focam mais agentes). Focar agentes fica só no
  Alt+1..4 do tmux, que continua com zoom/volta à grade na janela `main`. O rodapé do painel diz isso.
- **Timers** `dia-coleta` (2 min) e `dia-resumo` (07:30) entram no
  `~/claude-config/bootstrap/80-sempre-ligado.sh`, junto do vigia e do agy-cota: um PR no agentes-hub
  (scripts) e um PR pequeno no claude-config (unidades).
- **Nota do DevVault:** se `99-Daily-Logs/AAAA-MM-DD.md` não existe, o `dia-resumo` cria um arquivo mínimo
  com o frontmatter do `_template-daily.md`; se existe, troca só o bloco entre `## Cockpit do dia` e o
  próximo `## `. Escrita atômica (arquivo temporário + rename) e releitura logo antes de gravar; sem trava.
- **Dado pessoal:** títulos de issue/PR e textos de erro passam pela mesma máscara de CPF e e-mail do
  painel web (`painel/serve.py`, `mask`) antes de entrar no prompt, no cache e no vault. Teste cobre.

## Deixado para o construtor

- Cores, bordas e ordem exata das colunas dentro de cada aba (seguir as cores de `COR` de hoje).
- Detalhe que o `Enter` abre em cada lista (modal com o texto inteiro está bom).
- Atalhos dentro das abas além de `1–6`, `Tab`, `j/k`, `PgUp/PgDn`, `r` e `q`.
- Formato exato do prompt do resumo, desde que gere no máximo 5 itens em "o que fazer primeiro",
  cada um com o porquê em uma linha.
