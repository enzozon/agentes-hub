"""orq-revezar: etapas, idempotência e caixa de permissão (tmux falso por PATH, HOME em tmp)."""
import json
import os
import subprocess
import time

from conftest import RAIZ

FAKE = """#!/bin/bash
case "$1" in
  list-panes) printf '%%1\\torquestrador\\n' ;;
  capture-pane) cat "$FAKE_TELA" ;;
  send-keys) shift; printf '%s\\n' "$*" >> "$FAKE_LOG" ;;
esac
"""


def _ambiente(tmp_path, pct=75, tela="idle\n"):
    home, proj, bin_ = tmp_path / "home", tmp_path / "proj", tmp_path / "bin"
    (home / ".cache/agents-dash/claude").mkdir(parents=True)
    (proj / ".orq").mkdir(parents=True)
    bin_.mkdir()
    (bin_ / "tmux").write_text(FAKE)
    (bin_ / "tmux").chmod(0o755)
    snap = {"session_id": "s1", "tmux_pane": "%1", "_written_at": time.time(), "cwd": str(proj),
            "context_window": {"used_percentage": pct}}
    (home / ".cache/agents-dash/claude/s1.json").write_text(json.dumps(snap))
    (tmp_path / "tela").write_text(tela)
    env = {**os.environ, "HOME": str(home), "PATH": f"{bin_}:{os.environ['PATH']}", "FAKE_TELA": str(tmp_path / "tela"),
           "FAKE_LOG": str(tmp_path / "log"), "ORQ_REVEZAR_INTERVALO": "0", "ORQ_REVEZAR_ESPERA": "0"}
    env.pop("ORQ_PAINEL", None)
    return env, home, proj


def _roda(env):
    subprocess.run([str(RAIZ / "bin/orq-revezar")], env=env, check=True)


def _log(tmp_path):
    f = tmp_path / "log"
    return f.read_text().splitlines() if f.exists() else []


def _etapa(home):
    return json.loads((home / ".cache/orq-revezar/s1.json").read_text())["etapa"]


def test_etapa1_dispara_uma_vez(tmp_path):
    env, home, _ = _ambiente(tmp_path)
    _roda(env)
    _roda(env)
    envios = [x for x in _log(tmp_path) if "[revezamento] Contexto em 75%" in x]
    assert len(envios) == 1 and _etapa(home) == "pedido"


def test_abaixo_do_limiar_nao_faz_nada(tmp_path):
    env, _, _ = _ambiente(tmp_path, pct=50)
    _roda(env)
    assert _log(tmp_path) == []


def test_sem_mtime_novo_nao_limpa(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    (proj / ".orq/estado.md").write_text("x")
    _roda(env)
    (tmp_path / "tela").write_text("● REVEZAR-PRONTO\n")
    _roda(env)
    assert not any("/clear" in x for x in _log(tmp_path)) and _etapa(home) == "pedido"


def test_caixa_de_permissao_nao_envia(tmp_path):
    env, _, _ = _ambiente(tmp_path, tela="Do you want to proceed?\n❯ 1. Yes\n")
    _roda(env)
    assert _log(tmp_path) == []


def test_etapa2_envia_clear_e_retomada(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    _roda(env)
    est = proj / ".orq/estado.md"
    est.write_text("novo")
    os.utime(est, (time.time() + 10, time.time() + 10))
    (tmp_path / "tela").write_text("● REVEZAR-PRONTO\n")
    _roda(env)
    _roda(env)
    log = _log(tmp_path)
    assert sum("/clear" in x for x in log) == 1
    assert sum("Sessão nova após revezamento" in x for x in log) == 1
    assert _etapa(home) == "feito"
