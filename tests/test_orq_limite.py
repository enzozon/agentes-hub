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
    r = detectar(CODEX, datetime(2026, 11, 30, 14, 0))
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
    assert proximo_livre({"codex": {"volta": fut}}, agora, {"agy"}) == "agy2"
    assert proximo_livre({"codex": {"volta": fut}}, agora, {"agy", "agy2"}) == "claude2"
    assert proximo_livre({"codex": {"volta": fut}, "claude2": {"volta": fut}}, agora, {"agy", "agy2"}) == "claude"
    assert proximo_livre({"codex": {"volta": pas}}, agora, set()) == "codex"  # volta vencida
    assert proximo_livre({"codex": {"volta": fut}, "agy": {"volta": fut}}, agora, {"claude"}) == "agy2"
    assert proximo_livre({"codex": {"volta": fut}, "agy": {"volta": fut}, "agy2": {"volta": fut}}, agora, {"claude"}) == "claude2"
    assert proximo_livre({ag: {"volta": fut} for ag in ("codex", "agy", "agy2", "claude2")}, agora, {"claude"}) is None


def test_cli_detecta_registra_uma_vez(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("[API Error: 429 RESOURCE_EXHAUSTED]"))
    assert orq_limite.main(["detecta", "agy", "--orq", str(tmp_path)]) == 0
    assert capsys.readouterr().out.startswith("novo\t")
    est = json.loads((tmp_path / "limites.json").read_text())
    assert set(est["agy"]) == {"desde", "volta", "trecho", "tela"}
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("[API Error: 429 RESOURCE_EXHAUSTED]"))
    assert orq_limite.main(["detecta", "agy", "--orq", str(tmp_path)]) == 0
    assert capsys.readouterr().out.startswith("ja\t")
    assert orq_limite.main(["status", "agy", "--orq", str(tmp_path)]) == 0
    assert orq_limite.main(["livre", "--excluir", "codex", "--orq", str(tmp_path)]) == 0
    assert capsys.readouterr().out.strip().endswith("agy2")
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


def test_item1_redeteccao_apos_volta_vencida_e_limpa(tmp_path, monkeypatch, capsys):
    class Relogio(datetime):
        @classmethod
        def now(cls):
            return cls(2026, 12, 23, 10)

    monkeypatch.setattr(orq_limite, "datetime", Relogio)
    # Com hora (mesmo trecho truncado): só re-bloqueia se a nova hora calculada diferir
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(CODEX))
    assert orq_limite.main(["detecta", "codex", "--orq", str(tmp_path)]) == 0
    capsys.readouterr()
    arq = tmp_path / "limites.json"
    est = json.loads(arq.read_text(encoding="utf-8"))
    volta_ant = datetime.fromisoformat(est["codex"]["volta"]) - timedelta(days=2)
    est["codex"]["volta"] = volta_ant.isoformat(timespec="seconds")
    arq.write_text(json.dumps(est), encoding="utf-8")

    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(CODEX))
    assert orq_limite.main(["detecta", "codex", "--orq", str(tmp_path)]) == 1
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("status atualizado\n" + CODEX))
    assert orq_limite.main(["detecta", "codex", "--orq", str(tmp_path)]) == 1

    codex_novo = CODEX.replace("12:53\nPM", "4:15\nPM")
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(codex_novo))
    assert orq_limite.main(["detecta", "codex", "--orq", str(tmp_path)]) == 0
    assert capsys.readouterr().out.startswith("novo\t16:15\t")

    # Sem hora: só re-bloqueia se a entrada estiver vencida E a tela mudou
    texto = "[API Error: 429 RESOURCE_EXHAUSTED]"
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(texto))
    assert orq_limite.main(["detecta", "agy", "--orq", str(tmp_path)]) == 0
    capsys.readouterr()
    est = json.loads(arq.read_text(encoding="utf-8"))
    est["agy"]["volta"] = "2000-01-01T00:00:00+00:00"
    arq.write_text(json.dumps(est), encoding="utf-8")

    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(texto))
    assert orq_limite.main(["detecta", "agy", "--orq", str(tmp_path)]) == 1
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("nova saida\n" + texto))
    assert orq_limite.main(["detecta", "agy", "--orq", str(tmp_path)]) == 0
    assert capsys.readouterr().out.startswith("novo\t")

    # limpa remove entrada vencida, mas preserva bloqueio ativo
    est = json.loads(arq.read_text(encoding="utf-8"))
    est["agy"]["volta"] = "2000-01-01T00:00:00+00:00"
    est["codex"]["volta"] = (datetime.now().astimezone() + timedelta(hours=1)).isoformat()  # 16:15 já pode ter passado
    arq.write_text(json.dumps(est), encoding="utf-8")
    assert orq_limite.main(["limpa", "agy", "--orq", str(tmp_path)]) == 0
    assert orq_limite.main(["limpa", "codex", "--orq", str(tmp_path)]) == 0
    est = json.loads(arq.read_text(encoding="utf-8"))
    assert "agy" not in est and "codex" in est


