<a href="#arquitetura"><img src="docs/assets/banner.svg" alt="agentes-hub: o orquestrador envia tarefas a claude, codex, agy e agy2 e recebe os resultados" width="100%"></a>

<p><code>&gt;&gt;</code> <a href="#o-que-é">O que é</a> &nbsp;/&nbsp; <a href="#arquitetura">Arquitetura</a> &nbsp;/&nbsp; <a href="#instalação">Instalação</a> &nbsp;/&nbsp; <a href="#comandos">Comandos</a> &nbsp;/&nbsp; <a href="#painéis">Painéis</a> &nbsp;/&nbsp; <a href="#testes-e-validação">Testes</a></p>

<p>
  <a href="https://github.com/enzozon/agentes-hub/actions/workflows/ci.yml"><img src="https://github.com/enzozon/agentes-hub/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/bash-4EAA25?logo=gnubash&logoColor=white" alt="Bash">
  <img src="https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/tmux-1BB91F?logo=tmux&logoColor=white" alt="tmux">
  <img src="https://img.shields.io/badge/Linux%20%C2%B7%20WSL2-333333?logo=linux&logoColor=white" alt="Linux e WSL2">
</p>

## O que é

Kit de orquestração multiagente para desenvolvimento de software. Um **orquestrador** (Claude Code) planeja, delega e revisa. Os **executores** (Claude Code, OpenAI Codex, Antigravity `agy` e um segundo `agy` rodando Claude) trabalham lado a lado em painéis tmux, cada um no seu `git worktree`.

Não há servidor intermediário nem API própria: os agentes são as CLIs oficiais rodando no terminal, e a comunicação é feita por arquivos em `<repo>/.orq/`, fora do git.

<table>
<tr>
<td align="center" width="20%"><img src="docs/assets/agentes/orquestrador.svg" alt="Símbolo do orquestrador" width="96"><br><b>orquestrador</b><br><sub>planeja, delega, revisa</sub></td>
<td align="center" width="20%"><img src="docs/assets/agentes/claude.svg" alt="Símbolo do claude" width="96"><br><b>claude</b><br><sub>regra de negócio, segurança</sub></td>
<td align="center" width="20%"><img src="docs/assets/agentes/codex.svg" alt="Símbolo do codex" width="96"><br><b>codex</b><br><sub>backend, testes, revisão de PR</sub></td>
<td align="center" width="20%"><img src="docs/assets/agentes/agy.svg" alt="Símbolo do agy" width="96"><br><b>agy</b><br><sub>frontend, documentação longa</sub></td>
<td align="center" width="20%"><img src="docs/assets/agentes/agy2.svg" alt="Símbolo do agy2" width="96"><br><b>agy2</b><br><sub>segundo agy, com Claude</sub></td>
</tr>
</table>

| Recurso | Como funciona |
|---|---|
| **Fila de tarefas** | Um arquivo Markdown por pedido, um por resultado e uma linha do tempo em JSONL |
| **Modelo por tarefa** | O nível `leve`, `medio` ou `pesado` escolhe o modelo de cada executor (`config/modelos.toml`) |
| **Revezamento de contexto** | A 70% do contexto, o orquestrador salva o estado, é limpo e retoma |
| **Vigia** | Relança agentes caídos, reanima parados e repassa tarefas de quem ficou sem cota |
| **Painéis ao vivo** | TUI no terminal (Textual) e painel web em 3D |
| **Skills** | `/maestro` (fluxo com portões humanos) e `/orq` (controle dos executores) |

## Arquitetura

### Hub-and-spoke

Toda comunicação passa pelo orquestrador. Executores não falam entre si.

```mermaid
flowchart LR
    U([Você]) --> O[Orquestrador<br/>Claude Code]
    O -->|orq-task| C[claude]
    O -->|orq-task| X[codex]
    O -->|orq-task| A[agy]
    O -->|orq-task| B["agy2 (Claude via agy)"]

    subgraph ORQ[".orq/ no repositório"]
        T[("tarefas/id.md")]
        R[("tarefas/id.resultado.md")]
        E[("eventos.jsonl")]
    end

    O -.escreve.-> T
    C & X & A & B -.respondem.-> R
    R -.orq-wait.-> O
    O -.-> E
    E --> P[agents-dash<br/>painel ao vivo]
```

### Ciclo de uma tarefa

<p align="center">
  <img src="docs/assets/ciclo-tarefa.svg" alt="Animação: o pedido vai do orquestrador ao executor e o resultado volta" width="100%">
</p>

