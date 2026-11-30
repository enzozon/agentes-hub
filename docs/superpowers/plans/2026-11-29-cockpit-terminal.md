# Cockpit no terminal — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Trocar o `agents-dash` apertado por um painel Textual em abas (Alt+0) e uma tela do Dia (Alt+5), em janelas próprias do tmux, roláveis, com coletor automático e resumo da IA.

**Architecture:** As funções de coleta saem de `bin/agents-dash.py` para `bin/cockpit_lib.py` (mesma lógica, mais a lógica do Dia). O `agents-dash.py` vira um app Textual com dois modos (`painel` e `dia`). O `bin/dia-coleta` (timer, 2 min, sem IA) grava `dia.json`. O `bin/dia-resumo` (timer 07:30, CI vermelho, tecla `r`) chama `claude -p` com Haiku e grava o resumo e a seção do DevVault. Os timers ficam no claude-config.

**Tech Stack:** Python 3.12 com `uv run --script` (PEP 723), Textual `>=8.2,<9` (atual: 8.2.8), rich, bash, tmux, systemd de usuário, `gh` só leitura.

**Spec:** `docs/superpowers/specs/2026-11-29-cockpit-terminal-design.md`

## Global Constraints

- Nada de dependências globais. Os scripts Python usam o cabeçalho PEP 723 e `uv run --quiet --script`.
- Nunca ler `.credentials.json`, `~/.codex/auth.json`, tokens do agy, `.env*` ou `~/.config/secrets/**`.
- `gh` só para leitura, sempre com timeout. Uma falha do `gh` nunca derruba o painel nem o coletor.
- O resumo nunca roda se o 7d passar de **85%** ou o 5h passar de **90%**, e só vale com snapshot de no máximo 1 h. Sem snapshot recente, chama normalmente.
- Haiku: `claude -p --model haiku --tools "" --no-session-persistence --strict-mcp-config`, com timeout de 120 s.
- Gatilhos do resumo e travas: `agenda` (07:30, sem trava), `ci` (trava de 1 h), `manual` (tecla `r`, trava de 60 s). Duas execuções nunca rodam ao mesmo tempo (`fcntl.flock`).
- Tudo que vai para o prompt, o cache ou o vault passa por `mask` (CPF e e-mail) de `painel/serve.py`.
- Issue parada: fora de "Concluída" e sem movimento há **mais de 2 dias**.
- Log de erros: `~/.local/state/agentes-hub/erros.jsonl`, com `{ts, origem, nivel, texto}`, guardado por 7 dias.
- Caches: `~/.cache/agents-dash/dia.json` e `~/.cache/agents-dash/dia-resumo.json`.
- DevVault: `${DEVVAULT_DIR:-/mnt/c/Users/user/Documents/DevVault}/99-Daily-Logs/AAAA-MM-DD.md`, na seção `## Cockpit do dia`.
- Repositórios do Dia: o do `~/.config/agentes-hub/ultimo-dev` primeiro, depois o agentes-hub.
- No máximo 5 itens em "o que fazer primeiro", cada um com o porquê em uma linha.
- Fluxo: issue no agentes-hub, branch `feat/<issue>-cockpit-terminal`, PR com `Closes #<issue>`, `ci` verde, revisão do Codex, merge com `--auto --squash --delete-branch`. Nunca push na `main`, nunca `--force`.

## Review Focus

1. **`gh` sem autenticação ou sem rede dentro do systemd.** O coletor grava `erro` no repositório afetado, e o Dia mostra "gh: <erro>" em vez de travar ou sumir. Teste na Task 2.
2. **`dia.json` ausente ou corrompido no primeiro uso.** O Dia mostra "coletando…" e não quebra. Teste na Task 5.
3. **`claude` ausente, com timeout ou saída diferente de 0 no systemd.** O resumo mantém o último texto e marca `estado: "falhou"` com o motivo. Teste na Task 3.
4. **Terminal pequeno (80×24).** As 6 abas e o Dia abrem, e `pagedown` rola sem erro. Teste na Task 4 e na Task 5.
5. **Alt+0 apertado na `orq` sem a sessão `crm-dev`.** Aparece uma mensagem do tmux e o comando não falha. Teste na Task 6.

---

### Task 1: `cockpit_lib.py` — extrair a coleta e criar o log de erros

