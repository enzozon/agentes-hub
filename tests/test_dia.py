import cockpit_lib
from cockpit_lib import ci_quebrado, coleta_repo, novos_quebrados, paradas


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


def test_coleta_repo_gh_falhando_nao_explode(tmp_path, monkeypatch):
    monkeypatch.setattr(cockpit_lib, "gh_prs", lambda r: (_ for _ in ()).throw(RuntimeError("gh: not logged in")))
    r = coleta_repo(tmp_path, 0.0)
    assert r["erro"].startswith("gh") and r["prs_quebrados"] == []
