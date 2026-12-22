"""orq-revezar: etapas, idempotência e caixa de permissão (tmux falso por PATH, HOME em tmp)."""
import fcntl
import json
import os
import subprocess
import textwrap
import time

from conftest import RAIZ

FAKE = """#!/bin/bash
case "$1" in
  list-panes)
    if [[ "$2" == -a ]]; then printf '%%1\\torquestrador\\n'; else echo dia; fi ;;
  display-message)
    echo "${FAKE_COMANDO:-claude} ${FAKE_PID:-1}" ;;
  capture-pane) cat "$FAKE_TELA"; if [ -f "$FAKE_TELA.2" ]; then cp "$FAKE_TELA.2" "$FAKE_TELA"; rm "$FAKE_TELA.2"; fi ;;
  send-keys) shift; printf '%s\\n' "$*" >> "$FAKE_LOG"
    [[ -z "${FAKE_DIALOGO_NO_ENVIO:-}" ]] || printf 'Do you want to proceed?\\n❯ 1. Yes\\n' > "$FAKE_TELA"
    # /clear: a conversa passa de s1 para s2, com contexto baixo e tela vazia
    if [[ "$*" == *"-l /clear" && "${FAKE_CLEAR_LENTO:-0}" == 0 ]]; then
      s="$HOME/.cache/agents-dash/claude"
      sed 's/"s1"/"s2"/; s/"used_percentage": [0-9]*/"used_percentage": 2/' "$s/s1.json" > "$s/s2.json"
      rm "$s/s1.json"; printf 'nova\\n❯ \\n' > "$FAKE_TELA"
    fi ;;
esac
"""


IDLE = "algo\n❯ \n"


def _ambiente(tmp_path, pct=75, tela=IDLE, idade=0):
    home, proj, bin_ = tmp_path / "home", tmp_path / "proj", tmp_path / "bin"
    (home / ".cache/agents-dash/claude").mkdir(parents=True)
    (proj / ".orq").mkdir(parents=True)
    bin_.mkdir()
    (bin_ / "tmux").write_text(FAKE)
    (bin_ / "tmux").chmod(0o755)
    snap = {"session_id": "s1", "tmux_pane": "%1", "_written_at": time.time() - idade, "cwd": str(proj),
            "context_window": {"used_percentage": pct}}
    (home / ".cache/agents-dash/claude/s1.json").write_text(json.dumps(snap))
    (tmp_path / "tela").write_text(tela)
    env = {**os.environ, "HOME": str(home), "PATH": f"{bin_}:/usr/bin:/bin", "FAKE_TELA": str(tmp_path / "tela"),
           "FAKE_LOG": str(tmp_path / "log"), "ORQ_REVEZAR_INTERVALO": "0",
           "ORQ_REVEZAR_ESPERA": "0", "ORQ_REVEZAR_TENTATIVAS": "2"}
    for key in ("CLAUDE_CONFIG_DIR", "ORQ_PAINEL", "ORQ_SESSION", "TMUX"):
        env.pop(key, None)
    return env, home, proj


def _roda(env):
    subprocess.run([str(RAIZ / "bin/orq-revezar")], env=env, check=True)


def _log(tmp_path):
    f = tmp_path / "log"
    return f.read_text().splitlines() if f.exists() else []


def _st(home):
    return json.loads((home / ".cache/orq-revezar/s1.json").read_text())


def _prepara_etapa2(tmp_path, env, home, proj, largura=40):
    _roda(env)
    st = _st(home)
    est = proj / ".orq/estado.md"
    est.write_text("novo")
    os.utime(est, (time.time() + 10, time.time() + 10))
    eco = "\n".join(textwrap.wrap("❯ " + st["pedido"], largura))
    return st, eco


def test_etapa1_dispara_uma_vez(tmp_path):
    env, home, _ = _ambiente(tmp_path)
    _roda(env)
    _roda(env)
    envios = [x for x in _log(tmp_path) if "[revezamento] Contexto em 75%" in x]
    assert len(envios) == 1 and _st(home)["etapa"] == "pedido"
    assert "REVEZAR-PRONTO-" in _st(home)["codigo"]


def test_abaixo_do_limiar_nao_faz_nada(tmp_path):
    env, _, _ = _ambiente(tmp_path, pct=50)
    _roda(env)
    assert _log(tmp_path) == []


