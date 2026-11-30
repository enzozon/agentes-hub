import json
from datetime import datetime, timedelta, UTC
from zoneinfo import ZoneInfo

import orq_limite
from orq_limite import detectar, proximo_livre, registrar_log

SP = ZoneInfo("America/Sao_Paulo")
CODEX = (
    "■ You’ve hit your usage limit. Upgrade to\nPro (https://chatgpt.com/explore/pro),\n"
    "visit https://chatgpt.com/settings/usage to\npurchase more credits or try again at 12:53\nPM."
)


def test_codex_real_quebrado_em_linhas():
    agora = datetime(2026, 11, 30, 10, 0)
    r = detectar(CODEX, agora)
    assert r["volta"] == datetime(2026, 11, 30, 12, 53)
    assert "hit your usage limit" in r["trecho"] and len(r["trecho"]) <= 120


def test_codex_hora_passada_vai_para_amanha():
    r = detectar(CODEX, datetime(2026, 11, 30, 13, 0))
    assert r["volta"] == datetime(2026, 12, 1, 12, 53)


def test_claude_session_com_fuso():
    agora = datetime(2026, 11, 30, 10, 0, tzinfo=SP)
    r = detectar("You've hit your session limit · resets 3pm (America/Sao_Paulo)", agora)
    assert r["volta"] == datetime(2026, 11, 30, 15, 0, tzinfo=SP)
    utc = agora.astimezone(UTC)  # fuso da mensagem convertido para o de `agora`
    assert detectar("hit your weekly limit · resets 3:30pm (America/Sao_Paulo)", utc)["volta"] == datetime(
        2026, 11, 30, 18, 30, tzinfo=UTC)


def test_claude_usage_limit_reached():
    agora = datetime(2026, 11, 30, 16, 0, tzinfo=SP)
    r = detectar("Claude usage limit reached. Your limit will reset at 3pm (America/Sao_Paulo).", agora)
    assert r["volta"] == datetime(2026, 12, 1, 15, 0, tzinfo=SP)
    assert detectar("5-hour limit reached ∙ reset at 15:00", datetime(2026, 11, 30, 9, 0))["volta"] == datetime(
        2026, 11, 30, 15, 0)


def test_agy():
    agora = datetime(2026, 11, 30, 10, 0)
    r = detectar("You have exhausted your capacity on this model. Your quota will reset after 2h30m.", agora)
    assert r["volta"] == agora + timedelta(hours=2, minutes=30)
    assert detectar("retry after 45m10s: quota exceeded", agora)["volta"] == agora + timedelta(minutes=45, seconds=10)
    r = detectar("[API Error: 429 RESOURCE_EXHAUSTED]", agora)
    assert r is not None and r["volta"] is None


def test_sem_limite():
    agora = datetime(2026, 11, 30, 10, 0)
    for t in ("Tudo certo, testes verdes.", "adicionei tratamento de rate limit no cliente",
              "def rate_limit(): pass  # limite de taxa", "", "porta 4290 aberta"):
        assert detectar(t, agora) is None, t
    assert detectar("API rate limited, aguardando", agora) is not None


def test_proximo_livre():
    agora = datetime(2026, 11, 30, 10, 0)
    fut, pas = (agora + timedelta(hours=1)).isoformat(), (agora - timedelta(minutes=1)).isoformat()
    assert proximo_livre({}, agora, set()) == "codex"
    assert proximo_livre({"codex": {"volta": fut}}, agora, set()) == "agy"
    assert proximo_livre({"codex": {"volta": fut}}, agora, {"agy"}) == "claude"
    assert proximo_livre({"codex": {"volta": pas}}, agora, set()) == "codex"  # volta vencida
    assert proximo_livre({"codex": {"volta": fut}, "agy": {"volta": fut}}, agora, {"claude"}) is None


def test_cli_detecta_registra_uma_vez(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("[API Error: 429 RESOURCE_EXHAUSTED]"))
    assert orq_limite.main(["detecta", "agy", "--orq", str(tmp_path)]) == 0
    assert capsys.readouterr().out.startswith("novo\t")
    est = json.loads((tmp_path / "limites.json").read_text())
    assert set(est["agy"]) == {"desde", "volta", "trecho"}
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("[API Error: 429 RESOURCE_EXHAUSTED]"))
    assert orq_limite.main(["detecta", "agy", "--orq", str(tmp_path)]) == 0
    assert capsys.readouterr().out.startswith("ja\t")
    assert orq_limite.main(["status", "agy", "--orq", str(tmp_path)]) == 0
    assert orq_limite.main(["livre", "--excluir", "codex", "--orq", str(tmp_path)]) == 0
    assert capsys.readouterr().out.strip().endswith("claude")
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("tudo bem"))
    assert orq_limite.main(["detecta", "codex", "--orq", str(tmp_path)]) == 1


def test_log_cria_secao_e_insere_nela(tmp_path):
    agora = datetime(2026, 11, 30, 10, 5)
    assert registrar_log("limite", "x", agora, tmp_path) is False  # sem 99-Daily-Logs: ignora
    (tmp_path / "99-Daily-Logs").mkdir()
    arq = tmp_path / "99-Daily-Logs/2026-11-30.md"
    arq.write_text("# Dia\n\n## Notas\n- a\n")
    registrar_log("limite", "codex bloqueado até 12:53", agora, tmp_path)
    arq.write_text(arq.read_text() + "\n## Depois\n- b\n")
    registrar_log("fallback", "T1: codex → agy", agora, tmp_path)
    linhas = arq.read_text().splitlines()
    i = linhas.index("## Limites dos provedores (orq)")
    assert linhas[i + 1:i + 3] == ["- 10:05 limite: codex bloqueado até 12:53", "- 10:05 fallback: T1: codex → agy"]


def test_cli_mensagem_antiga_com_volta_vencida_nao_bloqueia(tmp_path, monkeypatch):
    texto = "[API Error: 429 RESOURCE_EXHAUSTED]"
    trecho = detectar(texto, datetime.now())["trecho"]
    (tmp_path / "limites.json").write_text(json.dumps({"agy": {"volta": "2000-01-01T00:00:00+00:00", "trecho": trecho}}))
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(texto))
    assert orq_limite.main(["detecta", "agy", "--orq", str(tmp_path)]) == 1
    assert orq_limite.main(["status", "agy", "--orq", str(tmp_path)]) == 1
