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
    for nome, tecla in (("CLAUDE executor", "Alt+1"), ("CODEX", "Alt+2"), ("AGY", "Alt+3"), ("ORQUESTRADOR", "janela à esquerda")):
        i = txt.index(nome)
        assert tecla in txt[i:txt.index("\n", txt.index("╰", i))]
    assert "Alt+4" not in txt


async def test_modo_dia_sobe():
    async with Cockpit("crm-dev-teste", "dia").run_test(size=(80, 24)) as pilot:
        await pilot.press("q")