**Files:**
- Create: `bin/cockpit_lib.py` (Python puro, sem cabeçalho uv; importado pelos scripts. O CPython resolve o symlink de `~/.local/bin`, então `sys.path[0]` é `bin/`)
- Create: `bin/erro-registra` (bash)
- Modify: `bin/agents-dash.py` (remover as funções movidas e importar de `cockpit_lib`)
- Create: `tests/test_cockpit_lib.py`, `tests/conftest.py` (põe `bin/` e `painel/` no `sys.path`)

**Interfaces:**
- Produces (movidos sem mudar o comportamento): `sh`, `tail_json`, `idade`, `ate`, `barra`, `Cache`, `sessao_alvo`, `paineis`, `snapshots`, `cotas_claude`, `ferramenta`, `dados_claude`, `dados_codex`, `dados_orq`, `tarefa_atual`, `gh_prs`, `gh_project`, `dados_sistema`, `COR`, `HOME`, `SNAPS`.
- Produces (novos):
  - `ERROS: Path` = `~/.local/state/agentes-hub/erros.jsonl`
  - `registra_erro(origem: str, nivel: str, texto: str, ts: float | None = None, arq: Path = ERROS) -> None`: `nivel` ∈ `erro|aviso`; o texto passa por `mask`.
  - `erros_desde(segundos: float, agora: float | None = None, arq: Path = ERROS) -> list[dict]`: o mais novo primeiro.
  - `poda_erros(dias: int = 7, agora: float | None = None, arq: Path = ERROS) -> int`: reescreve o arquivo de forma atômica e devolve quantas linhas removeu.
  - `mask`: reexportado de `painel/serve.py` (`from serve import mask`).
- `bin/erro-registra <origem> <nivel> <texto…>`: acrescenta uma linha JSON (`python3 -I -c` com `json.dumps`) e cria a pasta se faltar. Sai com 0 mesmo se falhar, porque nunca derruba quem chamou.

- [ ] **Step 1: Escrever os testes que falham**

```python
def test_registra_e_le_erro(tmp_path):
    arq = tmp_path / "erros.jsonl"
    registra_erro("vigia", "aviso", "codex relançado", ts=1000.0, arq=arq)
    assert erros_desde(86400, agora=2000.0, arq=arq) == [{"ts": 1000.0, "origem": "vigia", "nivel": "aviso", "texto": "codex relançado"}]

def test_registra_mascara_cpf(tmp_path):
    arq = tmp_path / "erros.jsonl"
    registra_erro("coleta", "erro", "falhou p/ 123.456.789-09", ts=1.0, arq=arq)
    assert "[CPF]" in erros_desde(10, agora=2.0, arq=arq)[0]["texto"]

def test_erros_desde_ignora_antigos_e_linha_quebrada(tmp_path):
    arq = tmp_path / "erros.jsonl"
    arq.write_text('{"ts": 1, "origem": "a", "nivel": "erro", "texto": "x"}\nlixo\n')
    registra_erro("b", "erro", "y", ts=100_000.0, arq=arq)
    assert [e["origem"] for e in erros_desde(86400, agora=100_001.0, arq=arq)] == ["b"]

def test_poda_mantem_7_dias(tmp_path):
    arq = tmp_path / "erros.jsonl"
    registra_erro("a", "erro", "velho", ts=0.0, arq=arq)
    registra_erro("b", "erro", "novo", ts=8 * 86400.0, arq=arq)
    assert poda_erros(7, agora=8 * 86400.0 + 1, arq=arq) == 1
    assert [e["origem"] for e in erros_desde(1e9, agora=9e5, arq=arq)] == ["b"]

def test_erro_registra_bash(tmp_path):
    env = {**os.environ, "HOME": str(tmp_path)}
    subprocess.run([BIN / "erro-registra", "vigia", "aviso", "codex", "caiu"], env=env, check=True)
    linha = json.loads((tmp_path / ".local/state/agentes-hub/erros.jsonl").read_text())
    assert (linha["origem"], linha["nivel"], linha["texto"]) == ("vigia", "aviso", "codex caiu")
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `uv run --with pytest --with rich pytest -q tests/test_cockpit_lib.py`
Expected: FAIL com `ModuleNotFoundError: cockpit_lib`

- [ ] **Step 3: Criar `cockpit_lib.py`**, movendo as funções listadas de `agents-dash.py` sem mudar o comportamento, e acrescentar `registra_erro`, `erros_desde` e `poda_erros`. Criar também `bin/erro-registra` (`set -euo pipefail`, `|| true` no final).
- [ ] **Step 4: Rodar os testes e ver passar.** Depois rodar `uvx ruff check bin/agents-dash.py bin/cockpit_lib.py`, `python3 -m py_compile bin/agents-dash.py bin/cockpit_lib.py` e `shellcheck -S warning bin/erro-registra`. O `agents-dash` antigo ainda tem que abrir: `timeout 5 bin/agents-dash crm-dev` termina sem traceback.
- [ ] **Step 5: Ligar o log de erros.** Em `bin/agentes-vigia`, chamar `"$HUB/bin/erro-registra" vigia aviso "<o mesmo texto do notificar>"` ao lado dos dois `notificar`. Em `bin/orq-wait`, antes do `exit 124`, chamar `"$HUB/bin/erro-registra" orq-wait erro "timeout $ID ($AG) em ${TO}s"` (achar o `HUB` como os outros scripts fazem). Rodar o `shellcheck` nos dois.
- [ ] **Step 6: Commit** — `refactor(painel): coleta em cockpit_lib + log de erros (erro-registra)`

---

### Task 2: `dia-coleta` — dados do Dia sem IA

**Files:**
- Modify: `bin/cockpit_lib.py`
- Create: `bin/dia-coleta` (shebang `#!/usr/bin/env -S uv run --quiet --script`, sem dependências)
- Test: `tests/test_dia.py`