```mermaid
sequenceDiagram
    actor U as Você
    participant O as Orquestrador
    participant E as Executor
    participant G as GitHub

    U->>O: pedido ou issue
    O->>O: classifica (pequena, média, crítica) e escreve a spec
    opt tarefa crítica
        O->>U: aprovação da spec (portão 1)
    end
    O->>E: orq-task com .orq/tarefas/id.md
    E->>E: implementa no worktree, testa e faz commit
    E-->>O: id.resultado.md (até 30 linhas)
    O->>O: valida (lint, testes, gitleaks) e faz revisão cruzada
    O->>G: push da branch e abertura do PR
    G-->>O: CI e revisão
    O->>O: triagem: aplicar, rejeitar ou adiar
    alt tarefa crítica
        O->>U: aprovação do merge (portão 2)
    end
    O->>G: merge (squash)
```

Executores nunca fazem push nem merge. Pedidos de permissão na tela nunca são aprovados pelo tmux.

### Revezamento de contexto

`bin/orq-revezar` acompanha o contexto do painel do orquestrador pelo snapshot da statusline. A partir de `ORQ_REVEZAR_PCT` (padrão 70):

```mermaid
stateDiagram-v2
    [*] --> observando
    observando --> pedido: contexto em 70% e painel ocioso
    pedido --> observando: 30 min sem confirmação
    pedido --> limpando: estado salvo, código confirmado e painel ocioso
    limpando --> feito: conversa nova na mesma janela recebe a retomada
    feito --> [*]
```

- Só age se o `.orq/estado.md` foi atualizado **e** o orquestrador respondeu com o código único pedido.
- Não envia nada com rascunho digitado ou com diálogo aberto. Com o painel ocupado, espera até 10 minutos; depois envia assim mesmo, e o Claude lê o pedido ao fim do passo.
- O revezamento manda `/clear` na mesma janela; as janelas e os executores ficam como estão. A conversa nova recebe o prompt de retomada com o caminho da transcrição anterior. Se a limpeza demorar, a rodada seguinte envia a retomada.
- Sem confirmação em 30 minutos (por exemplo, a cota acabou logo depois do pedido), avisa e pede de novo com outro código. `ORQ_REVEZAR=0` desliga.

### Vigia

`bin/agentes-vigia` é feito para rodar a cada minuto por um agendador, como um `systemd` timer de usuário. O `install.sh` não cria o timer.

```mermaid
flowchart TD
    T([timer de 1 min]) --> S{sessões tmux existem?}
    S -- não --> D[recria o ambiente e avisa]
    S -- sim --> A{agente caiu para o shell<br/>2 vezes seguidas?}
    A -- sim --> L[relança o agente]
    A -- não --> K{tarefa sem resultado}
    L --> K
    K -- pede permissão --> N[só notifica]
    K -- sem cota --> F[repassa ao próximo agente livre]
    K -- tela parada 3 min --> C[manda continuar, até 3 vezes]
    N & F & C --> V[orq-revezar]
```

**Cotas:** a mensagem de limite esgotado é lida no painel e a hora de volta fica em `.orq/limites.json`. A tarefa passa a um executor livre (ordem: codex, agy, agy2, claude), nunca para quem implementou o que está sendo revisado. Se ninguém estiver livre, ela aguarda e é reenviada depois.

## Instalação

