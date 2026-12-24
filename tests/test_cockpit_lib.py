import json
import os
import subprocess
from pathlib import Path

import pytest

import cockpit_lib
from cockpit_lib import ctx_pct, erros_desde, poda_erros, registra_erro

BIN = Path(__file__).resolve().parent.parent / "bin"


def test_registra_e_le_erro(tmp_path):
    arq = tmp_path / "erros.jsonl"
    registra_erro("vigia", "aviso", "codex relançado", ts=1000.0, arq=arq)
    assert erros_desde(86400, agora=2000.0, arq=arq) == [{"ts": 1000.0, "origem": "vigia", "nivel": "aviso", "texto": "codex relançado"}]


def test_registra_mascara_cpf(tmp_path):
    arq = tmp_path / "erros.jsonl"
    registra_erro("coleta", "erro", "falhou p/ 123.456.789-09", ts=1.0, arq=arq)
    assert "[CPF]" in erros_desde(10, agora=2.0, arq=arq)[0]["texto"]


def test_erros_desde_mascara_linha_crua(tmp_path):
    arq = tmp_path / "erros.jsonl"
    arq.write_text('{"ts": 1, "origem": "a", "nivel": "erro", "texto": "x 123.456.789-09"}\n')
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


def test_erro_registra_sem_args_sai_0(tmp_path):
    env = {**os.environ, "HOME": str(tmp_path)}
    assert subprocess.run([BIN / "erro-registra"], env=env).returncode == 0
    assert not (tmp_path / ".local/state/agentes-hub/erros.jsonl").exists()


def test_poda_ignora_ts_string(tmp_path):
    arq = tmp_path / "erros.jsonl"
    arq.write_text('{"ts": "abc", "origem": "a", "nivel": "erro", "texto": "x"}\n')
    registra_erro("b", "erro", "y", ts=100.0, arq=arq)
    assert poda_erros(7, agora=200.0, arq=arq) == 1
    assert [e["origem"] for e in erros_desde(1e9, agora=300.0, arq=arq)] == ["b"]


def test_prs_painel_ignora_repos(monkeypatch, tmp_path):
    import cockpit_lib
    import json as _json
    (tmp_path / ".config/agents-dash").mkdir(parents=True)
    (tmp_path / ".config/agents-dash/prs-ignorar").write_text("# comentário\ntato\nenzozon/cotafrete\n")
    monkeypatch.setattr(cockpit_lib, "HOME", tmp_path)
    repo = lambda n: {"name": n, "nameWithOwner": f"enzozon/{n}"}  # noqa: E731

    class R:
        returncode, stderr = 0, ""

        def __init__(self, dados):
            self.stdout = _json.dumps(dados)

    def run(cmd, **k):
        if cmd[1:3] == ["repo", "view"]:
            return subprocess.CompletedProcess(cmd, 0, "enzozon\n", "")
        if "--merged" in cmd:
            return R([{"number": 1, "title": "m", "repository": repo("tato"), "closedAt": "x"},
                      {"number": 2, "title": "m", "repository": repo("crm-schmid"), "closedAt": "y"}])
        if cmd[1] == "search":
            return R([{"repository": repo(n)} for n in ("tato", "cotafrete", "crm-schmid")])
        return R([{"number": 35, "title": "t", "statusCheckRollup": [], "isDraft": False, "updatedAt": "z"}])
    monkeypatch.setattr(cockpit_lib.subprocess, "run", run)
    d = cockpit_lib.gh_prs_painel("/x")
    assert [p["repo"] for p in d["abertos"]] == ["crm-schmid"]
    assert [p["repo"] for p in d["mesclados"]] == ["crm-schmid"]


def test_ctx_sobre_300k():
    assert cockpit_lib.JANELA == int(os.environ.get("AGENTS_CTX_JANELA", 300_000))
    assert ctx_pct(cockpit_lib.JANELA / 2) == 50
    assert ctx_pct(0) is None and ctx_pct(None) is None


def test_ctx_codex_sobre_300k(monkeypatch, tmp_path):
    monkeypatch.setattr(cockpit_lib, "HOME", tmp_path)
    d = tmp_path / ".codex/sessions/2026"
    d.mkdir(parents=True)
    linhas = [{"type": "session_meta", "payload": {"cwd": str(tmp_path), "originator": "codex_cli"}},
              {"type": "event_msg", "payload": {"type": "token_count", "info": {
                  "model_context_window": 1_000_000, "last_token_usage": {"input_tokens": 75_000}}}}]
    (d / "rollout-x.jsonl").write_text("\n".join(json.dumps(x) for x in linhas) + "\n")
    assert cockpit_lib.dados_codex(tmp_path)["painel"]["ctx"] == ctx_pct(75_000)


def test_statusline_ctx_usa_used_percentage(tmp_path):
    env = {**os.environ, "HOME": str(tmp_path), "AGENTS_CTX_JANELA": "300000"}
    entrada = json.dumps({"session_id": "s", "context_window": {"total_input_tokens": 339_000, "used_percentage": 85}})
    out = subprocess.run([BIN / "claude-statusline"], input=entrada, env=env, capture_output=True, text=True, check=True).stdout
    assert "85%" in out and "113%" not in out