**Interfaces:**
- Consumes: `gh_prs`, `gh_project`, `sh`, `registra_erro`, `erros_desde`, `poda_erros`, `mask` (Task 1).
- Produces em `cockpit_lib`:
  - `DIA_JSON = HOME / ".cache/agents-dash/dia.json"`
  - `ci_quebrado(pr: dict) -> list[str]`: nomes dos checks com `FAILURE|ERROR|CANCELLED` no `statusCheckRollup` (lista vazia = não quebrado).
  - `ultimo_movimento(issue: dict, prs: list[dict], refs: dict[str, float]) -> float`: o maior valor entre `issue["updatedAt"]` (ISO), o `updatedAt` dos PRs cujo `headRefName` começa com `feat/<n>-` e os valores de `refs` (nome do ref → epoch) que casam com `origin/feat/<n>-`.
  - `paradas(itens: list[dict], issues: list[dict], prs: list[dict], refs: dict[str, float], agora: float, dias: float = 2) -> list[dict]`: devolve `{numero, titulo, status, dias}`, sem itens com status "Concluída" e com `dias > 2`, do mais parado para o menos.
  - `coleta_repo(raiz: Path, agora: float) -> dict` devolve `{repo, prs_quebrados: [{numero, titulo, checks, desde}], paradas: [...], fila: [...], erro: str | None}`. Usa `gh pr list` (já inclui `updatedAt`), `gh issue list --state open --json number,title,updatedAt --limit 100`, `gh_project` e `git for-each-ref refs/remotes/origin/feat/ --format='%(refname:short) %(committerdate:unix)'`. Qualquer exceção vira `erro` com mensagem mascarada.
  - `novos_quebrados(antes: dict | None, agora: dict) -> list[str]`: chaves `repo#numero` que estão quebradas agora e não estavam antes.
- `bin/dia-coleta`: monta os repos (o `ultimo-dev` primeiro e depois o agentes-hub, sem duplicar), grava `DIA_JSON` de forma atômica (`{ts, repos: [...], erros: erros_desde(86400)}`) e roda `poda_erros()`. Para cada chave de `novos_quebrados`, chama `registra_erro("coleta", "erro", "CI vermelho em <chave>: <checks>")` e dispara `dia-resumo --motivo ci` destacado (`subprocess.Popen(..., start_new_session=True)`); a trava de 1 h fica no `dia-resumo`.

- [ ] **Step 1: Testes que falham**

