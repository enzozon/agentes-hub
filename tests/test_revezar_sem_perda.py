"""Revezamento sem perda: mensagem do Enzo, avisos e travas (tmux falso, HOME em tmp)."""
import json
from datetime import UTC, datetime

from test_revezar import _ambiente, _limpou, _pedidos, _prepara_etapa2, _roda, _st

AVISO = ("<task-notification>\n<task-id>bsh1</task-id>\n<status>completed</status>\n"
         "<summary>Background command \"Espera o CI\" completed</summary>\n</task-notification>")


def _agora():
    return datetime.now(UTC).isoformat()


def _usuario(texto, origem="human"):
    return {"type": "user", "timestamp": _agora(), "origin": {"kind": origem}, "message": {"content": texto}}


def _fala(texto):
    return {"type": "assistant", "timestamp": _agora(), "message": {"content": [{"type": "text", "text": texto}]}}


def _ferramenta(nome="Bash", **entrada):
    return {"type": "assistant", "timestamp": _agora(),
            "message": {"content": [{"type": "tool_use", "name": nome, "input": entrada}]}}


def _com_transcricao(tmp_path, home, *linhas):
    """Liga a transcrição ao snapshot e devolve a função que acrescenta linhas nela."""
    arq = tmp_path / "t.jsonl"

    def poe(*novas):
        with arq.open("a") as f:
            f.writelines(json.dumps(x) + "\n" for x in novas)
    poe(*linhas)
    snap = home / ".cache/agents-dash/claude/s1.json"
    snap.write_text(json.dumps({**json.loads(snap.read_text()), "transcript_path": str(arq)}))
    return poe


def test_defeito1_pedido_espera_a_resposta_ao_enzo(tmp_path):
    env, home, _ = _ambiente(tmp_path, pct=70, tela="(esc to interrupt)\n❯ \n")
    poe = _com_transcricao(tmp_path, home, _usuario("11. gostei, e o mapa já está no ar?"))
    _roda(env)
    assert _pedidos(tmp_path) == []
    poe(_fala("Ainda não está em produção."))
    _roda(env)
    assert len(_pedidos(tmp_path)) == 1


def test_defeito1_so_o_codigo_nao_responde_ao_enzo(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    poe = _com_transcricao(tmp_path, home)
    st, _ = _prepara_etapa2(tmp_path, env, home, proj)
    # a mensagem entrou no mesmo turno do pedido e a sessão devolveu só o código
    poe(_usuario("11. gostei, e o mapa?"), _usuario(st["pedido"]), _fala(st["codigo"]))
    _roda(env)
    assert _limpou(tmp_path) == 0


def test_defeito2_mensagem_depois_do_codigo_refaz_sem_esperar_30_min(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    poe = _com_transcricao(tmp_path, home)
    st, _ = _prepara_etapa2(tmp_path, env, home, proj)
    poe(_usuario(st["pedido"]), _fala(st["codigo"]), _usuario("nao esta tranquilo"))
    _roda(env)
    assert _limpou(tmp_path) == 0 and len(_pedidos(tmp_path)) == 1  # ainda respondendo
    poe(_fala("Certo, fica onde está na fila."))
    _roda(env)
    assert len(_pedidos(tmp_path)) == 2 and _st(home)["codigo"] != st["codigo"]


def test_defeito2_aviso_de_comando_depois_do_codigo_nao_anula(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    poe = _com_transcricao(tmp_path, home)
    st, _ = _prepara_etapa2(tmp_path, env, home, proj)
    poe(_usuario(st["pedido"]), _fala(st["codigo"]), _usuario(AVISO, "task-notification"), _fala("Anotado."))
    _roda(env)
    assert _limpou(tmp_path) == 1
