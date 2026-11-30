from textual.widgets import TabbedContent

from conftest import agents_dash, render_texto

Cockpit, bloco_fila = agents_dash.Cockpit, agents_dash.bloco_fila


async def test_abas_trocam_e_rolam():
    app = Cockpit("crm-dev-teste", "painel")
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.press("3")
        assert app.query_one(TabbedContent).active == "mensagens"
        await pilot.press("6", "pagedown", "j")
        assert app.query_one(TabbedContent).active == "cotas"
        await pilot.press("tab")
        assert app.query_one(TabbedContent).active == "agentes"


def test_bloco_fila_nao_corta():
    orq = {"tarefas": [{"id": "B12", "agente": "codex", "status": "pronta", "titulo": "x" * 120, "inicio": 1, "fim": 61}] * 12, "eventos": []}
    txt = render_texto(bloco_fila(orq), largura=80)
    assert "…" not in txt and txt.count("B12") == 12


async def test_modo_dia_sobe():
    async with Cockpit("crm-dev-teste", "dia").run_test(size=(80, 24)) as pilot:
        await pilot.press("q")
