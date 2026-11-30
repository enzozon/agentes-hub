import json

import cockpit_lib
from conftest import agents_dash


def _pane(monkeypatch, texto):
    monkeypatch.setattr(agents_dash, "tela", lambda pane: texto)
    return {"id": "%1"}


def test_agy_trabalhando_nao_e_espera(monkeypatch):
    tela = "> Tarefa x. Peça approval e permission se precisar\n● Ran 8 commands\n>\nesc to cancel   auto · Gemini · high"
    assert agents_dash.semaforo(_pane(monkeypatch, tela), True, None) == "trabalhando"


def test_texto_antigo_acima_do_rodape_nao_conta(monkeypatch):
    tela = "Do you want to proceed?\n" + "\n".join(f"linha {i}" for i in range(20)) + "\n❯ "
    assert agents_dash.semaforo(_pane(monkeypatch, tela), False, None) == "ocioso"


def test_pedido_de_permissao_real(monkeypatch):
    for tela in ("Bash command\nDo you want to proceed?\n❯ 1. Yes\n  2. No", "Would you like to run the following command?\n› 1. Yes, proceed"):
        assert agents_dash.semaforo(_pane(monkeypatch, tela), True, None) == "esperando você"


def test_api_request_blob_nao_reabre_ferramenta(tmp_path):
    uso = {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "pytest"}}
    linhas = [
        {"type": "assistant", "message": {"content": [uso]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1"}]}},
        {"type": "api-request-blob", "message": {"content": [uso]}},
    ]
    tp = tmp_path / "s.jsonl"
    tp.write_text("\n".join(json.dumps(x) for x in linhas))
    assert cockpit_lib.dados_claude({"transcript_path": str(tp)})["rodando"] is None


def test_claude_pensando_com_rodape_cortado(monkeypatch):
    # painel estreito: sem ferramenta pendente e transcript parado há >15 s, mas o rodapé diz que está trabalhando
    tela = "────── executor ─\n❯ \n─────────────\n  ◆ Opus ctx 13%\n  ⏵⏵ auto mode on · PR #41 · esc to interru…"
    assert agents_dash.semaforo(_pane(monkeypatch, tela), False, 0.0) == "trabalhando"


def test_project_falha_do_gh_vira_excecao(monkeypatch):
    import subprocess
    import pytest

    class R:
        returncode, stdout, stderr = 1, "", "HTTP 502: Bad Gateway"
    monkeypatch.setattr(cockpit_lib.subprocess, "run", lambda *a, **k: R())
    with pytest.raises(RuntimeError, match="502"):
        cockpit_lib.gh_project("/x")
    assert subprocess  # usado só para o tipo do monkeypatch
