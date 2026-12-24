import time
from datetime import datetime

import pytest
from rich.text import Text
from textual.containers import VerticalScroll
from textual.widgets import TabbedContent

from conftest import agents_dash, render_texto

Cockpit, bloco_fila = agents_dash.Cockpit, agents_dash.bloco_fila


@pytest.fixture
def falso(monkeypatch):
    def coleta(sessao, caches):
        longo = Text("\n".join(f"linha {i}" for i in range(200)))
        return {"cabecalho": Text("cab"), **{a: longo for a, _ in agents_dash.ABAS}}
    monkeypatch.setattr(agents_dash, "coleta", coleta)


async def test_abas_trocam_e_rolam(falso):
    app = Cockpit("crm-dev-teste", "painel")
    async with app.run_test(size=(80, 24)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.press("3")
        assert app.query_one(TabbedContent).active == "mensagens"
        await pilot.press("pagedown", "j")
        await pilot.pause()
        assert app.query_one(TabbedContent).active_pane.query_one(VerticalScroll).scroll_y > 0
        await pilot.press("6")
        assert app.query_one(TabbedContent).active == "cotas"
        await pilot.press("tab")
        assert app.query_one(TabbedContent).active == "agentes"


async def test_erro_ao_desenhar(monkeypatch):
    def quebra(*a):
        raise RuntimeError("boom")
    monkeypatch.setattr(agents_dash, "coleta", quebra)
    app = Cockpit("crm-dev-teste", "painel")
    async with app.run_test(size=(80, 24)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert "erro ao desenhar: boom" in str(app.query_one("#s-agentes").render())


def test_bloco_fila_nao_corta():
    orq = {"tarefas": [{"id": "B12", "agente": "codex", "status": "pronta", "titulo": "x" * 120, "inicio": 1, "fim": 61}] * 12, "eventos": []}
    txt = render_texto(bloco_fila(orq), largura=80)
    assert "…" not in txt and txt.count("B12") == 12


def test_rotulos_dos_cards(monkeypatch, tmp_path):
    monkeypatch.setattr(agents_dash, "HOME", tmp_path)
    orq = {"tarefas": [], "eventos": []}
    txt = render_texto(agents_dash.bloco_agentes({}, {}, orq, {}, tmp_path), 100)
    for nome, tecla in (("CLAUDE executor", "Alt+1"), ("CLAUDE2 executor", "Alt+7"), ("CODEX", "Alt+2"), ("AGY", "Alt+3"), ("AGY2", "Alt+4"), ("ORQUESTRADOR", "janela à esquerda")):
        i = txt.index(nome)
        assert tecla in txt[i:txt.index("\n", txt.index("╰", i))]
    assert "Alt+5" not in txt
    assert agents_dash.AGY2_MODELO in txt


def test_card_do_claude2_nao_mistura_com_o_claude(monkeypatch, tmp_path):
    monkeypatch.setattr(agents_dash, "HOME", tmp_path)
    snap = {"context_window": {"total_input_tokens": 150_000}}
    orq = {"tarefas": [{"id": "t9", "agente": "claude2", "status": "andamento", "titulo": "x", "inicio": None}], "eventos": []}
    txt = render_texto(agents_dash.bloco_agentes({}, {"executor2": snap}, orq, {}, tmp_path), 100)
    um, dois = txt[txt.index("CLAUDE executor"):txt.index("CLAUDE2")], txt[txt.index("CLAUDE2"):txt.index("CODEX")]
    assert "t9" in dois and "50%" in dois
    assert "t9" not in um and "50%" not in um


def test_contexto_do_orquestrador_sobre_300k(monkeypatch, tmp_path):
    monkeypatch.setattr(agents_dash, "HOME", tmp_path)
    snap = {"context_window": {"total_input_tokens": 150_000, "context_window_size": 1_000_000, "used_percentage": 15}}
    txt = render_texto(agents_dash.bloco_agentes({}, {"orquestrador": snap}, {"tarefas": [], "eventos": []}, {}, tmp_path), 100)
    orq = txt[txt.index("ORQUESTRADOR"):txt.index("CLAUDE executor")]
    assert "50%" in orq and "15%" not in orq


async def test_modo_dia_sobe():
    async with Cockpit("crm-dev-teste", "dia").run_test(size=(80, 24)) as pilot:
        await pilot.press("q")


bloco_dia = agents_dash.bloco_dia


def test_dia_sem_dados():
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


async def test_dia_abre_em_80x24(monkeypatch, tmp_path):
    monkeypatch.setattr(agents_dash, "DIA_JSON", tmp_path / "nao-existe.json")
    monkeypatch.setattr(agents_dash, "RESUMO_JSON", tmp_path / "invalido.json")
    (tmp_path / "invalido.json").write_text("{x")
    chamadas = []
    monkeypatch.setattr(agents_dash.subprocess, "Popen", lambda *a, **k: chamadas.append(a))
    app = Cockpit("x", "dia")
    async with app.run_test(size=(80, 24)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert "coletando" in render_texto(app.query_one("#dia").content, 80)
        await pilot.press("pagedown", "k", "r")
        assert chamadas and chamadas[0][0][1:] == ["--motivo", "manual"]


@pytest.mark.parametrize("dia,res", [
    ({"erros": [{"ts": "x", "texto": "a"}], "repos": []}, None),
    ({"repos": [{"repo": "r", "prs_quebrados": [{"numero": 1, "desde": "ontem"}]}]}, None),
    ({"repos": []}, {"estado": "ok", "texto": 5, "ts": 1}),
    ({"repos": [{"repo": "r", "paradas": {"a": 1}}]}, None),
])
def test_dia_json_tipo_errado_nao_derruba(dia, res):
    assert "erro ao desenhar" in render_texto(bloco_dia(dia, res, 3600), 80)


def test_dia_cabecalho_mostra_ts_do_texto_e_motivo_ok():
    res = {"ts": 1700000000, "ts_texto": 1699990000, "estado": "falhou", "motivo": "boom", "texto": "1. x"}
    assert time.strftime("%H:%M", time.localtime(1699990000)) in render_texto(bloco_dia({"repos": []}, res, 1700000000), 80)
    res = {"ts": 1700000000, "estado": "ok", "motivo": "nota não gravada: x", "texto": "1. x"}
    assert "nota não gravada" in render_texto(bloco_dia({"repos": []}, res, 1700000000), 80)


async def test_dia_sem_cab_vazio(monkeypatch, tmp_path):
    monkeypatch.setattr(agents_dash, "DIA_JSON", tmp_path / "x.json")
    app = Cockpit("x", "dia")
    async with app.run_test(size=(80, 24)):
        assert not app.query("#cab")


def test_fila_mais_recente_em_cima_com_data():
    t0 = time.mktime((2026, 11, 30, 9, 5, 0, 0, 0, -1))
    orq = {"tarefas": [{"id": "velha", "agente": "codex", "status": "pronta", "titulo": "a", "inicio": t0, "fim": t0 + 60},
                       {"id": "nova", "agente": "agy", "status": "fila", "titulo": "b", "inicio": None, "criada": t0 + 7200, "fim": None}],
           "eventos": []}
    txt = render_texto(bloco_fila(orq), largura=100)
    assert txt.index("nova") < txt.index("velha")
    assert "30/11 11:05" in txt and "30/11 09:05" in txt


def test_mensagens_ordenadas_por_data_com_dia():
    t0 = time.mktime((2026, 11, 29, 23, 50, 0, 0, 0, -1))
    ev = [{"ts": t0 + 3600, "de": "orq", "para": "codex", "tarefa": "x", "tipo": "envio", "resumo": "segunda"},
          {"ts": t0, "de": "orq", "para": "codex", "tarefa": "x", "tipo": "envio", "resumo": "primeira"}]
    txt = render_texto(agents_dash.bloco_mensagens({"tarefas": [], "eventos": ev[::-1]}), largura=100)
    assert txt.index("segunda") < txt.index("primeira")
    assert "30/11 00:50" in txt and "29/11 23:50" in txt


def test_prs_resumo_abertos_e_mesclados():
    ok = [{"conclusion": "SUCCESS"}]
    prs = {"abertos": [{"repo": "crm-schmid", "number": 35, "title": "carteira", "statusCheckRollup": [{"conclusion": "FAILURE"}]},
                       {"repo": "agentes-hub", "number": 22, "title": "painel", "statusCheckRollup": ok}],
           "mesclados": [{"repo": "agentes-hub", "number": 21, "title": "estado", "closedAt": "2020-01-02T10:00:00Z"}]}
    txt = render_texto(agents_dash.bloco_prs(prs, None), largura=100)
    assert "2 aberto(s)" in txt and "✓1 ✗1" in txt
    assert "crm-schmid #35" in txt and "agentes-hub #22" in txt and "#21" in txt
    assert "carregando" in render_texto(agents_dash.bloco_prs(None, None), largura=60)


def test_cota_agy_usa_instante_absoluto(monkeypatch):
    agora = datetime(2026, 12, 31, 23).timestamp()
    monkeypatch.setattr(agents_dash.time, "time", lambda: agora)
    cota = {"restante": 90.0, "renova": "4h 34m", "reset": agora + 7200}
    agy = {"ts": agora - 3600, "grupos": {"gemini": {"5h": cota}}}
    txt = render_texto(agents_dash.bloco_cotas([], {}, agy), largura=140)
    assert "4h 34m" not in txt and "↻01/01 01:00" in txt


def test_prs_mostram_autor_na_linha():
    pr = {"number": 42, "title": "PR de colaborador", "repo": "exemplo",
          "author": {"login": "colaborador"}}
    tabela = agents_dash.bloco_prs({"abertos": [pr], "mesclados": [pr]}, None)
    linhas = render_texto(tabela, 100).splitlines()
    assert sum("#42" in linha and "@colaborador" in linha for linha in linhas) == 2
