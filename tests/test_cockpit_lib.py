import json
import os
import subprocess
from pathlib import Path

from cockpit_lib import erros_desde, poda_erros, registra_erro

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
    monkeypatch.setattr(cockpit_lib, "sh", lambda *a, **k: "enzozon\n")
    repo = lambda n: {"name": n, "nameWithOwner": f"enzozon/{n}"}  # noqa: E731

    class R:
        returncode, stderr = 0, ""

        def __init__(self, dados):
            self.stdout = _json.dumps(dados)

    def run(cmd, **k):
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
