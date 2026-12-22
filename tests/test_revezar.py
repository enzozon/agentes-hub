"""orq-revezar: etapas, idempotência e caixa de permissão (tmux falso por PATH, HOME em tmp)."""
import fcntl
import json
import runpy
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
    if [[ "$*" == *session_name* ]]; then echo orq; else echo claude; fi ;;
  detach-client)
    printf '%s\\n' "$*" >> "$FAKE_LOG"
    [[ "${FAKE_FALHA_DETACH:-0}" == 0 ]] ;;
  kill-session)
    printf '%s\\n' "$*" >> "$FAKE_LOG"
    touch "$FAKE_LOG.orq-fechada" ;;
  has-session)
    [[ "$*" != "has-session -t orq" || ! -e "$FAKE_LOG.orq-fechada" ]] ;;
  new-session)
    printf '%s\\n' "$*" >> "$FAKE_LOG"
    rm "$FAKE_LOG.orq-fechada"
    echo '%2' ;;
  capture-pane) cat "$FAKE_TELA"; if [ -f "$FAKE_TELA.2" ]; then cp "$FAKE_TELA.2" "$FAKE_TELA"; rm "$FAKE_TELA.2"; fi ;;
  send-keys) shift; printf '%s\\n' "$*" >> "$FAKE_LOG" ;;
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
           "ORQ_REVEZAR_SEM_JANELAS": "1"}  # nunca abre janelas de verdade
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
    assert not any(x.startswith("detach-client ") for x in _log(tmp_path)) and _st(home)["etapa"] == "pedido"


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


def test_etapa2_recria_orq_sem_wt_uma_vez(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    env.update(ORQ_SESSION="exec-personalizado", TMUX="socket-simulado")
    transcrito = home / "anterior.jsonl"
    transcrito.touch()
    antiga = {
        "session_id": "11111111-1111-4111-8111-111111111111",
        "session_name": "orquestrador",
        "cwd": str(proj),
        "_account_dir": str(home / ".claude"),
        "_written_at": time.time(),
        "transcript_path": str(transcrito),
    }
    (home / ".cache/agents-dash/claude/anterior.json").write_text(json.dumps(antiga))
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    anteriores = len(_log(tmp_path))
    _roda(env)
    _roda(env)
    log = _log(tmp_path)[anteriores:]
    assert log[:2] == ["detach-client -s exec-personalizado", "kill-session -t orq"]
    assert log[2].startswith("new-session -d -s orq -n orquestrador ")
    assert log[2].endswith("ORQ_SESSION=exec-personalizado")
    assert len(log) == 4
    assert log[3].startswith("-t %2 claude --model opus --append-system-prompt-file ")
    assert "Orquestrador aberto" in log[3]
    assert _st(home)["etapa"] == "feito"
    assert "orquestrador recriado com conversa nova" in (proj / ".orq/eventos.jsonl").read_text()


def test_etapa2_reabre_janelas(monkeypatch):
    modulo = runpy.run_path(str(RAIZ / "bin/orq-revezar"))
    chamadas = []

    def run(args, *, env=None, **kwargs):
        chamadas.append((args, env))

    monkeypatch.delenv("ORQ_REVEZAR_SEM_JANELAS", raising=False)
    monkeypatch.setattr(modulo["subprocess"], "run", run)
    modulo["reabre"]("/projeto com espaços", "crm-dev")
    assert [args for args, _ in chamadas] == [
        ["tmux", "detach-client", "-s", "crm-dev"],
        ["tmux", "kill-session", "-t", "orq"],
        [str(RAIZ / "bin/dev"), "/projeto com espaços"],
    ]
    env = chamadas[2][1]
    assert env["DEV_SEM_PULL"] == env["DEV_NOVA"] == "1"
    assert env["DEV_SEM_JANELAS"] == "0"


def test_falha_ao_desconectar_interrompe_o_revezamento(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    env["FAKE_FALHA_DETACH"] = "1"
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    anteriores = len(_log(tmp_path))
    _roda(env)
    _roda(env)
    assert _log(tmp_path)[anteriores:] == ["detach-client -s crm-dev"]
    assert _st(home)["etapa"] == "reabrindo"
    assert "falha ao reabrir o ambiente" in (proj / ".orq/eventos.jsonl").read_text()
    # 10 min depois, com a mesma conversa ainda viva, o handoff recomeça
    arq = home / ".cache/orq-revezar/s1.json"
    arq.write_text(json.dumps({**_st(home), "hora": time.time() - 601}))
    (tmp_path / "tela").write_text(IDLE)
    _roda(env)
    assert _st(home)["etapa"] == "pedido"


def test_eco_quebrado_do_pedido_nao_dispara(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    for largura in (40, 200):
        (home / ".cache/orq-revezar/s1.json").unlink(missing_ok=True)
        st, eco = _prepara_etapa2(tmp_path, env, home, proj, largura)
        (tmp_path / "tela").write_text(f"{eco}\n❯ \n")  # só o eco, código possivelmente sozinho na linha
        _roda(env)
        assert not any(x.startswith("detach-client ") for x in _log(tmp_path))


def test_permissao_na_etapa_pedido_nao_reabre(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    (tmp_path / "tela").write_text(f"{eco}\n{st['codigo']}\nDo you want to run this?\n❯ 1. Yes\n")
    _roda(env)
    assert not any(x.startswith("detach-client ") for x in _log(tmp_path))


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
    assert _log(tmp_path).count("kill-session -t orq") == 1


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
    assert "kill-session -t orq" not in _log(tmp_path)
    # código já fora da tela, mas é a última fala
    transcrito.write_text(codigo)
    _roda(env)
    assert _log(tmp_path).count("kill-session -t orq") == 1
