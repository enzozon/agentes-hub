"""orq-revezar: etapas, idempotência e caixa de permissão (tmux falso por PATH, HOME em tmp)."""
import fcntl
import json
import os
import subprocess
import textwrap
import time
from datetime import UTC, datetime

import pytest

from conftest import RAIZ

FAKE = """#!/bin/bash
case "$1" in
  list-panes)
    if [[ "$2" == -a ]]; then printf '%%1\\torquestrador\\n'; else echo dia; fi ;;
  display-message)
    echo "${FAKE_COMANDO:-claude} ${FAKE_PID:-999999999}" ;;
  capture-pane) cat "$FAKE_TELA"; if [ -f "$FAKE_TELA.2" ]; then cp "$FAKE_TELA.2" "$FAKE_TELA"; rm "$FAKE_TELA.2"; fi ;;
  send-keys) shift; printf '%s\\n' "$*" >> "$FAKE_LOG"
    case "$*" in
      *"-l /clear") etapa=clear ;;
      *"-l Sessão nova"*) etapa=retomada ;;
      *"-l [revezamento]"*) etapa=pedido ;;
      *" Enter") etapa=enter ;;
      *" C-u") etapa=limpa ;;
    esac
    if [[ "$3" == C-u && -f "$FAKE_TELA.entrada" ]]; then
      mv "$FAKE_TELA.entrada" "$FAKE_TELA"
      rm -f "$FAKE_TELA.clear"
    elif [[ "$1" == -t && "$3" == -l ]]; then
      cp "$FAKE_TELA" "$FAKE_TELA.entrada"
      printf '❯ %s\\n' "$4" > "$FAKE_TELA"
    elif [[ "$etapa" == enter && -f "$FAKE_TELA.entrada" ]]; then
      mv "$FAKE_TELA.entrada" "$FAKE_TELA"
    fi
    if [[ "${FAKE_DIALOGO_NO_ENVIO:-}" == "$etapa" ]]; then
      printf 'Do you want to proceed?\\n❯ 1. Yes\\n' > "$FAKE_TELA"
    fi
    if [[ "$etapa" == clear ]]; then
      touch "$FAKE_TELA.clear"
    fi
    # O /clear só troca de sessão se for submetido com Enter.
    if [[ "$etapa" == enter && -f "$FAKE_TELA.clear" && "${FAKE_CLEAR_LENTO:-0}" == 0 ]]; then
      rm "$FAKE_TELA.clear"
      s="$HOME/.cache/agents-dash/claude"
      sed 's/"s1"/"s2"/; s/"used_percentage": [0-9]*/"used_percentage": 2/' "$s/s1.json" > "$s/s2.json"
      rm "$s/s1.json"; printf 'nova\\n❯ \\n' > "$FAKE_TELA"
    fi ;;
esac
"""

POWERSHELL = """#!/bin/bash
printf 'aviso\\n' >> "$FAKE_LOG"
"""


IDLE = "algo\n❯ \n"


def _ambiente(tmp_path, pct=75, tela=IDLE, idade=0):
    home, proj, bin_ = tmp_path / "home", tmp_path / "proj", tmp_path / "bin"
    (home / ".cache/agents-dash/claude").mkdir(parents=True)
    (proj / ".orq").mkdir(parents=True)
    bin_.mkdir()
    (bin_ / "tmux").write_text(FAKE)
    (bin_ / "tmux").chmod(0o755)
    (bin_ / "powershell.exe").write_text(POWERSHELL)
    (bin_ / "powershell.exe").chmod(0o755)
    (bin_ / "systemctl").write_text('#!/bin/bash\nprintf "systemctl %s\\n" "$*" >> "$FAKE_LOG"\n')
    (bin_ / "systemctl").chmod(0o755)
    (proj / ".orq/crons.md").write_text("# Lembretes\n")
    snap = {"session_id": "s1", "tmux_pane": "%1", "_written_at": time.time() - idade, "cwd": str(proj),
            "context_window": {"used_percentage": pct}}
    (home / ".cache/agents-dash/claude/s1.json").write_text(json.dumps(snap))
    (tmp_path / "tela").write_text(tela)
    env = {**os.environ, "HOME": str(home), "PATH": f"{bin_}:/usr/bin:/bin", "FAKE_TELA": str(tmp_path / "tela"),
           "FAKE_LOG": str(tmp_path / "log"), "ORQ_REVEZAR_INTERVALO": "0",
           "ORQ_REVEZAR_ESPERA": "0", "ORQ_REVEZAR_TENTATIVAS": "2"}
    for key in ("CLAUDE_CONFIG_DIR", "ORQ_PAINEL", "ORQ_SESSION", "ORQ_REVEZAR_PCT", "TMUX"):
        env.pop(key, None)
    return env, home, proj