```python
def test_ci_quebrado():
    pr = {"statusCheckRollup": [{"name": "ci", "conclusion": "FAILURE"}, {"name": "lint", "conclusion": "SUCCESS"}]}
    assert ci_quebrado(pr) == ["ci"]
    assert ci_quebrado({"statusCheckRollup": []}) == []

def test_parada_considera_pr_e_branch():
    agora = 10 * 86400.0
    issue = {"number": 10, "title": "Descoberta", "updatedAt": "1970-01-02T00:00:00Z"}  # dia 1
    item = {"status": "Em análise", "content": {"number": 10, "title": "Descoberta"}}
    assert paradas([item], [issue], [], {}, agora)[0]["dias"] == 9
    refs = {"origin/feat/10-descoberta": agora - 3600}
    assert paradas([item], [issue], [], refs, agora) == []

def test_concluida_nunca_e_parada():
    item = {"status": "Concluída", "content": {"number": 3, "title": "x"}}
    assert paradas([item], [{"number": 3, "title": "x", "updatedAt": "1970-01-01T00:00:00Z"}], [], {}, 1e9) == []

def test_novos_quebrados():
    antes = {"repos": [{"repo": "crm", "prs_quebrados": [{"numero": 1}]}]}
    agora = {"repos": [{"repo": "crm", "prs_quebrados": [{"numero": 1}, {"numero": 2}]}]}
    assert novos_quebrados(antes, agora) == ["crm#2"]
    assert novos_quebrados(None, agora) == ["crm#1", "crm#2"]

def test_coleta_repo_gh_falhando_nao_explode(tmp_path, monkeypatch):  # Review Focus 1
    monkeypatch.setattr(cockpit_lib, "gh_prs", lambda r: (_ for _ in ()).throw(RuntimeError("gh: not logged in")))
    r = coleta_repo(tmp_path, 0.0)
    assert r["erro"].startswith("gh") and r["prs_quebrados"] == []
```

- [ ] **Step 2: Rodar e ver falhar** — `uv run --with pytest --with rich pytest -q tests/test_dia.py`, falhando com `ImportError`.
- [ ] **Step 3: Implementar** as funções e o `bin/dia-coleta`.
- [ ] **Step 4: Testes passam.** Rodar `bin/dia-coleta` à mão e conferir com `python3 -m json.tool ~/.cache/agents-dash/dia.json` que há 2 repos.
- [ ] **Step 5: Commit** — `feat(dia): coletor de PRs quebrados, issues paradas e erros`

---

### Task 3: `dia-resumo` — texto da IA, travas, cota e DevVault

**Files:**
- Modify: `bin/cockpit_lib.py`
- Create: `bin/dia-resumo` (uv script, sem dependências), `prompts/dia-resumo.md`
- Test: `tests/test_resumo.py`

**Interfaces:**
- Consumes: `DIA_JSON`, `snapshots`, `cotas_claude`, `mask`.
- Produces em `cockpit_lib`:
  - `RESUMO_JSON = HOME / ".cache/agents-dash/dia-resumo.json"`, com o formato `{ts, estado: "ok"|"pausado"|"falhou", motivo: str, texto: str, gatilho: str}`. Em "pausado" ou "falhou", o `texto` continua sendo o do último "ok".
  - `entrada_prompt(dia: dict) -> dict`: lista de campos permitidos `{repos: [{repo, erro, prs_quebrados: [{numero, titulo, checks, desde}], paradas: [{numero, titulo, status, dias}]}], erros: [{ts, origem, nivel, texto}]}`. Todo texto passa por `mask`, e qualquer outro campo é descartado.
  - `cota_bloqueia(snaps: list[dict], agora: float) -> str | None`: devolve `"cota alta (7d NN%)"` ou `"cota alta (5h NN%)"` quando 7d > 85 ou 5h > 90 numa conta com dado de no máximo 3600 s. Caso contrário devolve `None`.
  - `trava_ok(arq: Path, segundos: float, agora: float) -> bool`: `True` se o arquivo não existe ou se o mtime é mais antigo que `segundos`.
  - `atualiza_secao(nota: str, corpo: str, hoje: str) -> str`: se `nota` está vazia, cria o frontmatter (`type: daily`, `date: <hoje>`, `tags: [daily]`, `ai-first: true`) mais `## Cockpit do dia`. Se a seção existe, troca o trecho até o próximo `## ` ou o fim. Se não existe, acrescenta no fim. Nunca duplica.