def test_sem_mtime_novo_nao_reabre(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    (proj / ".orq/estado.md").write_text("x")
    _roda(env)
    cod = _st(home)["codigo"]
    (tmp_path / "tela").write_text(f"{cod}\n❯ \n")
    _roda(env)
    assert _limpou(tmp_path) == 0 and _st(home)["etapa"] == "pedido"


def test_caixa_de_permissao_nao_envia(tmp_path):
    env, _, _ = _ambiente(tmp_path, tela="Do you want to proceed?\n❯ 1. Yes\n")
    _roda(env)
    assert _log(tmp_path) == []


def test_ocupado_ou_rascunho_nao_envia(tmp_path):
    for i, tela in enumerate(("trabalhando… (esc to interrupt)\n❯ \n", "algo\n❯ rascunho do usuario\n")):
        tp = tmp_path / str(i)
        tp.mkdir()
        env, _, _ = _ambiente(tp, tela=tela)
        _roda(env)
        assert _log(tp) == []


def test_tela_mudando_entre_capturas_nao_envia(tmp_path):
    env, _, _ = _ambiente(tmp_path)
    (tmp_path / "tela.2").write_text("outra coisa\n❯ \n")
    _roda(env)
    assert _log(tmp_path) == []


def test_permissao_na_segunda_captura_nao_envia(tmp_path):
    env, _, _ = _ambiente(tmp_path)
    (tmp_path / "tela.2").write_text("Do you want to proceed?\n❯ 1. Yes\n")
    _roda(env)
    assert _log(tmp_path) == []


def _limpou(tmp_path):
    return sum(x == "-t %1 -l /clear" for x in _log(tmp_path))


def _retomadas(tmp_path):
    return [x for x in _log(tmp_path) if "Sessão nova após revezamento" in x]


def test_etapa2_limpa_na_mesma_janela_e_retoma_uma_vez(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    _roda(env)
    _roda(env)
    assert _limpou(tmp_path) == 1 and len(_retomadas(tmp_path)) == 1
    assert _st(home)["etapa"] == "feito"
    assert not (home / ".cache/orq-revezar/retomada.json").exists()
    assert "retomada enviada" in (proj / ".orq/eventos.jsonl").read_text()


def test_clear_lento_retoma_na_rodada_seguinte(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    _roda({**env, "FAKE_CLEAR_LENTO": "1"})
    assert _limpou(tmp_path) == 1 and _retomadas(tmp_path) == []
    snap = home / ".cache/agents-dash/claude/s1.json"
    novo = {**json.loads(snap.read_text()), "session_id": "s2", "context_window": {"used_percentage": 2}}
    snap.unlink()
    snap.with_name("s2.json").write_text(json.dumps(novo))
    # rascunho do usuário na conversa nova: espera
    (tmp_path / "tela").write_text("❯ oi\n")
    _roda(env)
    assert _retomadas(tmp_path) == []
    (tmp_path / "tela").write_text(IDLE)
    _roda(env)
    _roda(env)
    assert len(_retomadas(tmp_path)) == 1


def test_clear_que_nao_pegou_recomeca_o_handoff(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    _roda({**env, "FAKE_CLEAR_LENTO": "1"})
    pend = home / ".cache/orq-revezar/retomada.json"
    pend.write_text(json.dumps({**json.loads(pend.read_text()), "hora": time.time() - 601}))
    (tmp_path / "tela").write_text(IDLE)
    _roda(env)
    _roda(env)
    assert _retomadas(tmp_path) == [] and _st(home)["etapa"] == "pedido"


def test_eco_quebrado_do_pedido_nao_dispara(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    for largura in (40, 200):
        (home / ".cache/orq-revezar/s1.json").unlink(missing_ok=True)
        st, eco = _prepara_etapa2(tmp_path, env, home, proj, largura)
        (tmp_path / "tela").write_text(f"{eco}\n❯ \n")  # só o eco, código possivelmente sozinho na linha
        _roda(env)
        assert _limpou(tmp_path) == 0


def test_permissao_na_etapa_pedido_nao_reabre(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    (tmp_path / "tela").write_text(f"{eco}\n{st['codigo']}\nDo you want to run this?\n❯ 1. Yes\n")
    _roda(env)
    assert _limpou(tmp_path) == 0


def test_lock_ocupado(tmp_path):
    env, home, _ = _ambiente(tmp_path)
    d = home / ".cache/orq-revezar"
    d.mkdir(parents=True)
    with open(d / "lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        _roda(env)
    assert _log(tmp_path) == []


def test_snapshot_velho_ignorado(tmp_path):
    env, _, _ = _ambiente(tmp_path, idade=600)
    _roda(env)
    assert _log(tmp_path) == []


def test_json_corrompido_nao_reenvia(tmp_path):
    env, home, _ = _ambiente(tmp_path)
    d = home / ".cache/orq-revezar"
    d.mkdir(parents=True)
    (d / "s1.json").write_text("{quebrado")
    _roda(env)
    assert _log(tmp_path) == []


def test_sugestao_esmaecida_no_prompt_conta_como_vazio(tmp_path):
    env, home, _ = _ambiente(tmp_path, tela="algo\n\x1b[39m❯\xa0\x1b[2mok, corrige e segue\x1b[0m\n")
    _roda(env)
    assert any("[revezamento] Contexto em 75%" in x for x in _log(tmp_path)) and _st(home)["etapa"] == "pedido"


def test_estado_lido_do_projeto_mesmo_com_cwd_em_worktree(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    snap = home / ".cache/agents-dash/claude/s1.json"
    d = json.loads(snap.read_text())
    d["workspace"] = {"current_dir": str(proj / ".worktrees/t1"), "project_dir": str(proj)}
    snap.write_text(json.dumps(d))
    (proj / ".orq/estado.md").write_text("x")
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    assert st["mtime"] > 0
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    _roda(env)
    assert _limpou(tmp_path) == 1


def _envelhece(home, **campos):
    arq = home / ".cache/orq-revezar/s1.json"
    arq.write_text(json.dumps({**json.loads(arq.read_text()), **campos}))


def _pedidos(tmp_path):
    return [x for x in _log(tmp_path) if "[revezamento] Contexto em" in x]


def test_pedido_sem_resposta_e_refeito_depois_de_30_min(tmp_path):
    env, home, _ = _ambiente(tmp_path)
    _roda(env)
    antigo = _st(home)["codigo"]
    _envelhece(home, hora=time.time() - 1801, lembrou=True)
    _roda(env)
    assert len(_pedidos(tmp_path)) == 2
    assert _st(home)["etapa"] == "pedido" and _st(home)["codigo"] != antigo


def test_pedido_vencido_com_contexto_ja_baixo_volta_a_observar(tmp_path):
    env, home, _ = _ambiente(tmp_path)
    _roda(env)
    _envelhece(home, hora=time.time() - 1801)
    snap = home / ".cache/agents-dash/claude/s1.json"
    snap.write_text(json.dumps({**json.loads(snap.read_text()), "context_window": {"used_percentage": 30}}))
    _roda(env)
    assert len(_pedidos(tmp_path)) == 1 and "etapa" not in _st(home)


def test_ocupado_ha_10_min_envia_mesmo_assim(tmp_path):
    env, home, _ = _ambiente(tmp_path, tela="trabalhando… (esc to interrupt)\n❯ \n")
    _roda(env)
    assert _pedidos(tmp_path) == []
    _envelhece(home, ocupado_desde=time.time() - 601)
    _roda(env)
    assert len(_pedidos(tmp_path)) == 1


def test_ocupado_ha_10_min_com_rascunho_ou_dialogo_nao_envia(tmp_path):
    for i, tela in enumerate(("(esc to interrupt)\n❯ rascunho\n", "Do you want to proceed?\n❯ 1. Yes\n")):
        tp = tmp_path / str(i)
        tp.mkdir()
        env, home, _ = _ambiente(tp, tela=tela)
        _roda(env)
        _envelhece(home, ocupado_desde=time.time() - 601)
        _roda(env)
        assert _log(tp) == []


def test_dialogo_que_abre_durante_o_envio_nao_recebe_enter(tmp_path):
    env, home, _ = _ambiente(tmp_path, tela="(esc to interrupt)\n❯ \n")
    _roda(env)
    _envelhece(home, ocupado_desde=time.time() - 601)
    # as duas capturas do ocioso() veem o painel livre; a de antes do Enter vê o diálogo
    env["FAKE_DIALOGO_NO_ENVIO"] = "1"
    _roda(env)
    assert not any(x.endswith(" Enter") for x in _log(tmp_path))


def test_claude_filho_de_bash_conta_como_vivo(tmp_path):
    env, _, _ = _ambiente(tmp_path)
    _roda({**env, "FAKE_COMANDO": "bash", "FAKE_PID": str(os.getpid())})  # sem filho claude: é só um shell
    assert _pedidos(tmp_path) == []
    falso = tmp_path / "claude"
    falso.symlink_to("/usr/bin/sleep")
    filho = subprocess.Popen([str(falso), "30"])
    try:
        _roda({**env, "FAKE_COMANDO": "bash", "FAKE_PID": str(os.getpid())})
    finally:
        filho.kill()
        filho.wait()
    assert len(_pedidos(tmp_path)) == 1


def _fala(*partes):
    return json.dumps({"type": "assistant", "message": {"content": list(partes)}}) + "\n"


def test_confirmacao_vem_da_transcricao(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    transcrito = tmp_path / "t.jsonl"
    snap = home / ".cache/agents-dash/claude/s1.json"
    snap.write_text(json.dumps({**json.loads(snap.read_text()), "transcript_path": str(transcrito)}))
    st, _ = _prepara_etapa2(tmp_path, env, home, proj)
    codigo = _fala({"type": "text", "text": st["codigo"]})
    # trabalhou depois do código: o estado salvo ficou velho
    transcrito.write_text(codigo + _fala({"type": "tool_use", "name": "Bash", "input": {}}))
    _roda(env)
    assert _limpou(tmp_path) == 0
    # chegou mensagem do usuário depois do código: ela se perderia
    transcrito.write_text(codigo + json.dumps({"type": "user", "message": {"content": "espera"}}) + "\n")
    _roda(env)
    assert _limpou(tmp_path) == 0
    # código já fora da tela, com uma frase antes, mas na última fala
    transcrito.write_text(_fala({"type": "text", "text": f"Estado salvo.\n\n{st['codigo']}"}))
    _roda(env)
    assert _limpou(tmp_path) == 1