def _roda(env):
    subprocess.run([str(RAIZ / "bin/orq-revezar")], env=env, check=True)


def _log(tmp_path):
    f = tmp_path / "log"
    return [x for x in f.read_text().splitlines() if not x.startswith("systemctl")] if f.exists() else []


def _st(home):
    return json.loads((home / ".cache/orq-revezar/s1.json").read_text())


def _prepara_etapa2(tmp_path, env, home, proj, largura=40):
    _roda(env)
    st = _st(home)
    est = proj / ".orq/estado.md"
    est.write_text("novo")
    (proj / ".orq/FILA.md").write_text("# Fila atualizada\n")
    eco = "\n".join(textwrap.wrap("❯ " + st["pedido"], largura))
    return st, eco


def test_etapa1_dispara_uma_vez(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    _roda(env)
    _roda(env)
    envios = [x for x in _log(tmp_path) if "[revezamento] Leia" in x]
    assert len(envios) == 1 and _st(home)["etapa"] == "pedido"
    assert "REVEZAR-PRONTO-" in _st(home)["codigo"]
    assert "Contexto em 75%" in _instrucao_pedido(proj)


def test_abaixo_do_limiar_nao_faz_nada(tmp_path):
    env, _, _ = _ambiente(tmp_path, pct=49)
    _roda(env)
    assert _log(tmp_path) == []


def test_fila_ausente_nao_reabre(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    (proj / ".orq/estado.md").write_text("x")
    _roda(env)
    st = _st(home)
    _confirma_transcricao(tmp_path, home, st)
    (tmp_path / "tela").write_text(f"{st['codigo']}\n❯ \n")
    _roda(env)
    assert _limpou(tmp_path) == 0
    assert "FILA.md não existe" in _instrucao_pedido(proj)


def test_caixa_de_permissao_nao_envia(tmp_path):
    env, _, _ = _ambiente(tmp_path, tela="Do you want to proceed?\n❯ 1. Yes\n")
    _roda(env)
    assert _log(tmp_path) == []


def test_ocupado_ou_rascunho_nao_envia(tmp_path):
    for i, tela in enumerate(("trabalhando… (esc to interrupt)\n❯ \n", "algo\n❯ rascunho do usuario\n")):
        tp = tmp_path / str(i)
        tp.mkdir()
        env, _, _ = _ambiente(tp, pct=50, tela=tela)
        _roda(env)
        assert _log(tp) == []


def test_conversa_mudando_entre_capturas_nao_impede_envio(tmp_path):
    env, _, _ = _ambiente(tmp_path)
    (tmp_path / "tela.2").write_text("outra coisa\n❯ \n")
    _roda(env)
    assert len(_pedidos(tmp_path)) == 1


def test_permissao_na_segunda_captura_nao_envia(tmp_path):
    env, _, _ = _ambiente(tmp_path)
    (tmp_path / "tela.2").write_text("Do you want to proceed?\n❯ 1. Yes\n")
    _roda(env)
    assert _log(tmp_path) == []


def _limpou(tmp_path):
    return sum(x == "-t %1 -l /clear" for x in _log(tmp_path))


def _retomadas(tmp_path):
    return [x for x in _log(tmp_path) if "Sessão nova após revezamento" in x]


def _confirma_transcricao(tmp_path, home, st):
    transcrito = tmp_path / "confirmacao.jsonl"
    snap = home / ".cache/agents-dash/claude/s1.json"
    snap.write_text(json.dumps({**json.loads(snap.read_text()), "transcript_path": str(transcrito)}))
    transcrito.write_text(_fala({"type": "text", "text": st["codigo"]}))


def test_etapa2_limpa_na_mesma_janela_e_retoma_uma_vez(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    _confirma_transcricao(tmp_path, home, st)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    _roda(env)
    _roda(env)
    assert _limpou(tmp_path) == 1 and len(_retomadas(tmp_path)) == 1
    assert _st(home)["etapa"] == "feito"
    assert not (home / ".cache/orq-revezar/retomada.json").exists()
    copias = list((proj / ".orq/fila-copias").glob("FILA-????????-??????-??????.md"))
    assert len(copias) == 1 and copias[0].read_bytes() == (proj / ".orq/FILA.md").read_bytes()
    assert "retomada enviada" in (proj / ".orq/eventos.jsonl").read_text()


def test_clear_lento_retoma_na_rodada_seguinte(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    _confirma_transcricao(tmp_path, home, st)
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
    _confirma_transcricao(tmp_path, home, st)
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
    assert not _pedidos(tmp_path)


def test_sugestao_esmaecida_no_prompt_conta_como_vazio(tmp_path):
    env, home, _ = _ambiente(tmp_path, tela="algo\n\x1b[39m❯\xa0\x1b[2mok, corrige e segue\x1b[0m\n")
    _roda(env)
    assert any("[revezamento] Leia" in x for x in _log(tmp_path)) and _st(home)["etapa"] == "pedido"


def test_estado_lido_do_projeto_mesmo_com_cwd_em_worktree(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    snap = home / ".cache/agents-dash/claude/s1.json"
    d = json.loads(snap.read_text())
    d["workspace"] = {"current_dir": str(proj / ".worktrees/t1"), "project_dir": str(proj)}
    snap.write_text(json.dumps(d))
    (proj / ".orq/estado.md").write_text("x")
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    assert (proj / ".orq/revezamento-pedido.md").is_file()
    _confirma_transcricao(tmp_path, home, st)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    _roda(env)
    assert _limpou(tmp_path) == 1


def _envelhece(home, **campos):
    arq = home / ".cache/orq-revezar/s1.json"
    arq.write_text(json.dumps({**json.loads(arq.read_text()), **campos}))


def _instrucao_pedido(proj):
    return (proj / ".orq/revezamento-pedido.md").read_text()


def _pedidos(tmp_path):
    return [x for x in _log(tmp_path) if "[revezamento] Leia" in x]


def test_pedido_sem_resposta_refaz_uma_vez_e_para(tmp_path):
    env, home, _ = _ambiente(tmp_path)
    _roda(env)
    antigo = _st(home)["codigo"]
    _envelhece(home, hora=time.time() - 1801)
    _roda(env)
    assert len(_pedidos(tmp_path)) == 2
    assert _st(home)["etapa"] == "pedido" and _st(home)["codigo"] != antigo
    _roda(env)
    assert len(_pedidos(tmp_path)) == 2
    _envelhece(home, hora=time.time() - 1801)
    _roda(env)
    assert len(_pedidos(tmp_path)) == 2
    assert _log(tmp_path).count("aviso") == 2
    assert "pedido sem confirmação" in _st(home)["parou"]


def test_pedido_vencido_e_refeito_apos_contexto_baixar(tmp_path):
    env, home, _ = _ambiente(tmp_path)
    _roda(env)
    _envelhece(home, hora=time.time() - 1801)
    snap = home / ".cache/agents-dash/claude/s1.json"
    snap.write_text(json.dumps({**json.loads(snap.read_text()), "context_window": {"used_percentage": 30}}))
    _roda(env)
    assert len(_pedidos(tmp_path)) == 2
    assert _log(tmp_path).count("aviso") == 1


def test_ocupado_ha_10_min_envia_mesmo_assim(tmp_path):
    env, home, _ = _ambiente(tmp_path, pct=59, tela="trabalhando… (esc to interrupt)\n❯ \n")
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
        assert _log(tp) == ["aviso"]


def test_dialogo_que_abre_durante_o_envio_nao_recebe_enter(tmp_path):
    env, _, _ = _ambiente(tmp_path, tela="(esc to interrupt)\n❯ \n")
    env["FAKE_DIALOGO_NO_ENVIO"] = "pedido"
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
    # A mensagem continua na transcrição, com resposta e baixa no registro.
    registro = proj / ".orq/mensagens.jsonl"
    mensagem = json.loads(registro.read_text())
    with registro.open("a") as f:
        f.write(json.dumps({"id": mensagem["id"], "situacao": "respondida"}) + "\n")
    # código já fora da tela, com uma frase antes, mas na última fala
    with transcrito.open("a") as f:
        f.write(_fala({"type": "text", "text": f"Estado salvo.\n\n{st['codigo']}"}))
    _roda(env)
    assert _limpou(tmp_path) == 1


@pytest.mark.parametrize("pct", [60, 75])
def test_ocupado_a_partir_de_60_envia_imediatamente(tmp_path, pct):
    env, _, _ = _ambiente(tmp_path, pct=pct, tela="(esc to interrupt)\n❯ \n")
    _roda(env)
    assert len(_pedidos(tmp_path)) == 1


def test_limiar_configuravel(tmp_path):
    env, _, _ = _ambiente(tmp_path, pct=50)
    _roda({**env, "ORQ_REVEZAR_PCT": "51"})
    assert not _pedidos(tmp_path)
    _roda(env)
    assert len(_pedidos(tmp_path)) == 1


@pytest.mark.parametrize("etapa, enters", [("clear", 1), ("retomada", 2)])
def test_dialogo_durante_clear_ou_retomada_nao_recebe_enter(tmp_path, etapa, enters):
    env, home, proj = _ambiente(tmp_path)
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    _confirma_transcricao(tmp_path, home, st)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    _roda({**env, "FAKE_DIALOGO_NO_ENVIO": etapa})
    _roda(env)
    assert _log(tmp_path).count("-t %1 Enter") == enters
    (tmp_path / "tela").write_text("❯ texto que sobrou\n")
    _roda(env)
    assert _log(tmp_path).count("-t %1 Enter") == enters


@pytest.mark.parametrize(("caso", "motivo"), [
    ("estado", "estado.md não existe"),
    ("evento", "último evento de tarefa"),
    ("id", "não contém a tarefa aberta t1"),
    ("copia", "falha ao copiar"),
])
def test_trava_refaz_o_pedido_com_o_motivo(tmp_path, caso, motivo):
    env, home, proj = _ambiente(tmp_path)
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    orq = proj / ".orq"
    if caso == "estado":
        (orq / "estado.md").unlink()
    elif caso == "evento":
        with (orq / "eventos.jsonl").open("a") as f:
            f.write(json.dumps({"ts": time.time() + 1, "tipo": "envio", "tarefa": "t1"}) + "\n")
    elif caso == "id":
        (orq / "tarefas/t1.inicio").touch()
        (orq / "FILA.md").write_text("t10 t1-sub prefixo-t1 t1_sub\n")
    elif caso == "copia":
        (orq / "fila-copias").touch()
    _confirma_transcricao(tmp_path, home, st)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    _roda(env)
    assert _limpou(tmp_path) == 0 and len(_pedidos(tmp_path)) == 2
    assert motivo in _instrucao_pedido(proj) and motivo in (orq / "eventos.jsonl").read_text()
    assert _log(tmp_path).count("aviso") == 1


def test_fila_ignora_tarefas_encerradas_e_evento_do_revezamento(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    orq = proj / ".orq"
    tarefas = orq / "tarefas"
    for id_ in ("t1", "t2", "t3"):
        (tarefas / f"{id_}.inicio").touch()
    (tarefas / "t2.resultado.md").write_text("concluída\n")
    (tarefas / "t3.cancelada").touch()
    antiga = time.time() - 8 * 86400
    os.utime(tarefas / "t3.inicio", (antiga, antiga))
    (orq / "FILA.md").write_text("- `t1` em andamento\n")
    with (orq / "eventos.jsonl").open("a") as f:
        f.write(json.dumps({"ts": time.time() + 1, "tipo": "revezamento", "tarefa": "t1"}) + "\n")
    _confirma_transcricao(tmp_path, home, st)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    _roda(env)
    assert _limpou(tmp_path) == 1


@pytest.mark.parametrize("confirmou", [True, False])
def test_resumo_automatico_no_meio_do_revezamento(tmp_path, confirmou):
    env, home, proj = _ambiente(tmp_path)
    transcrito = tmp_path / "t.jsonl"
    snap = home / ".cache/agents-dash/claude/s1.json"
    snap.write_text(json.dumps({**json.loads(snap.read_text()), "transcript_path": str(transcrito)}))
    st, _ = _prepara_etapa2(tmp_path, env, home, proj)
    antes = _fala({"type": "text", "text": st["codigo"] if confirmou else "Preparando"})
    ts = datetime.now(UTC).isoformat()
    marco = {"type": "system", "subtype": "compact_boundary", "timestamp": ts}
    resumo = {"type": "user", "isCompactSummary": True, "timestamp": ts, "message": {"content": "Resumo"}}
    transcrito.write_text(antes + json.dumps(marco) + "\n" + json.dumps(resumo) + "\n")
    _roda(env)
    assert _limpou(tmp_path) == int(confirmou)
    assert len(_pedidos(tmp_path)) == (1 if confirmou else 2)
    _roda(env)
    assert len(_pedidos(tmp_path)) == (1 if confirmou else 2)


def test_retomada_presa_avisa_uma_vez_e_envia_quando_liberada(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    _confirma_transcricao(tmp_path, home, st)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    _roda({**env, "ORQ_REVEZAR_TENTATIVAS": "0"})
    pend = home / ".cache/orq-revezar/retomada.json"
    pend.write_text(json.dumps({**json.loads(pend.read_text()), "hora": time.time() - 601}))
    (tmp_path / "tela").write_text("Do you want to proceed?\n❯ 1. Yes\n")
    _roda(env)
    _roda(env)
    assert _retomadas(tmp_path) == [] and _log(tmp_path).count("aviso") == 1
    (tmp_path / "tela").write_text(IDLE)
    _roda(env)
    assert len(_retomadas(tmp_path)) == 1 and not pend.exists()


def test_envio_interrompido_volta_a_pedir_com_aviso(tmp_path):
    env, home, _ = _ambiente(tmp_path)
    _roda(env)
    _envelhece(home, etapa="enviando", hora=time.time() - 1801)
    antes = len(_pedidos(tmp_path))
    _roda(env)
    assert len(_pedidos(tmp_path)) == antes + 1 and _st(home)["etapa"] == "pedido"
    assert _log(tmp_path).count("aviso") == 1


def test_confirmada_com_painel_ocupado_avisa_uma_vez(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    _confirma_transcricao(tmp_path, home, st)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ rascunho\n")
    _envelhece(home, hora=time.time() - 1801)
    _roda(env)
    _roda(env)
    assert _log(tmp_path).count("aviso") == 1 and not _limpou(tmp_path)


@pytest.mark.parametrize("troca", ["projeto", "painel"])
def test_retomada_rejeita_destino_errado(tmp_path, troca):
    env, home, proj = _ambiente(tmp_path)
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    _confirma_transcricao(tmp_path, home, st)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    _roda({**env, "ORQ_REVEZAR_TENTATIVAS": "0"})
    pend = home / ".cache/orq-revezar/retomada.json"
    snap = home / ".cache/agents-dash/claude/s2.json"
    d = json.loads(snap.read_text())
    if troca == "projeto":
        d["workspace"] = {"project_dir": str(tmp_path)}
    else:
        env["ORQ_PAINEL"] = d["tmux_pane"] = "%2"
    snap.write_text(json.dumps(d))
    _roda(env)
    assert pend.exists() and not _retomadas(tmp_path)
    vencida = json.loads(pend.read_text())
    pend.write_text(json.dumps({**vencida, "hora": time.time() - 700}))
    _roda(env)
    assert not pend.exists() and len(list(pend.parent.glob("retomada-vencida-*.json"))) == 1
    assert (proj / ".orq/revezamento-retomada.md").read_text().strip()  # o aviso manda abrir este arquivo
    assert not _retomadas(tmp_path)


def test_retomada_aceita_painel_recriado_do_mesmo_projeto(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    _confirma_transcricao(tmp_path, home, st)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    _roda({**env, "ORQ_REVEZAR_TENTATIVAS": "0"})
    pend = home / ".cache/orq-revezar/retomada.json"
    snap = home / ".cache/agents-dash/claude/s2.json"
    snap.write_text(json.dumps({**json.loads(snap.read_text()), "tmux_pane": "%2"}))
    (tmp_path / "bin/tmux").write_text(FAKE.replace("%%1", "%%2"))
    _roda(env)
    assert not pend.exists() and len(_retomadas(tmp_path)) == 1