- `bin/dia-resumo --motivo {agenda,ci,manual}`:
  1. Pega o `flock` em `~/.cache/agents-dash/dia-resumo.lock`. Se estiver ocupado, sai com 0.
  2. Trava por gatilho (arquivo `dia-resumo.trava-<motivo>`): `ci` 3600 s, `manual` 60 s, `agenda` sem trava.
  3. Se `cota_bloqueia` devolver algo, grava `estado: pausado` e para.
  4. Monta o prompt (`prompts/dia-resumo.md` + JSON de `entrada_prompt`) e roda `claude -p --model haiku --tools "" --no-session-persistence --strict-mcp-config` com `cwd` em `~/.cache/agents-dash` e timeout de 120 s. O prompt vai pelo stdin.
  5. Se a saída for 0 com texto não vazio: grava `ok`, a nota do vault (escrita atômica, relendo o arquivo logo antes) e `touch` na trava. Se houver erro (`FileNotFoundError`, `TimeoutExpired`, saída diferente de 0): grava `falhou` com o motivo (primeira linha do stderr, mascarada) e mantém o texto anterior.
- `prompts/dia-resumo.md`, em português e sem marcas: "Você recebe um JSON com PRs com CI vermelho, issues paradas e erros das últimas 24 h, de até 2 repositórios. Escreva no máximo 5 itens numerados em 'o que fazer primeiro', em ordem de urgência (CI vermelho > erro repetido > issue parada mais antiga), cada um com o porquê em uma linha. Depois, uma linha 'Resto do dia:'. Use só o que está no JSON; se não houver nada, diga 'Nada urgente.'"

- [ ] **Step 1: Testes que falham**

```python
def test_entrada_prompt_so_campos_permitidos():
    dia = {"ts": 1, "segredo": "x", "repos": [{"repo": "crm", "erro": None, "extra": 1,
           "prs_quebrados": [{"numero": 2, "titulo": "fix 123.456.789-09", "checks": ["ci"], "desde": 5, "url": "u"}],
           "paradas": []}], "erros": []}
    e = entrada_prompt(dia)
    assert "segredo" not in e and "extra" not in e["repos"][0] and "url" not in e["repos"][0]["prs_quebrados"][0]
    assert "[CPF]" in e["repos"][0]["prs_quebrados"][0]["titulo"]

def test_cota_bloqueia():
    s = [{"_written_at": 1000, "_mtime": 1000, "rate_limits": {"seven_day": {"used_percentage": 89}}}]
    assert cota_bloqueia(s, 1500) == "cota alta (7d 89%)"
    assert cota_bloqueia(s, 1000 + 3601) is None          # snapshot velho: não bloqueia
    s5 = [{"_written_at": 1, "_mtime": 1, "rate_limits": {"five_hour": {"used_percentage": 91}}}]
    assert cota_bloqueia(s5, 2) == "cota alta (5h 91%)"

def test_trava(tmp_path):
    t = tmp_path / "trava"
    assert trava_ok(t, 60, 0)
    t.touch(); os.utime(t, (100, 100))
    assert not trava_ok(t, 60, 120) and trava_ok(t, 60, 161)

def test_atualiza_secao():
    nova = atualiza_secao("", "1. x", "2026-11-29")
    assert nova.startswith("---\n") and "## Cockpit do dia\n\n1. x" in nova
    com_outra = nova + "\n## Notas\n\nfica\n"
    troca = atualiza_secao(com_outra, "1. y", "2026-11-29")
    assert troca.count("## Cockpit do dia") == 1 and "1. y" in troca and "1. x" not in troca and "fica" in troca
    assert "## Cockpit do dia" in atualiza_secao("# Dia\n\ntexto\n", "1. z", "2026-11-29")

def test_resumo_claude_falha_mantem_texto(tmp_path, monkeypatch):  # Review Focus 3
    # PATH sem `claude`; RESUMO_JSON prévio com estado ok e texto "antigo"
    ...  # rodar main(["--motivo", "manual"]) com HOME=tmp_path; espera estado == "falhou" e texto == "antigo"
```

O último teste chama `main(argv)` do `dia-resumo` carregado com `importlib.util.spec_from_file_location`, usando um `HOME` temporário e `DEVVAULT_DIR` apontando para `tmp_path`.

- [ ] **Step 2: Rodar e ver falhar.**
- [ ] **Step 3: Implementar** as funções, `bin/dia-resumo` (com `def main(argv: list[str] | None = None) -> int`) e o prompt.
- [ ] **Step 4: Testes passam.** Rodar uma vez de verdade: `bin/dia-resumo --motivo manual && python3 -m json.tool ~/.cache/agents-dash/dia-resumo.json`. Esperado: `estado` igual a `ok` ou `pausado`, com o motivo. Se for `ok`, conferir a seção na nota de hoje do DevVault.
- [ ] **Step 5: Commit** — `feat(dia): resumo da IA (haiku) com travas, guarda de cota e nota no DevVault`