def test_item3_volta_min_excluir(tmp_path, capsys):
    agora = datetime.now().astimezone()
    v1 = (agora + timedelta(minutes=15)).replace(microsecond=0)
    v2 = (agora + timedelta(minutes=45)).replace(microsecond=0)
    (tmp_path / "limites.json").write_text(
        json.dumps({"codex": {"volta": v1.isoformat()}, "agy": {"volta": v2.isoformat()}}),
        encoding="utf-8",
    )
    assert orq_limite.main(["volta-min", "--orq", str(tmp_path)]) == 0
    assert int(capsys.readouterr().out.strip()) == int(v1.timestamp())
    assert orq_limite.main(["volta-min", "--excluir", "codex", "--orq", str(tmp_path)]) == 0
    assert int(capsys.readouterr().out.strip()) == int(v2.timestamp())
    assert orq_limite.main(["volta-min", "--excluir", "codex,agy", "--orq", str(tmp_path)]) == 1


def test_item4_regex_hora_am_pm_e_limites():
    agora = datetime(2026, 11, 30, 9, 0)
    # Falso positivo de AM/PM: "and" / "please" não podem virar AM/PM
    r = detectar("5-hour limit reached · resets at 15:00 and wait", agora)
    assert r["volta"] == datetime(2026, 11, 30, 15, 0)
    r2 = detectar("5-hour limit reached · resets at 10:00 please wait", agora)
    assert r2["volta"] == datetime(2026, 11, 30, 10, 0)
    # h == 0 ou h > 12 com AM/PM devem ser rejeitados
    assert detectar("hit your usage limit · resets at 0:30 am", agora)["volta"] is None
    assert detectar("hit your usage limit · resets at 13:00 pm", agora)["volta"] is None
    assert detectar("hit your usage limit · resets at 15pm", agora)["volta"] is None


def test_item5_429_com_contexto_e_quota_limit_exceeded():
    agora = datetime(2026, 11, 30, 10, 0)
    for falso in ("429 passed in 3.2s", "app.py:429"):
        assert detectar(falso, agora) is None, falso
    for real in (
        "Model quota limit exceeded",
        "HTTP 429",
        "status: 429",
        "429 Too Many Requests",
        "API Error: 429",
    ):
        assert detectar(real, agora) is not None, real


def test_item6_duracao_fronteira_unidades_e_zero():
    agora = datetime(2026, 11, 30, 10, 0)
    assert detectar("quota exceeded, retry after 30 ms", agora)["volta"] is None
    assert detectar("quota exceeded, retry after 1 month", agora)["volta"] is None
    assert detectar("quota exceeded, retry after 0s", agora)["volta"] is None
    assert detectar("quota exceeded, reset in 2 hours 30 minutes", agora)["volta"] == agora + timedelta(hours=2, minutes=30)
    assert detectar("quota exceeded, reset after 1d 2h 30m", agora)["volta"] == agora + timedelta(days=1, hours=2, minutes=30)
    assert detectar("quota exceeded, reset in 1 day 5 seconds", agora)["volta"] == agora + timedelta(days=1, seconds=5)