def test_statusline_ctx_sem_used_percentage_cai_na_janela(tmp_path):
    env = {**os.environ, "HOME": str(tmp_path), "AGENTS_CTX_JANELA": "300000"}
    entrada = json.dumps({"session_id": "s", "context_window": {"total_input_tokens": 150_000}})
    out = subprocess.run([BIN / "claude-statusline"], input=entrada, env=env, capture_output=True, text=True, check=True).stdout
    assert "50%" in out


def test_orq_task_aceita_agy2(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".orq/tarefas").mkdir(parents=True)
    (tmp_path / ".orq/tarefas/t1.md").write_text("# t\n")
    env = {**os.environ, "ORQ_SESSION": "sessao-que-nao-existe-h26"}
    r = subprocess.run([BIN / "orq-task", "agy2", "t1"], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert r.returncode == 1 and "painel 'agy2' não encontrado" in r.stderr
    r = subprocess.run([BIN / "orq-task", "agy3", "t1"], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert r.returncode == 2


@pytest.mark.parametrize(("stderr", "diagnostico"), [
    ("To get started with GitHub CLI, please run: gh auth login", "sem login"),
    ("error connecting to api.github.com", "falha de rede"),
    ("HTTP 502: Bad Gateway", "HTTP 502"),
])
def test_prs_diagnostica_falha_sem_expor_stderr(monkeypatch, stderr, diagnostico):
    def run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 1, "", stderr + "\ncredencial-ficticia")

    monkeypatch.setattr(cockpit_lib.subprocess, "run", run)
    with pytest.raises(RuntimeError, match=diagnostico) as erro:
        cockpit_lib.gh_prs_painel("/x")
    assert "credencial-ficticia" not in str(erro.value)


def test_gh_ausente_aparece_nas_tres_telas(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(cockpit_lib, "HOME", tmp_path)
    for buscar in (cockpit_lib.gh_prs_painel, cockpit_lib.gh_project):
        with pytest.raises(RuntimeError, match="gh não encontrado"):
            buscar(str(tmp_path))
    assert "gh não encontrado" in cockpit_lib.coleta_repo(tmp_path, 0)["erro"]


@pytest.mark.parametrize(("stderr", "diagnostico"), [
    ("GraphQL: API rate limit exceeded for user ID 1 (HTTP 403)", "limite de consultas"),
    ("Get \"https://api.github.com/graphql\": dial tcp 140.82.112.6:443: i/o timeout", "rede ou DNS"),
    ("lookup api.github.com on 127.0.0.53:53: server misbehaving", "rede ou DNS"),
    ("GraphQL: Could not resolve to a Repository with the name 'dono/repo'.", "repositório não encontrado"),
    ("failed to get variable PROJECT_NUMBER: variable PROJECT_NUMBER was not found", "variável ausente"),
])
def test_gh_rotula_erros_comuns_sem_expor_stderr(monkeypatch, stderr, diagnostico):
    def run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 1, "", stderr + "\ncredencial-ficticia")

    monkeypatch.setattr(cockpit_lib.subprocess, "run", run)
    with pytest.raises(RuntimeError) as erro:
        cockpit_lib.gh_prs_painel("/x")
    assert diagnostico in str(erro.value)
    assert "código 1" not in str(erro.value)
    assert "credencial-ficticia" not in str(erro.value)


def _gh_fake(variavel_rc, variavel_err="", pr_rc=0):
    def run(cmd, **kwargs):
        if cmd[1:3] == ["variable", "get"]:
            return subprocess.CompletedProcess(cmd, variavel_rc, "" if variavel_rc else "7\n", variavel_err)
        if cmd[1:3] == ["repo", "view"]:
            return subprocess.CompletedProcess(cmd, 0, "enzozon\n", "")
        if cmd[1:3] == ["pr", "list"]:
            pr = [{"number": 9, "title": "t", "headRefName": "feat/x", "isDraft": False, "updatedAt": "z",
                   "statusCheckRollup": [{"name": "ci", "conclusion": "FAILURE"}]}]
            return subprocess.CompletedProcess(cmd, pr_rc, json.dumps(pr) if pr_rc == 0 else "", "" if pr_rc == 0 else "rate limit")
        if cmd[1:3] == ["issue", "list"]:
            return subprocess.CompletedProcess(cmd, 0, "[]", "")
        if cmd[1:3] == ["project", "item-list"]:
            return subprocess.CompletedProcess(cmd, 0, '{"items": []}', "")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return run


def test_repo_sem_project_continua_mostrando_prs(monkeypatch, tmp_path):
    monkeypatch.setattr(cockpit_lib.subprocess, "run",
                        _gh_fake(1, "failed to get variable PROJECT_NUMBER: variable PROJECT_NUMBER was not found"))
    monkeypatch.setattr(cockpit_lib, "sh", lambda *a, **k: "")
    r = cockpit_lib.coleta_repo(tmp_path, 0)
    assert r["erro"] is None
    assert [p["numero"] for p in r["prs_quebrados"]] == [9]
    assert cockpit_lib.gh_project(str(tmp_path)).get("erro") is None


def test_falha_ao_ler_variavel_continua_sendo_erro(monkeypatch, tmp_path):
    monkeypatch.setattr(cockpit_lib.subprocess, "run", _gh_fake(1, "GraphQL: API rate limit exceeded"))
    monkeypatch.setattr(cockpit_lib, "sh", lambda *a, **k: "")
    r = cockpit_lib.coleta_repo(tmp_path, 0)
    assert "limite de consultas" in (r["erro"] or "")