---

### Task 4: `agents-dash` em Textual — modo painel com 6 abas

**Files:**
- Modify: `bin/agents-dash.py` (cabeçalho PEP 723: `dependencies = ["rich>=13", "textual>=8.2,<9"]`; trocar `render`/`main` por um app)
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: tudo de `cockpit_lib` (Task 1).
- Produces:
  - `class Cockpit(App)`: `__init__(self, sessao: str, modo: str)`, com `modo` ∈ `painel|dia`. `set_interval(2.0, self.atualiza)` e `atualiza()` sem argumentos. Qualquer exceção ao atualizar vira o texto `erro ao desenhar: …` no bloco, sem derrubar o app (mesma regra de hoje).
  - Funções puras que devolvem renderables do rich (reaproveitando o `render` atual, mas **sem `corta()`**: o texto quebra a linha): `cabecalho(sessao, raiz, si) -> Text`, `bloco_agentes(...)` (cards um embaixo do outro; o Claude mostra os subagentes com tipo, descrição e se terminou; Codex e agy mostram `subagentes n/d (provedor não expõe)`), `bloco_fila(orq)` (todas as tarefas, não só as 8 últimas), `bloco_mensagens(orq)` (até as 200 últimas), `bloco_prs(prs, erro)`, `bloco_project(proj)` (todos os itens abertos), `bloco_cotas(snaps, cx, agy)`.
  - Modo painel: `Static` no cabeçalho e `TabbedContent` com `TabPane` de ids `agentes, fila, mensagens, prs, project, cotas`, títulos `1 Agentes … 6 Cotas`. Cada aba é um `VerticalScroll` com um `Static`.
  - BINDINGS: `1`–`6` mudam `TabbedContent.active`, `tab`/`shift+tab` vão para a próxima/anterior, `j`/`k` rolam uma linha, `pageup`/`pagedown` rolam a página, `q` sai. Rodapé: `1-6 abas · Tab · j/k PgUp/PgDn rola · Alt+1..4 agentes · Alt+5 dia · q sai`.
  - CLI: `agents-dash [sessão] [--dia]`.

- [ ] **Step 1: Testes que falham**

```python
async def test_abas_trocam_e_rolam():  # Review Focus 4
    app = Cockpit("crm-dev-teste", "painel")
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.press("3")
        assert app.query_one(TabbedContent).active == "mensagens"
        await pilot.press("6", "pagedown", "j")
        assert app.query_one(TabbedContent).active == "cotas"

def test_bloco_fila_nao_corta():
    orq = {"tarefas": [{"id": "B12", "agente": "codex", "status": "pronta", "titulo": "x" * 120, "inicio": 1, "fim": 61}] * 12, "eventos": []}
    txt = render_texto(bloco_fila(orq), largura=80)  # helper do teste: Console(width=80, record=True)
    assert "…" not in txt and txt.count("B12") == 12
```

Configurar `pytest-asyncio` com `asyncio_mode = "auto"` num `tests/pytest.ini` (ou no `conftest.py`).

- [ ] **Step 2: Rodar e ver falhar** — `uv run --with pytest --with pytest-asyncio --with rich --with 'textual>=8.2,<9' pytest -q tests/test_app.py`
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Testes passam, mais ruff e py_compile.** Abrir à mão: `bin/agents-dash crm-dev`, trocar de aba com 1–6, rolar com a roda do mouse e sair com `q`.
- [ ] **Step 5: Commit** — `feat(painel): agents-dash em Textual com 6 abas roláveis`

---

### Task 5: modo Dia (Alt+5) no app