**Requisitos:** Linux ou WSL2, `tmux`, `git`, Python 3.12, [`uv`](https://docs.astral.sh/uv/), [`gh`](https://cli.github.com/) autenticado e as CLIs dos agentes que for usar (`claude`, `codex`, `agy`). As notificações e a abertura de janelas pelo `dev` usam recursos do Windows (WSL).

```bash
git clone https://github.com/enzozon/agentes-hub.git ~/code/agentes-hub
~/code/agentes-hub/install.sh
```

O `install.sh` é idempotente e não usa `sudo`:

- cria links de `bin/*` em `~/.local/bin`;
- instala a skill `/orq` em `~/.claude/skills/`;
- faz o `~/.tmux.conf` carregar `tmux/agentes-hub.conf`;
- copia a nota de comandos para o vault Obsidian, se existir.

Depois:

1. A skill `/maestro` é versionada por projeto: copie `skills/maestro/` para `.claude/skills/maestro/` do repositório.
2. Ligue a statusline no `settings.json` do Claude Code (os painéis e o revezamento dependem dela):

```json
"statusLine": { "type": "command", "command": "~/.local/bin/claude-statusline", "refreshInterval": 30 }
```

## Uso rápido

```bash
dev ~/code/meu-projeto        # abre o orquestrador e os executores
```

No terminal do orquestrador, peça em português: *"implemente a issue #12"*, `status`, `fila`, `mensagens <id>`, `pausa codex`, `cancela <id>`.

A delegação também pode ser feita à mão:

```bash
orq-task codex T1 --nivel pesado   # envia .orq/tarefas/T1.md
orq-wait T1                        # espera e imprime o resultado
orq-status                         # fila e últimos eventos
```

## Comandos

| Comando | Função |
|---|---|
| `dev [dir]` | Monta o ambiente: orquestrador de um lado, painel e executores do outro |
| `tmux-dev <sessão> <dir>` | Cria a sessão de execução (janelas `painel`, `dia`, `agentes1`, `agentes2`, `logs`) |
| `tmux-focus <papel>` | Foca ou amplia o painel de um agente |
| `orq-task <agente> <id>` | Zera o contexto, escolhe o modelo e envia a tarefa |
| `orq-wait <id> [timeout]` | Espera o resultado (sai com 124 no timeout) |
| `orq-status [n]` | Tarefas e últimos eventos |
| `orq-evento <tipo> <texto>` | Registra uma decisão na linha do tempo |
| `orq-revezar` | Revezamento de contexto do orquestrador |
| `agentes-vigia` | Uma rodada do vigia |
| `agentes-limpar [--tudo]` | Encerra processos órfãos do Codex |
| `agy-task <id>` / `agy-wait <id>` | Delegação ao `agy` pelo protocolo `.tasks/` |
| `agy-cota` | Lê a cota do Antigravity pelo `/usage` |
| `agents-dash [sessão] [--dia]` | Painel no terminal |
| `painel [--vault V] [--orq D]` | Painel web local |
| `dia-coleta` / `dia-resumo` | Coleta do dia sem IA e resumo com Haiku |
| `claude-statusline` | Modelo, contexto e limites do plano |
| `claude-ultima-sessao <nome> <dir>` | ID da última conversa, usado para retomar |
| `erro-registra` / `notificar` | Log de erros e aviso no desktop |

Referência dos comandos do orquestrador: [`docs/comandos-orquestrador.md`](docs/comandos-orquestrador.md).

### Modelo por tarefa

A linha `nivel:` no pedido, ou `--nivel`, define o modelo (padrão `medio`). O mapa é editável em [`config/modelos.toml`](config/modelos.toml).

| Nível | Quando usar |
|---|---|
| `leve` | Protótipo, texto, documentação, ajuste pequeno |
| `medio` | CRUD, telas, testes |
| `pesado` | Regra de negócio, segurança, migração crítica, depuração difícil |

## Painéis

### Terminal (`agents-dash`)

Seis abas (Agentes, Fila, Mensagens, PRs, Project, Cotas) com estado de cada agente, contexto, tarefa atual e cota das contas. A opção `--dia` abre a visão do dia: PRs com CI quebrado, issues paradas e erros recentes.

| Atalho | Destino |
|---|---|
| `Alt+0` | Painel |
| `Alt+1` a `Alt+4` | claude, codex, agy, agy2 (amplia; repetir volta) |
| `Alt+5` / `Alt+6` | Logs / Dia |
| `1` a `6`, `Tab`, `j`/`k`, `q` | Dentro do painel: abas, rolagem, sair |

### Web (`painel`)

Visualização em 3D, ao vivo, dos agentes lendo e escrevendo notas de um vault Obsidian. Sobe um servidor apenas local e imprime a URL. Usa dados simulados por padrão e eventos reais com `?src=live`. O servidor não expõe o conteúdo das notas e mascara CPF e e-mail nos textos de eventos.

## Testes e validação

```bash
shellcheck -S warning $(grep -lE '^#!.*(bash|sh)' bin/* scripts/*.sh install.sh .githooks/* tests/test_tmux.sh)
uvx ruff check bin/agents-dash.py bin/cockpit_lib.py bin/dia-coleta bin/dia-resumo bin/claude-statusline tests
python3 -m py_compile bin/agents-dash.py bin/cockpit_lib.py bin/dia-coleta bin/dia-resumo bin/claude-statusline
uv run --with pytest --with pytest-asyncio --with rich --with 'textual>=8.2,<9' pytest -q
bash tests/test_tmux.sh                                    # servidor tmux isolado
(cd painel && uv run --with pytest pytest -q)              # painel web
```

O [workflow de CI](.github/workflows/ci.yml) roda shellcheck, ruff, carga da configuração do tmux, testes e `gitleaks` no histórico completo. Mudanças entram por branch `feat/<issue>-<slug>`, PR, CI verde e revisão.

## Estrutura

```text
bin/        comandos (bash e Python)
config/     modelo por nível de tarefa
docs/       referência de comandos, specs e imagens
painel/     painel web (servidor Python e páginas)
prompts/    papéis do orquestrador e dos executores
scripts/    espelho opcional no Windows
skills/     maestro e orq
tests/      pytest e testes de tmux
tmux/       configuração da sessão
```

## Segurança

- Os agentes são instruídos a nunca ler `.env*`, arquivos de credenciais ou segredos.
- Os painéis leem só arquivos locais e consultam o `gh` em modo somente leitura, com cache.
- Permissões não são aprovadas automaticamente; `--force` e push na `main` estão fora do fluxo.

## Limites conhecidos

- Os arquivos lidos pelo painel (transcripts do Claude Code, rollouts do Codex, histórico do `agy`) são internos de cada ferramenta e podem mudar de formato.
- O `agy` não grava a cota em arquivo; ela é lida pela tela do `/usage`.
- O uso do plano do Claude aparece depois da primeira resposta de uma sessão com a statusline ativa.