def test_item7_registrar_log_frontmatter_e_devvault_vazio(tmp_path, monkeypatch):
    agora = datetime(2026, 11, 30, 10, 5)
    (tmp_path / "99-Daily-Logs").mkdir()
    assert registrar_log("limite", "codex bloqueado até 12:53", agora, tmp_path) is True
    arq = tmp_path / "99-Daily-Logs/2026-11-30.md"
    conteudo = arq.read_text(encoding="utf-8")
    assert conteudo.startswith(
        "---\ntype: daily\ndate: 2026-11-30\ntags: [daily]\nai-first: true\n---\n\n"
        "## Limites dos provedores (orq)\n- 10:05 limite: codex bloqueado até 12:53\n"
    )
    # ORQ_DEVVAULT vazio não grava em lugar nenhum
    chamou = []
    monkeypatch.setenv("ORQ_DEVVAULT", "")
    monkeypatch.setattr(orq_limite, "registrar_log", lambda *a, **k: chamou.append(a) or True)
    assert orq_limite.main(["log", "limite", "teste"]) == 0
    assert chamou == []


def test_item10_dt_naive_com_agora_aware(tmp_path):
    fut_naive = (datetime.now() + timedelta(hours=1)).replace(microsecond=0).isoformat()
    (tmp_path / "limites.json").write_text(json.dumps({"codex": {"volta": fut_naive}}), encoding="utf-8")
    assert orq_limite.main(["status", "codex", "--orq", str(tmp_path)]) == 0
    assert orq_limite.main(["volta-min", "--orq", str(tmp_path)]) == 0


def test_cota_terceiros_do_agy():
    agora = datetime(2026, 12, 3, 10, 0)
    r = orq_limite.detectar("⚠ Third-party quota reached. Please switch to Gemini models or upgrade your\nsubscription. Resets in\n4h52m5s.\nError ID: x", agora)
    assert r and r["volta"] == agora + timedelta(hours=4, minutes=52, seconds=5)


def _volta(texto, agora):
    return detectar("You've hit your usage limit. Try again at " + texto, agora)["volta"]


def test_hora_recem_passada_ja_voltou():
    assert _volta("2:14 PM", datetime(2026, 12, 1, 14, 14, 37)) == datetime(2026, 12, 1, 14, 14)
    assert _volta("2:14 PM", datetime(2026, 12, 1, 14, 30)) == datetime(2026, 12, 1, 14, 14)
    # virada da meia-noite: 23:59 de ontem já voltou
    assert _volta("11:59 PM", datetime(2026, 12, 2, 0, 5)) == datetime(2026, 12, 1, 23, 59)


def test_hora_bem_passada_e_amanha():
    assert _volta("2:14 AM", datetime(2026, 12, 1, 23, 0)) == datetime(2026, 12, 2, 2, 14)
    assert _volta("2:14 PM", datetime(2026, 12, 1, 14, 50)) == datetime(2026, 12, 2, 14, 14)
    assert _volta("2:14 PM", datetime(2026, 12, 1, 14, 0)) == datetime(2026, 12, 1, 14, 14)


def test_limpa_forcar_apaga_marca_ativa(tmp_path):
    futuro = (datetime.now() + timedelta(hours=3)).isoformat(timespec="seconds")
    arq = tmp_path / "limites.json"
    arq.write_text(json.dumps({"codex": {"volta": futuro, "trecho": "x"}}))
    assert orq_limite.main(["limpa", "codex", "--orq", str(tmp_path)]) == 0
    assert "codex" in json.loads(arq.read_text())
    assert orq_limite.main(["limpa", "codex", "--forcar", "--orq", str(tmp_path)]) == 0
    assert "codex" not in json.loads(arq.read_text())


def test_limites_invalidos_bloqueiam_selecao_sem_traceback(tmp_path, capsys):
    for conteudo in (b"{", b"null", b'{"codex": 42}', b'{"codex": {"volta": []}}', b"\xff", None):
        arquivo = tmp_path / "limites.json"
        if conteudo is None:
            arquivo.unlink()
            arquivo.mkdir()
        else:
            arquivo.write_bytes(conteudo)
        for args in (["livre"], ["status", "codex"]):
            assert orq_limite.main([*args, "--orq", str(tmp_path)]) == 2
            saida = capsys.readouterr()
            assert not saida.out and "limites.json" in saida.err