**Files:**
- Modify: `bin/agents-dash.py`
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: `DIA_JSON`, `RESUMO_JSON` (Tasks 2 e 3), `Cockpit` (Task 4).
- Produces:
  - `bloco_dia(dia: dict | None, resumo: dict | None, agora: float) -> Group`, com as seções nesta ordem: cabeçalho `DIA · <dia da semana dd/mm>` mais `resumo da IA: HH:MM` (ou `resumo pausado: <motivo>` / `resumo de HH:MM (falhou: <motivo>)`); `O QUE FAZER PRIMEIRO` (o texto do resumo); `PRs QUEBRADOS`; `ISSUES PARADAS (sem movimento > 2 dias)`; `ERROS 24h`. Dentro de cada seção, um subtítulo por repositório. Com `dia is None` ou JSON inválido, mostra `coletando… (dia-coleta ainda não rodou)`. Um repo com `erro` mostra `gh: <erro>`.
  - O modo `dia` é um `VerticalScroll` com um `Static`, que relê os dois JSON a cada 2 s.
  - Tecla `r`: `subprocess.Popen([BIN/"dia-resumo", "--motivo", "manual"], start_new_session=True)` e um aviso `notify("refazendo resumo…")`. As teclas `j`/`k`/`PgUp`/`PgDn` e `q` funcionam como no painel.

- [ ] **Step 1: Testes que falham**

```python
def test_dia_sem_dados():  # Review Focus 2
    assert "coletando" in render_texto(bloco_dia(None, None, 0), 80)

def test_dia_completo():
    dia = {"ts": 0, "erros": [{"ts": 0, "origem": "vigia", "nivel": "aviso", "texto": "codex relançado"}],
           "repos": [{"repo": "crm-schmid", "erro": None, "prs_quebrados": [{"numero": 27, "titulo": "chore", "checks": ["ci"], "desde": 0}],
                      "paradas": [{"numero": 10, "titulo": "Descoberta", "status": "Em análise", "dias": 4}]},
                     {"repo": "agentes-hub", "erro": "gh: not logged in", "prs_quebrados": [], "paradas": []}]}
    res = {"ts": 0, "estado": "pausado", "motivo": "cota alta (7d 89%)", "texto": "1. Corrigir #27", "gatilho": "agenda"}
    t = render_texto(bloco_dia(dia, res, 3600), 80)
    for s in ("O QUE FAZER PRIMEIRO", "1. Corrigir #27", "#27", "#10", "4d", "codex relançado", "gh: not logged in", "pausado"):
        assert s in t

async def test_dia_abre_em_80x24():
    async with Cockpit("x", "dia").run_test(size=(80, 24)) as pilot:
        await pilot.press("pagedown", "k")
```

- [ ] **Step 2: Rodar e ver falhar.**
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Testes passam.** Abrir à mão `bin/agents-dash crm-dev --dia` e apertar `r`. Em até 2 minutos o cabeçalho muda de hora ou mostra pausado/falhou.
- [ ] **Step 5: Commit** — `feat(dia): tela do Dia com resumo, PRs quebrados, paradas e erros`

---

### Task 6: tmux — janelas `painel`/`dia` em tela cheia e Alt+0/Alt+5 de qualquer sessão

**Files:**
- Modify: `bin/tmux-dev`, `bin/tmux-focus`, `tmux/agentes-hub.conf`, `.github/workflows/ci.yml`
- Test: `tests/test_tmux.sh` (bash, usa um servidor tmux isolado `-L`)

**Interfaces:**
- Consumes: `agents-dash [sessão] [--dia]` (Tasks 4 e 5).
- Produces:
  - `tmux-dev` cria, nesta ordem, as janelas `painel` (pane com `@role painel` e respawn em loop de `agents-dash $S`), `dia` (`@role dia`, loop de `agents-dash $S --dia`), `main` (claude | codex | agy em 3 colunas, sem o painel) e `logs`. Para detectar o layout antigo, o teste passa a ser "não existe pane com `@role dia`", com a mesma mensagem de hoje mandando recriar.
  - `tmux-focus <papel>`: procura o pane na sessão atual. Se não achar, procura na sessão de `tmux show-environment -t <atual> ORQ_SESSION` (ou `crm-dev`). Para `painel` e `dia`, só faz `select-window` (a janela já é tela cheia, sem zoom). Para os outros papéis, mantém a lógica de zoom de hoje. Se não achar em lugar nenhum, mostra `display-message "painel '<papel>' não existe (sessão <s>)"` e sai com 0.
  - `agentes-hub.conf`: `bind -n M-5 run-shell "~/.local/bin/tmux-focus dia"`; o `status-right` ganha `Alt+5 dia`; o `WheelUpPane` trata `painel` e `dia` iguais (o Textual recebe o mouse e não entra no modo de cópia).
  - CI: a etapa do tmux passa a contar `M-[0-5]` e exige `6` (`test "$(…)" -eq 6`). A etapa ruff/py_compile inclui `bin/cockpit_lib.py`, `bin/dia-coleta` e `bin/dia-resumo`. Nova etapa: `uv run --with pytest --with pytest-asyncio --with rich --with 'textual>=8.2,<9' pytest -q tests` e `bash tests/test_tmux.sh`.

- [ ] **Step 1: Teste que falha** (`tests/test_tmux.sh`): com `TMUX_DEV_NOSTART=1 TMUX_DEV_NOATTACH=1` e um `TMUX_TMPDIR` temporário, roda `tmux-dev t1 /tmp`. Depois confere que `list-windows -F '#W'` é `painel dia main logs`, que existe `@role dia` e que a janela `main` tem 3 panes. Cria também uma sessão `o1` com `ORQ_SESSION=t1` e roda `tmux-focus dia` com o cliente nela. A janela ativa de `t1` tem que virar `dia`. Por fim, `tmux-focus dia` com `ORQ_SESSION=nao-existe` tem que sair com 0 (Review Focus 5).
- [ ] **Step 2: Rodar e ver falhar** — `bash tests/test_tmux.sh`
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Teste passa, mais shellcheck.** Recriar a sessão real (`tmux kill-session -t crm-dev; dev`) e conferir que, apertando Alt+0 e Alt+5 na janela do Orquestrador, a janela da direita troca e a da esquerda não muda.
- [ ] **Step 5: Commit** — `feat(tmux): janelas painel e dia em tela cheia; Alt+5; foco entre sessões`

---

### Task 7: docs, PR no agentes-hub

**Files:**
- Modify: `README.md` (tabela de arquivos: `dia-coleta`, `dia-resumo`, `erro-registra`, `cockpit_lib.py`; atalhos com Alt+5 e as teclas das abas), `AGENTS.md` (comandos de validação com os arquivos novos e o pytest)

- [ ] **Step 1:** Atualizar README e AGENTS.md.
- [ ] **Step 2:** Validação completa local: shellcheck, ruff, py_compile, `pytest -q tests`, `bash tests/test_tmux.sh`, `gitleaks git --redact`.
- [ ] **Step 3:** Criar a issue no agentes-hub ("Cockpit no terminal: abas no Alt+0 e tela do Dia no Alt+5"), renomear a branch para `feat/<n>-cockpit-terminal`, fazer push e abrir o PR com `Closes #<n>`. Depois `gh pr merge --auto --squash --delete-branch` com o `ci` verde. Tratar a revisão do Codex (até 2 rodadas).
- [ ] **Step 4:** Depois do merge: `git switch main && git pull` no checkout principal.

---

### Task 8: timers no claude-config

**Files:**
- Modify: `~/claude-config/bootstrap/80-sempre-ligado.sh` (em worktree e branch próprios do claude-config)

**Interfaces:**
- Consumes: `dia-coleta`, `dia-resumo` instalados em `~/.local/bin` (o `install.sh` do hub já liga `bin/*`).

- [ ] **Step 1:** Acrescentar `dia-coleta` e `dia-resumo` à checagem `command -v` e criar as unidades:
  - `unidade dia-coleta "/bin/bash -lc '$HOME/.local/bin/dia-coleta'" "OnUnitInactiveSec=2min"`
  - `unidade dia-resumo "/bin/bash -lc '$HOME/.local/bin/dia-resumo --motivo agenda'" "OnCalendar=*-*-* 07:30:00"`
  - Incluir os dois no `enable --now` e no `grep` final. O `bash -lc` carrega o PATH do `mise`, do `uv` e do `claude`, como o `mise-upgrade` já faz.
- [ ] **Step 2:** `shellcheck -S warning bootstrap/80-sempre-ligado.sh`. Rodar o script e conferir `systemctl --user list-timers | grep dia-`. Esperado: 2 linhas. Depois de 2 min, `journalctl --user -u dia-coleta -n 5` sem erro, e o `dia.json` com `ts` recente.
- [ ] **Step 3:** Issue, PR com `Closes #<n>` e merge automático com o `ci` verde, como na Task 7.

---

### Task 9: registro

- [ ] Registrar no DevVault com `/obsidian-second-brain:obsidian-log` (sessão) e `/obsidian-second-brain:obsidian-decide` (decisão: Textual em abas, resumo pelo Haiku com guarda de cota). Atualizar `02-Projetos/agentes-hub.md` com o Alt+5.
