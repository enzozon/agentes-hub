"""Revezamento sem perda: mensagem do Enzo, avisos e travas (tmux falso, HOME em tmp)."""
import importlib.util
import io
import json
import os
import subprocess
import textwrap
import time
from datetime import UTC, datetime
from importlib.machinery import SourceFileLoader
from types import SimpleNamespace

import pytest

from conftest import RAIZ
from test_revezar import FAKE, _ambiente, _envelhece, _instrucao_pedido, _limpou, _log, _pedidos, _prepara_etapa2, _retomadas, _roda, _st

_carga = SourceFileLoader("orq_hook", str(RAIZ / "bin/orq-hook"))
hook = importlib.util.module_from_spec(importlib.util.spec_from_loader("orq_hook", _carga))
_carga.exec_module(hook)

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


def test_mensagem_depois_do_codigo_troca_ao_terminar_a_resposta(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    poe = _com_transcricao(tmp_path, home)
    st, _ = _prepara_etapa2(tmp_path, env, home, proj)
    hook.registra(proj / ".orq", "s1", ["nao esta tranquilo"])
    poe(_usuario(st["pedido"]), _fala(st["codigo"]), _usuario("nao esta tranquilo"))
    _roda(env)
    assert _limpou(tmp_path) == 0 and len(_pedidos(tmp_path)) == 1  # ainda respondendo
    poe(_fala("Certo, fica onde está na fila."))
    _roda(env)
    assert len(_pedidos(tmp_path)) == 1 and _limpou(tmp_path) == 1


def test_defeito2_aviso_de_comando_depois_do_codigo_nao_anula(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    poe = _com_transcricao(tmp_path, home)
    st, _ = _prepara_etapa2(tmp_path, env, home, proj)
    poe(_usuario(st["pedido"]), _fala(st["codigo"]), _usuario(AVISO, "task-notification"), _fala("Anotado."))
    _roda(env)
    assert _limpou(tmp_path) == 1


# --- travas: tudo pronto troca; tirando um item de propósito, não troca e o motivo volta no pedido ---

def _git(*a, cwd):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=cwd, check=True, capture_output=True)


def _lanca(id_, prompt):
    uso = _ferramenta("Agent", prompt=prompt)
    uso["message"]["content"][0]["id"] = "tu_" + id_
    return [uso,
            {"type": "user", "timestamp": _agora(), "message": {"content": [{"type": "tool_result", "tool_use_id": "tu_" + id_, "content": "ok"}]},
             "toolUseResult": {"status": "async_launched", "agentId": id_, "prompt": prompt}}]


@pytest.fixture
def completo(tmp_path):
    """Sessão com tarefa, mensagem, agente e worktree, tudo salvo e com o código confirmado."""
    env, home, proj = _ambiente(tmp_path, pct=60)
    orq, wt = proj / ".orq", proj / ".worktrees/t7"
    _git("init", "-q", cwd=proj)
    (proj / ".gitignore").write_text(".orq/\n.worktrees/\n")
    _git("add", ".gitignore", cwd=proj)
    _git("commit", "-qm", "inicio", cwd=proj)
    _git("worktree", "add", "-q", str(wt), "-b", "t7", cwd=proj)
    (wt / "novo.py").write_text("x = 1\n")
    (orq / "fila-copias").mkdir()
    (orq / f"fila-copias/FILA-{time.strftime('%Y%m%d-%H%M%S', time.localtime(time.time() - 60))}.md").write_text(
        "| 007 | a |\n| 008 | b |\n| F2 | c |\n")
    poe = _com_transcricao(tmp_path, home, _usuario("troca a cor do botão"), *_lanca("ag1", "Tarefa t7: faça X"), _fala("Certo."))
    _roda(env)
    st = _st(home)
    (orq / "FILA.md").write_text("| 007 | a, worktree t7 |\n| F2 | c |\n")
    (orq / "FILA-historico.md").write_text("| 22/12 | 008 | b | no ar |\n")
    (orq / "estado.md").write_text(f"- agente ag1 | worktree: {wt} | próximo passo: rodar os testes | tarefa: .orq/agentes/ag1.md\n"
                                   "- t7 sem commit: novo.py\n")
    poe(_usuario(st["pedido"]), _fala("Salvo.\n\n" + st["codigo"]))
    # o hook não rodou: o registro é completado pela transcrição quando a mensagem deixa de ser recente
    (orq / "mensagens.jsonl").write_text(json.dumps({"id": "m1", "ts": 1, "hora": "h", "sid": "s1", "texto": "troca a cor do botão",
                                                     "situacao": "sem resposta"}) + "\n"
                                         + json.dumps({"id": "m1", "situacao": "na fila", "tarefa": "007"}) + "\n")
    return SimpleNamespace(env=env, home=home, proj=proj, orq=orq, wt=wt, poe=poe, tmp=tmp_path, st=st)


def test_tudo_salvo_troca_e_copia_os_quatro_arquivos(completo):
    c = completo
    _roda(c.env)
    assert _limpou(c.tmp) == 1
    nova = max((c.orq / "fila-copias").glob("FILA-*.md")).stem[5:]
    for nome in ("FILA.md", "estado.md", "crons.md", "mensagens.jsonl"):
        base, ext = nome.split(".")
        assert (c.orq / f"fila-copias/{base}-{nova}.{ext}").read_bytes() == (c.orq / nome).read_bytes()
    assert "Tarefa t7: faça X" in (c.orq / "agentes/ag1.md").read_text()
    assert '"tipo": "troca"' in (c.orq / "revezamentos.jsonl").read_text()


@pytest.mark.parametrize(("tira", "motivo"), [
    ("tarefa", "tarefa sumiu da .orq/FILA.md e não está no .orq/FILA-historico.md: 008"),
    ("mensagem", "mensagem do Enzo sem situação no registro"),
    ("agente", "subagente ag1 ativo não está no .orq/estado.md"),
    ("agente_sem_passo", "subagente ag1 no .orq/estado.md sem próximo passo"),
    ("codigo", "worktree t7 tem 1 alteração(ões) sem commit"),
    ("copia", ".orq/crons.md não existe"),
])
def test_trava_barra_quando_falta_um_item(completo, tira, motivo):
    c = completo
    estado = (c.orq / "estado.md").read_text()
    if tira == "tarefa":
        (c.orq / "FILA-historico.md").unlink()
    elif tira == "mensagem":
        (c.orq / "mensagens.jsonl").write_text("")
        antiga = json.dumps({**_usuario("troca a cor do botão"), "timestamp": "2026-12-22T10:00:00.000Z"}) + "\n"
        arq = c.tmp / "t.jsonl"
        arq.write_text(antiga + "".join(arq.read_text().splitlines(keepends=True)[1:]))
    elif tira == "agente":
        (c.orq / "estado.md").write_text(estado.replace("ag1", "outro"))
    elif tira == "agente_sem_passo":
        (c.orq / "estado.md").write_text(estado.replace("próximo passo: rodar os testes | ", ""))
    elif tira == "codigo":
        (c.orq / "estado.md").write_text(estado.replace("novo.py", ""))
    elif tira == "copia":
        (c.orq / "crons.md").unlink()
    _roda(c.env)
    assert _limpou(c.tmp) == 0 and motivo in _instrucao_pedido(c.proj)
    assert motivo in (c.orq / "revezamentos.jsonl").read_text()
    assert (c.wt / "novo.py").exists()


def test_commit_de_salvamento_dispensa_a_lista(completo):
    c = completo
    (c.orq / "estado.md").write_text((c.orq / "estado.md").read_text().replace("novo.py", ""))
    _git("add", "novo.py", cwd=c.wt)
    _git("commit", "-qm", "salva", cwd=c.wt)
    _roda(c.env)
    assert _limpou(c.tmp) == 1


def test_agente_que_terminou_nao_e_cobrado(completo):
    c = completo
    (c.orq / "estado.md").write_text("t7: novo.py\n")
    linhas = (c.tmp / "t.jsonl").read_text().splitlines(keepends=True)
    linhas.insert(3, json.dumps(_usuario(AVISO.replace("bsh1", "ag1"), "task-notification")) + "\n")
    (c.tmp / "t.jsonl").write_text("".join(linhas))
    _roda(c.env)
    assert _limpou(c.tmp) == 1


# --- testes obrigatórios da 7.1 ---

def _confirma(poe, st, proj, fala="Respondido.\n\n"):
    """A sessão salva os arquivos, marca as mensagens e devolve o código."""
    orq = proj / ".orq"
    for nome in ("FILA.md", "estado.md"):
        (orq / nome).write_text(f"# {nome} {st['codigo']}\n")
    hook.marca(orq, [m["id"] for m in hook.abertas(orq)], "respondida")
    poe(_usuario(st["pedido"]), _fala(fala + st["codigo"]))


def test_mensagem_2_s_antes_do_pedido_e_respondida_e_a_troca_acontece(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=70)
    poe = _com_transcricao(tmp_path, home, _usuario("e o mapa?"))
    hook.registra(proj / ".orq", "s1", ["e o mapa?"])
    _roda(env)
    assert _pedidos(tmp_path) == []
    poe(_fala("O mapa está na fila."))
    reg = proj / ".orq/mensagens.jsonl"  # passa o tempo em que a mensagem ainda é recente
    reg.write_text(json.dumps({**json.loads(reg.read_text()), "ts": time.time() - 11}) + "\n")
    _roda(env)
    assert len(_pedidos(tmp_path)) == 1
    _confirma(poe, _st(home), proj)
    _roda(env)
    assert _limpou(tmp_path) == 1 and hook.abertas(proj / ".orq") == []


def test_mensagem_depois_do_codigo_reutiliza_confirmacao(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=70)
    poe = _com_transcricao(tmp_path, home)
    _roda(env)
    _confirma(poe, _st(home), proj)
    hook.registra(proj / ".orq", "s1", ["nao esta tranquilo"])
    poe(_usuario("nao esta tranquilo"))
    _roda(env)
    assert _limpou(tmp_path) == 0 and len(_pedidos(tmp_path)) == 1
    poe(_fala("Certo."))
    reg = proj / ".orq/mensagens.jsonl"
    reg.write_text(reg.read_text().replace('"ts": 1', '"ts": 1, "z": 1'))
    _roda(env)
    assert len(_pedidos(tmp_path)) == 1 and _limpou(tmp_path) == 1
    assert hook.abertas(proj / ".orq") == []


@pytest.mark.parametrize("origem", ["task-notification", "peer"])
def test_aviso_depois_do_codigo_troca_e_fica_no_estado(tmp_path, origem):
    env, home, proj = _ambiente(tmp_path, pct=70)
    poe = _com_transcricao(tmp_path, home)
    _roda(env)
    _confirma(poe, _st(home), proj)
    aviso = _usuario(AVISO if origem != "peer" else "Another Claude session sent a message", origem)
    aviso["origin"]["from"] = "ag9"
    poe(aviso, _ferramenta("Edit", file_path=str(proj / ".orq/estado.md")), _fala("Anotado."))
    _roda(env)
    assert _limpou(tmp_path) == 1
    assert f"- {'ag9' if origem == 'peer' else 'bsh1'} terminou depois do código" in (proj / ".orq/estado.md").read_text()


def test_trabalho_novo_num_aviso_depois_do_codigo_refaz_em_1_min(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=70)
    poe = _com_transcricao(tmp_path, home)
    _roda(env)
    _confirma(poe, _st(home), proj)
    poe(_usuario(AVISO, "task-notification"), _ferramenta("Bash", command="gh pr merge"), _fala("Mesclei."))
    _roda(env)
    assert _limpou(tmp_path) == 0 and len(_pedidos(tmp_path)) == 1
    _envelhece(home, hora=time.time() - 61)
    _roda(env)
    assert len(_pedidos(tmp_path)) == 2


def test_resumo_automatico_com_pedido_pendente_preserva_copia_e_mensagem(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=70)
    orq = proj / ".orq"
    poe = _com_transcricao(tmp_path, home)
    for n in ("FILA.md", "estado.md"):
        (orq / n).write_text("| 007 | a |\n")
    _roda(env)
    hook.registra(orq, "s1", ["pedido no meio"])
    assert _hook(env, proj, "PreCompact", trigger="auto").returncode == 0
    assert {f.name.split("-")[0] for f in (orq / "fila-copias").iterdir()} == {"FILA", "estado", "crons", "mensagens"}
    volta = _hook(env, proj, "SessionStart", source="compact").stdout
    assert hook.abertas(orq)[0]["id"] in volta and "releia .orq/FILA.md" in volta
    poe({"type": "system", "subtype": "compact_boundary", "timestamp": _agora()})
    snap = home / ".cache/agents-dash/claude/s1.json"
    snap.write_text(json.dumps({**json.loads(snap.read_text()), "context_window": {"used_percentage": 12}}))
    reg = orq / "mensagens.jsonl"
    reg.write_text(reg.read_text().replace('"ts": 1', '"ts": 1, "z": 1'))
    _roda(env)
    assert len(_pedidos(tmp_path)) == 1 and _limpou(tmp_path) == 0
    assert [m["texto"] for m in hook.abertas(orq)] == ["pedido no meio"]
    assert "mensagem do Enzo sem situação" in (orq / "revezamentos.jsonl").read_text()


def _fila_em(orq, texto, quando):
    (orq / "FILA.md").write_text(texto)
    os.utime(orq / "FILA.md", (quando, quando))


def _evento(orq, quando):
    with (orq / "eventos.jsonl").open("a") as f:
        f.write(json.dumps({"ts": quando, "tipo": "resultado", "tarefa": "t1"}) + "\n")


@pytest.mark.parametrize("certo", [True, False])
def test_relogio_voltando_1_4_s_nao_engana_a_validacao(tmp_path, certo):
    env, home, proj = _ambiente(tmp_path, pct=60)
    orq, t = proj / ".orq", time.time()
    poe = _com_transcricao(tmp_path, home)
    _roda(env)
    st = _st(home)
    (orq / "estado.md").write_text("ok")
    os.utime(orq / "estado.md", (st["hora"] - 1.4, st["hora"] - 1.4))  # salvo depois, com hora de antes do pedido
    if certo:  # evento, relógio volta, FILA salva depois com hora menor
        _evento(orq, t)
        _roda(env)
        _fila_em(orq, "nova\n", t - 1.4)
    else:  # FILA salva, relógio volta, evento posterior com hora menor
        _fila_em(orq, "nova\n", t)
        _roda(env)
        _evento(orq, t - 1.4)
    poe(_usuario(st["pedido"]), _fala(st["codigo"]))
    _roda(env)
    assert _limpou(tmp_path) == int(certo)
    if not certo:
        assert "último evento de tarefa" in _instrucao_pedido(proj)


# --- escada, avisos e troca manual ---

def _sobe(home, pct):
    snap = home / ".cache/agents-dash/claude/s1.json"
    snap.write_text(json.dumps({**json.loads(snap.read_text()), "context_window": {"used_percentage": pct}}))


def _cru(tmp_path):
    return (tmp_path / "log").read_text()


def test_escada_por_contexto(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=52)
    orq = proj / ".orq"
    (orq / "FILA.md").write_text("| 007 |\n")
    (orq / "estado.md").write_text("x\n")
    _roda(env)
    for pct, pedidos, telegrama in ((66, 2, 0), (76, 3, 1), (81, 4, 1)):
        _sobe(home, pct)
        _envelhece(home, hora=time.time() - 61)
        _roda(env)
        assert len(_pedidos(tmp_path)) == pedidos and f"passou de {pct - 1}%" in _instrucao_pedido(proj)
        assert _cru(tmp_path).count("orq-telegram.service") == telegrama
        assert _cru(tmp_path).count("aviso\n") == 1
        assert (orq / "fila-copias").exists() == (pct == 81)
    assert "PARE tudo" in _instrucao_pedido(proj) and _limpou(tmp_path) == 0


def test_troca_manual_pede_abaixo_do_limite_e_diz_o_que_falta(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=20)
    (proj / ".orq/FILA.md").write_text("| 007 |\n")
    (proj / ".orq/estado.md").write_text("x\n")
    _com_transcricao(tmp_path, home, *_lanca("ag1", "faça X"))
    r = subprocess.run([str(RAIZ / "bin/orq-trocar")], env=env, capture_output=True, text=True)
    assert "pedido de troca enviado" in r.stdout and "subagente ag1 ativo não está no .orq/estado.md" in r.stdout
    assert len(_pedidos(tmp_path)) == 1 and _limpou(tmp_path) == 0
    (tmp_path / "tela").write_text("algo\n❯ rascunho\n")
    _envelhece(home, hora=time.time() - 301)
    r = subprocess.run([str(RAIZ / "bin/orq-trocar")], env=env, capture_output=True, text=True)
    assert "esperando a confirmação" in r.stdout


def test_confere_na_sessao_nova(completo):
    c = completo
    _roda(c.env)

    def confere():
        return subprocess.run([str(RAIZ / "bin/orq-revezar"), "confere"], env=c.env, cwd=c.proj, capture_output=True, text=True)
    r = confere()
    assert r.returncode == 0 and "2 tarefas abertas antes, 2 agora" in r.stdout and "Tudo bate." in r.stdout
    (c.orq / "FILA.md").write_text("| 007 | t7 |\n")
    r = confere()
    assert r.returncode == 1 and "NÃO BATE: tarefa sumiu" in r.stdout and "F2" in r.stdout


# --- hook ---

def _hook(env, proj, tipo, **campos):
    return subprocess.run([str(RAIZ / "bin/orq-hook")], input=json.dumps({"hook_event_name": tipo, "session_id": "s1", "cwd": str(proj), **campos}),
                          env={**env, "CLAUDE_PROJECT_DIR": str(proj), "TMUX_PANE": "%1", "ORQ_PAINEL": "%1"}, capture_output=True, text=True)


def test_hook_grava_mascarado_e_ignora_automaticas(tmp_path):
    env, _, proj = _ambiente(tmp_path)
    for texto in ("a senha é abacaxi9 e o CPF 111.222.333-44", AVISO, "/clear", "[revezamento] Contexto em 50%"):
        r = _hook(env, proj, "UserPromptSubmit", prompt=texto)
        assert (r.returncode, r.stdout) == (0, "")
    (m,) = hook.mensagens(proj / ".orq")
    assert m["texto"] == "a senha é [SENHA] e o CPF [CPF]" and m["situacao"] == "sem resposta"
    assert (proj / ".orq/mensagens.jsonl").stat().st_mode & 0o077 == 0


def test_hook_nao_grava_dentro_do_git_nem_de_outro_painel(tmp_path):
    env, _, proj = _ambiente(tmp_path)
    _git("init", "-q", cwd=proj)
    assert _hook(env, proj, "UserPromptSubmit", prompt="oi").returncode == 0
    (proj / ".gitignore").write_text(".orq/\n")
    outro = {**env, "CLAUDE_PROJECT_DIR": str(proj), "TMUX_PANE": "%2", "ORQ_PAINEL": "%1"}
    subprocess.run([str(RAIZ / "bin/orq-hook")], input=json.dumps({"hook_event_name": "UserPromptSubmit", "prompt": "oi"}),
                   env=outro, text=True, check=True)
    assert not (proj / ".orq/mensagens.jsonl").exists()


def test_hook_que_falha_nao_bloqueia(tmp_path):
    env, _, proj = _ambiente(tmp_path)
    (proj / ".orq/mensagens.jsonl").mkdir()
    r = _hook(env, proj, "UserPromptSubmit", prompt="oi")
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")
    r = subprocess.run([str(RAIZ / "bin/orq-hook")], input="{quebrado", env=env, capture_output=True, text=True)
    assert r.returncode == 0


@pytest.mark.parametrize(("entrada", "saida"), [
    ("senha: Abc@123", "senha: [SENHA]"),
    ("a senha da MAPFRE é tulipa", "a senha da MAPFRE é [SENHA]"),
    ("cpf 11122233344", "cpf [CPF]"),
    ("API_KEY=abc123", "API_KEY=[SENHA]"),
    ("use sk-ant-abcdefghijkl", "use [CHAVE]"),
    ("https://u:p4ss@site.com/x", "https://[SENHA]@site.com/x"),
    ("commit 2179244338078c286015d38800a334abbb07ab10 da #471", "commit 2179244338078c286015d38800a334abbb07ab10 da #471"),
    ("troca aos 50% sem perder nada, 22/12/2026", "troca aos 50% sem perder nada, 22/12/2026"),
])
def test_mascara(entrada, saida):
    assert hook.mascara(entrada) == saida


def test_marcar_mensagem_exige_tarefa_que_existe(tmp_path):
    env, _, proj = _ambiente(tmp_path)
    orq = proj / ".orq"
    (orq / "FILA.md").write_text("| 007 | a |\n")
    hook.registra(orq, "s1", ["um", "dois"])
    a, b = (m["id"] for m in hook.mensagens(orq))

    def marca(*args):
        return subprocess.run([str(RAIZ / "bin/orq-revezar"), "mensagens", *args], env=env, cwd=proj, capture_output=True, text=True)
    assert a in marca().stdout and marca(a, "099").returncode == 1 and marca("mxxx", "respondida").returncode == 1
    assert marca(a, "007").returncode == 0 and marca(b, "respondida").returncode == 0
    assert hook.abertas(orq) == []


def _carrega_revezar():
    carga = SourceFileLoader("orq_revezar", str(RAIZ / "bin/orq-revezar"))
    rev = importlib.util.module_from_spec(importlib.util.spec_from_loader("orq_revezar", carga))
    carga.exec_module(rev)
    return rev


@pytest.mark.parametrize("largura", [50, 65, 200])
def test_eco_de_linhas_curtas_mesmo_com_quebra_no_meio_da_palavra(largura):
    rev = _carrega_revezar()
    pedido = rev.LINHA_PEDIDO.format(cod="REVEZAR-PRONTO-0123ab")
    for texto in (pedido, rev.LINHA_RETOMADA):
        assert hook.automatica(texto) and len(texto) <= 100 and "\n" not in texto
        assert not rev.DIALOGO.search(texto)
        linha = "❯ " + texto
        quebra = "\n  ".join(textwrap.wrap(linha, width=largura))
        corte = "\n  ".join(linha[i:i + largura] for i in range(0, len(linha), largura))
        for eco in (quebra, corte):
            assert rev.eco_do_envio(f"{'─' * largura}\n{eco}\n{'─' * largura}\nstatus", texto)


@pytest.mark.parametrize("caixa", ["[Pasted text #1]", "rascunho alheio"])
def test_envio_nao_submete_nem_apaga_outra_caixa(tmp_path, caixa):
    env, _, _ = _ambiente(tmp_path)
    _tmux(tmp_path, '"$4" > "$FAKE_TELA"', f"'{caixa}' > \"$FAKE_TELA\"")
    _roda(env)
    assert len(_pedidos(tmp_path)) == 1
    assert "-t %1 Enter" not in _log(tmp_path)
    assert "-t %1 C-u" not in _log(tmp_path)
    assert (tmp_path / "tela").read_text() == f"❯ {caixa}\n"


def test_enter_falhou_limpa_o_texto_proprio_e_permite_repetir(tmp_path):
    env, _, _ = _ambiente(tmp_path)
    _tmux(tmp_path, 'send-keys) shift;', 'send-keys) [[ "$*" == *" Enter" ]] && exit 1; shift;')
    _roda(env)
    assert _log(tmp_path).count("-t %1 C-u") == 1
    assert (tmp_path / "tela").read_text() == "algo\n❯ \n"
    (tmp_path / "bin/tmux").write_text(FAKE)
    _roda(env)
    assert len(_pedidos(tmp_path)) == 2 and _log(tmp_path).count("-t %1 Enter") == 1


@pytest.mark.parametrize("largura", [50, 65])
@pytest.mark.parametrize("rascunho", ["", "rascunho alheio"])
def test_limpeza_apaga_uma_linha_visual_por_vez(monkeypatch, largura, rascunho):
    rev = _carrega_revezar()
    texto = rev.LINHA_PEDIDO.format(cod="REVEZAR-PRONTO-0123ab")
    primeira, segunda = texto[:largura - 2], texto[largura - 2:]
    caixa = f"❯ {primeira}\n  {segunda}"
    proxima = None
    teclas = []
    esperas = []

    def tmux(comando, *args):
        nonlocal proxima
        if comando == "capture-pane":
            return f"{caixa}\n{'─' * largura}"
        assert comando == "send-keys" and args[-1] == "C-u" and proxima is None
        teclas.append(args[-1])
        esperas.clear()
        proxima = f"❯ {rascunho or primeira}" if len(teclas) == 1 else "❯ "
        return ""

    def dormir(segundos):
        nonlocal caixa, proxima
        esperas.append(segundos)
        if sum(esperas) >= 0.4:
            caixa, proxima = proxima, None

    monkeypatch.setattr(rev, "claude_vivo", lambda _: True)
    monkeypatch.setattr(rev, "tmux", tmux)
    monkeypatch.setattr(rev.time, "sleep", dormir)
    rev.limpa_envio("%1", texto)
    assert teclas == ["C-u"] * (1 if rascunho else 2)
    assert caixa == f"❯ {rascunho}"


@pytest.mark.parametrize("prefixo", [False, True])
def test_limpeza_exige_eco_inteiro_no_inicio_e_limita_tentativas(monkeypatch, prefixo):
    rev = _carrega_revezar()
    texto = rev.LINHA_PEDIDO.format(cod="REVEZAR-PRONTO-0123ab")
    teclas = []

    monkeypatch.setattr(rev, "claude_vivo", lambda _: True)
    monkeypatch.setattr(rev, "tela", lambda _: "❯ " + (texto[:40] if prefixo else texto))

    def tmux(*args):
        teclas.append(args[-1])
        return ""

    monkeypatch.setattr(rev, "tmux", tmux)
    monkeypatch.setattr(rev.time, "sleep", lambda _: None)
    rev.limpa_envio("%1", texto)
    assert teclas == ["C-u"] * (0 if prefixo else 5)


def test_envio_aceita_eco_apos_um_segundo(monkeypatch):
    rev = _carrega_revezar()
    texto = rev.LINHA_PEDIDO.format(cod="REVEZAR-PRONTO-0123ab")
    teclas = []
    esperas = []

    def tmux(*args):
        teclas.append(args[-1])
        return ""

    monkeypatch.setattr(rev, "claude_vivo", lambda _: True)
    monkeypatch.setattr(rev, "tmux", tmux)
    monkeypatch.setattr(rev, "tela", lambda _: f"❯ {texto if sum(esperas) >= 1 else ''}")
    monkeypatch.setattr(rev.time, "sleep", esperas.append)
    assert rev.envia("%1", texto) is None
    assert esperas == [0.2] * 5
    assert teclas == [texto, "Enter"]


@pytest.mark.parametrize("etapa", ["pedido", "retomada"])
def test_falha_ao_publicar_instrucao_impede_digitacao(tmp_path, etapa):
    env, home, proj = _ambiente(tmp_path, pct=60)
    arq = proj / ".orq" / f"revezamento-{etapa}.md"
    if etapa == "retomada":
        _confirma_na_tela(tmp_path, env, home, proj)
    arq.mkdir()  # os.replace não pode substituir um diretório por um arquivo
    _roda(env)
    log = _log(tmp_path)
    if etapa == "pedido":
        assert not _pedidos(tmp_path) and "-t %1 Enter" not in log
    else:
        assert _limpou(tmp_path) == 1 and not _retomadas(tmp_path)
        assert (home / ".cache/orq-revezar/retomada.json").exists()
    assert f"falha ao gravar .orq/{arq.name}" in (arq.parent / "revezamentos.jsonl").read_text()


def test_arquivos_de_instrucao_mascarados_e_privados(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    (home / ".cache/orq-revezar").mkdir()
    (home / ".cache/orq-revezar/s1.json").write_text(json.dumps({"refazer": "senha: ficticia9."}))
    poe = _com_transcricao(tmp_path, home)
    st, _ = _prepara_etapa2(tmp_path, env, home, proj)
    pedido = proj / ".orq/revezamento-pedido.md"
    assert pedido.stat().st_mode & 0o777 == 0o600
    assert "ficticia9" not in pedido.read_text()
    assert "[SENHA]" in pedido.read_text()
    assert str(tmp_path / "t.jsonl") in pedido.read_text()
    assert st["codigo"] in pedido.read_text()
    poe(_usuario(st["pedido"]), _fala(st["codigo"]))
    _roda(env)
    retomada = proj / ".orq/revezamento-retomada.md"
    assert retomada.stat().st_mode & 0o777 == 0o600
    assert str(tmp_path / "t.jsonl") in retomada.read_text()
    assert "orq-revezar confere" in retomada.read_text()
    assert "60% de contexto" in retomada.read_text()


def test_lista_de_agentes_nao_segura_a_troca(monkeypatch):
    """22/12: os contadores dos auxiliares mudavam a cada segundo e o painel nunca parecia livre."""
    carga = SourceFileLoader("orq_revezar_tela", str(RAIZ / "bin/orq-revezar"))
    rv = importlib.util.module_from_spec(importlib.util.spec_from_loader("orq_revezar_tela", carga))
    carga.exec_module(rv)
    n = iter(range(100))

    def painel(caixa="❯ ", meio="● pronto"):
        return lambda *a: (f"{meio}\n───\n{caixa}\n───\n  auto mode on · ← 2 agents\n\n  ● main\n"
                           f"  ◯ general-purpose  Select permission rows   17m {next(n)}s · ↓ 248.9k tokens\n")
    monkeypatch.setenv("ORQ_REVEZAR_INTERVALO", "0")
    monkeypatch.setattr(rv, "tmux", painel())
    assert rv.ocioso("%0")[0]
    monkeypatch.setattr(rv, "tmux", painel(caixa="❯ texto do Enzo"))
    assert not rv.ocioso("%0")[0]
    monkeypatch.setattr(rv, "tmux", painel(meio="Do you want to proceed?"))
    assert not rv.ocioso("%0")[0]
    monkeypatch.setattr(rv, "tmux", lambda *a: f"● linha {next(n)}\n❯ \n")  # conversa ainda mudando
    assert rv.ocioso("%0")[0]


def test_duas_copias_no_mesmo_segundo(tmp_path):
    for n in ("FILA.md", "estado.md", "crons.md"):
        (tmp_path / n).write_text(n)
    assert set(hook.copia_tudo(tmp_path).values()).isdisjoint(hook.copia_tudo(tmp_path).values())
    assert len(list((tmp_path / "fila-copias").iterdir())) == 8


def _confirma_na_tela(tmp, env, home, proj):
    st, eco = _prepara_etapa2(tmp, env, home, proj)
    _com_transcricao(tmp, home, _usuario(st["pedido"]), _fala(st["codigo"]))
    _mostra_codigo(tmp, st)
    return st


def _mostra_codigo(tmp, st):
    (tmp / "tela").write_text(f"● {st['codigo']}\n❯ \n")


def _tmux(tmp, antigo, novo):
    assert antigo in FAKE
    (tmp / "bin/tmux").write_text(FAKE.replace(antigo, novo, 1))


def _executa(env, *args):
    return subprocess.run([str(RAIZ / "bin/orq-revezar"), *args], env=env, capture_output=True, text=True, check=True)


def test_estado_ilegivel_registra_e_avisa(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=80)
    pasta = home / ".cache/orq-revezar"
    pasta.mkdir()
    (pasta / "s1.json").write_text("{")
    for _ in range(2):
        _executa(env)
    assert "estado do revezamento ilegível" in (proj / ".orq/revezamentos.jsonl").read_text()
    assert _log(tmp_path) == ["aviso"]
    assert (pasta / "s1.json").read_text() == "{"


def test_select_em_saida_comum_nao_impede_pedido(tmp_path):
    env, _, proj = _ambiente(tmp_path, pct=60, tela="Consulta executada: SELECT 1\n❯ \n")
    _roda(env)
    _roda(env)
    assert len(_pedidos(tmp_path)) == 1
    assert _log(tmp_path).count("-t %1 Enter") == 1


@pytest.mark.parametrize("envio", ["-l /clear", "Enter"])
def test_envio_com_erro_nao_e_dado_como_feito(tmp_path, envio):
    env, home, proj = _ambiente(tmp_path, pct=60)
    _confirma_na_tela(tmp_path, env, home, proj)
    _tmux(tmp_path, 'send-keys) shift;', f'send-keys) [[ "$*" == *"{envio}" ]] && exit 1; shift;')
    _roda(env)
    assert _limpou(tmp_path) == (envio == "Enter")
    assert _log(tmp_path).count("-t %1 Enter") == 1
    assert _st(home)["etapa"] == "pedido"
    assert '"tipo": "troca"' not in (proj / ".orq/revezamentos.jsonl").read_text()
    assert "tmux" in (proj / ".orq/revezamentos.jsonl").read_text()


@pytest.mark.parametrize("nome", ["FILA-{agora}-123456.md", "FILA-20000101-150000.md"])
def test_protege_tarefa_da_ultima_copia(tmp_path, nome):
    env, home, proj = _ambiente(tmp_path, pct=60)
    _confirma_na_tela(tmp_path, env, home, proj)
    orq = proj / ".orq"
    copias = orq / "fila-copias"
    copias.mkdir()
    (copias / nome.format(agora=time.strftime("%Y%m%d-%H%M%S"))).write_text("| 042 | tarefa omitida da fila |\n")
    _roda(env)
    assert _limpou(tmp_path) == 0


def test_barra_arquivo_de_worktree_ativo_omitido(completo):
    c = completo
    tarefas = c.orq / "tarefas"
    tarefas.mkdir(exist_ok=True)
    (tarefas / "007.inicio").touch()
    (tarefas / "007.md").write_text(f"Worktree: {c.wt}\n")
    estado = c.orq / "estado.md"
    estado.write_text(estado.read_text().replace("novo.py", ""))
    assert subprocess.check_output(["git", "-C", str(c.wt), "status", "--porcelain"], text=True) == "?? novo.py\n"
    _roda(c.env)
    assert _limpou(c.tmp) == 0


def test_cache_do_pytest_sem_commit_nao_barra(completo):
    c, rv = completo, _carrega_revezar()
    cache = c.wt / ".pytest_cache"
    cache.mkdir()
    (cache / "temporario").touch()
    estado = (c.orq / "estado.md").read_text()
    assert ".pytest_cache" in subprocess.check_output(["git", "-C", str(c.wt), "status", "--porcelain"], text=True)
    assert rv.falta_codigo(c.proj, c.orq, "", estado) == []
    (c.wt / "outro.py").touch()
    assert "outro.py" in rv.falta_codigo(c.proj, c.orq, "", estado)[0]


def test_rejeita_arquivo_alheio_como_tarefa(completo):
    c = completo
    estado = c.orq / "estado.md"
    estado.write_text(estado.read_text().replace(".orq/agentes/ag1.md", ".orq/crons.md"))
    _roda(c.env)
    assert _limpou(c.tmp) == 0


def test_rascunho_surgido_durante_envio_bloqueia_enter(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    _confirma_na_tela(tmp_path, env, home, proj)
    _tmux(tmp_path, 'touch "$FAKE_TELA.clear"',
          'touch "$FAKE_TELA.clear"; printf "❯ /clear texto do dono\\n" > "$FAKE_TELA"')
    _roda({**env, "FAKE_CLEAR_LENTO": "1"})
    assert (tmp_path / "tela").read_text() == "❯ /clear texto do dono\n"
    assert "-t %1 -l /clear" in _log(tmp_path)
    assert _log(tmp_path).count("-t %1 Enter") == 1


def test_mensagem_entre_validacao_e_enter_e_registrada(completo):
    c = completo
    msg = "Pedido fictício entregue logo antes do Enter."
    arq = c.tmp / "t.jsonl"
    chegada = c.tmp / "chegada.json"
    chegada.write_text(json.dumps(_usuario(msg), ensure_ascii=False) + "\n")
    _tmux(c.tmp, 'touch "$FAKE_TELA.clear"',
          'touch "$FAKE_TELA.clear"; cat "$FAKE_CHEGADA" >> "$FAKE_TRANSCRICAO"')
    _roda({**c.env, "FAKE_CHEGADA": str(chegada), "FAKE_TRANSCRICAO": str(arq)})
    assert _limpou(c.tmp) == 1 and msg in arq.read_text()
    assert _log(c.tmp).count("-t %1 Enter") == 1
    assert "transcrição ou registro mudou" in (c.orq / "revezamentos.jsonl").read_text()
    assert all(msg not in f.read_text() for f in (c.orq / "fila-copias").glob("mensagens-*.jsonl"))
    # Se o hook não gravar, a rodada seguinte recupera a mensagem após a janela de espera.
    linhas = arq.read_text().splitlines()
    linhas[-1] = json.dumps({**json.loads(linhas[-1]), "timestamp": "2000-01-01T00:00:00Z"})
    arq.write_text("\n".join(linhas) + "\n")
    _roda(c.env)
    assert any(m["texto"] == msg for m in hook.abertas(c.orq))
    assert _log(c.tmp).count("-t %1 Enter") == 1


def test_retomada_nao_envia_para_shell_apos_snapshot_novo(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    _confirma_na_tela(tmp_path, env, home, proj)
    _roda({**env, "ORQ_REVEZAR_TENTATIVAS": "0"})
    env["FAKE_COMANDO"] = "bash"
    (tmp_path / "tela").write_text("> \n")
    _roda(env)
    assert not _retomadas(tmp_path)
    assert _log(tmp_path).count("-t %1 Enter") == 2


def test_hook_mascara_senha_ficticia_com_espacos(tmp_path):
    env, _, proj = _ambiente(tmp_path)
    _hook(env, proj, "UserPromptSubmit", prompt='A senha é "pessego seco amarelo".')
    msg = json.loads((proj / ".orq/mensagens.jsonl").read_text())["texto"]
    assert '"[SENHA]"' in msg and "pessego seco amarelo" not in msg


def test_cache_mascara_texto_do_agente(completo):
    c = completo
    arq = c.tmp / "t.jsonl"
    arq.write_text(arq.read_text().replace(r"Tarefa t7: fa\u00e7a X", "Tarefa t7: senha=Ficticia123"))
    tarefa = c.orq / "agentes/ag1.md"
    tarefa.unlink()
    _roda(c.env)
    assert "Ficticia123" not in tarefa.read_text()
    ultima = c.home / ".cache/orq-revezar/ultima.json"
    assert "senha=[SENHA]" in ultima.read_text()
    assert "Ficticia123" not in ultima.read_text()


def test_vigia_e_rodada_avulsa_serializam_envio(tmp_path):
    env, _, _ = _ambiente(tmp_path, pct=60)
    _tmux(tmp_path, 'case "$*" in', """if [[ "$*" == *"-l [revezamento]"* ]]; then
        touch "$FAKE_TELA.iniciou"
        until [[ -e "$FAKE_TELA.continua" ]]; do sleep 0.02; done
      fi
      case "$*" in""")
    with subprocess.Popen([str(RAIZ / "bin/orq-revezar"), "vigia"], env=env, start_new_session=True) as vigia:
        try:
            limite = time.monotonic() + 8
            while not (tmp_path / "tela.iniciou").exists() and time.monotonic() < limite:
                time.sleep(0.02)
            assert (tmp_path / "tela.iniciou").exists()
            _roda(env)
        finally:
            (tmp_path / "tela.continua").touch()
            limite = time.monotonic() + 3
            while "-t %1 Enter" not in _log(tmp_path) and time.monotonic() < limite:
                time.sleep(0.02)
            vigia.terminate()
    assert len(_pedidos(tmp_path)) == 1
    assert _log(tmp_path).count("-t %1 Enter") == 1


def test_dialogo_aberto_apos_captura_bloqueia_enter(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    _confirma_na_tela(tmp_path, env, home, proj)
    _tmux(tmp_path, 'capture-pane) cat "$FAKE_TELA";',
          'capture-pane) cat "$FAKE_TELA"; if [[ -e "$FAKE_TELA.clear" ]]; then '
          'printf "Do you want to proceed?\\n❯ 1. Yes\\n" > "$FAKE_TELA"; fi;')
    _roda({**env, "FAKE_CLEAR_LENTO": "1", "ORQ_REVEZAR_TENTATIVAS": "0"})
    assert (tmp_path / "tela").read_text() == "Do you want to proceed?\n❯ 1. Yes\n"
    assert "-t %1 -l /clear" in _log(tmp_path)
    assert _log(tmp_path).count("-t %1 Enter") == 1


def test_transcricao_indisponivel_bloqueia_clear(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    st = _confirma_na_tela(tmp_path, env, home, proj)
    caminho = tmp_path / "t.jsonl"
    with caminho.open("a") as f:
        f.write(json.dumps(_usuario("Pedido ainda sem resposta.")) + "\n")
    caminho.rename(tmp_path / "transcricao-guardada.jsonl")
    _mostra_codigo(tmp_path, st)
    _roda(env)
    assert _limpou(tmp_path) == 0
    assert "transcrição indisponível" in (proj / ".orq/revezamentos.jsonl").read_text()


def test_pedido_embrulhado_e_colagem_humana(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    st, _ = _prepara_etapa2(tmp_path, env, home, proj)
    pedido = f'<pasted_content id="1">\n{st["pedido"]}\n</pasted_content>'
    humano = '<pasted_content id="2">\nSELECT 1\n</pasted_content>'
    _hook(env, proj, "UserPromptSubmit", prompt=pedido)
    _hook(env, proj, "UserPromptSubmit", prompt=humano)
    mensagens = hook.mensagens(proj / ".orq")
    assert [m["texto"] for m in mensagens] == [humano]
    # Uma linha antiga do hook, antes desta correção, não pode bloquear a troca.
    hook.registra(proj / ".orq", "s1", [pedido], ts=1)
    _com_transcricao(tmp_path, home, {**_usuario(pedido), "timestamp": "2000-01-01T00:00:00Z"}, _fala(st["codigo"]))
    hook.marca(proj / ".orq", [mensagens[0]["id"]], "respondida")
    _roda(env)
    assert _limpou(tmp_path) == 1
    registros = hook.mensagens(proj / ".orq")
    assert [(m["texto"], m["situacao"]) for m in registros] == [(humano, "respondida"), (pedido, "automática")]


def test_copias_mascaram_senha_em_texto_e_jsonl(completo):
    c = completo
    segredo = "pessego seco amarelo"
    with (c.orq / "estado.md").open("a") as f:
        f.write(f'A senha é "{segredo}".\n')
    with (c.orq / "mensagens.jsonl").open("a") as f:
        f.write(json.dumps({"id": "m2", "ts": 1, "hora": "h", "sid": "s1", "situacao": "respondida", "texto": f"password='{segredo}'"}) + "\n")
    _roda(c.env)
    assert _limpou(c.tmp) == 1
    for f in (c.orq / "fila-copias").iterdir():
        assert segredo not in f.read_text()
    assert "[SENHA]" in max((c.orq / "fila-copias").glob("estado-*.md")).read_text()
    assert "[SENHA]" in max((c.orq / "fila-copias").glob("mensagens-*.jsonl")).read_text()


def test_r061_fila_e_estado_sem_regravacao(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    poe = _com_transcricao(tmp_path, home)
    orq = proj / ".orq"
    _evento(orq, time.time() - 10)
    (orq / "FILA.md").write_text("| 007 | na fila |\n")
    (orq / "estado.md").write_text("Sem agentes.\n")
    _roda(env)
    st = _st(home)
    poe(_usuario(st["pedido"]), _fala(st["codigo"]))
    assert "Tudo bate." in _executa_atual(env, proj, "confere").stdout
    _roda(env)
    assert _limpou(tmp_path) == 1 and len(_pedidos(tmp_path)) == 1


def _executa_atual(env, proj, *args):
    return subprocess.run([str(RAIZ / "bin/orq-revezar"), *args], env=env, cwd=proj, capture_output=True, text=True)


def test_r061_tela_rolada_relogio_e_lista_nao_travam(monkeypatch):
    rev = _carrega_revezar()
    quadros = iter(["● texto antigo\n❯ \n───\n● main 12:00 60%\n",
                    "Jump to bottom\n❯ \n───\n● main 12:01 61%\n"])
    monkeypatch.setattr(rev, "tmux", lambda *a: next(quadros))
    monkeypatch.setenv("ORQ_REVEZAR_INTERVALO", "0")
    assert rev.ocioso("%0")[0]


def test_r061_resumo_baixo_encerra_e_so_reabre_no_limite(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    orq = proj / ".orq"
    poe = _com_transcricao(tmp_path, home)
    (orq / "FILA.md").write_text("| 007 | a |\n")
    (orq / "estado.md").write_text("Sem agentes.\n")
    _roda(env)
    assert _hook(env, proj, "PreCompact", trigger="auto").returncode == 0
    poe(_fala(_st(home)["codigo"]), {"type": "system", "subtype": "compact_boundary", "timestamp": _agora()})
    _sobe(home, 32)
    _roda(env)
    _roda(env)
    assert _limpou(tmp_path) == 0 and len(_pedidos(tmp_path)) == 1
    eventos = (orq / "eventos.jsonl").read_text()
    assert eventos.count("resumo automático") == 1
    _sobe(home, 50)
    _roda(env)
    assert len(_pedidos(tmp_path)) == 2


def test_r061_instalador_habilita_as_duas_units():
    instalador = (RAIZ / "install.sh").read_text()
    assert 'systemctl --user daemon-reload' in instalador
    assert 'systemctl --user enable --now orq-telegram.service orq-revezar.service' in instalador
    assert "WantedBy=default.target" in (RAIZ / "systemd/orq-telegram.service").read_text()


def test_r061_fluxo_real_sem_segundo_pedido(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    poe = _com_transcricao(tmp_path, home)
    st, _ = _prepara_etapa2(tmp_path, env, home, proj)
    poe(_usuario(st["pedido"]), _fala(st["codigo"]))
    (tmp_path / "tela").write_text("Jump to bottom\n❯ rascunho\n───\n")
    _roda(env)
    assert _limpou(tmp_path) == 0
    hook.registra(proj / ".orq", "s1", ["Terminou?"])
    poe(_usuario("Terminou?"))
    (tmp_path / "tela").write_text("Jump to bottom\n❯ \n───\n")
    _roda(env)
    assert _limpou(tmp_path) == 0
    poe(_fala("Sim."))
    (tmp_path / "tela.2").write_text("Jump to bottom\n❯ \n───\n  61% · 12:01\n● main\n")
    _roda(env)
    assert _limpou(tmp_path) == 1 and len(_pedidos(tmp_path)) == 1
    assert hook.abertas(proj / ".orq") == []


def test_r061_vigia_avulso_respeita_trava_do_servico(tmp_path):
    import fcntl

    env, home, _ = _ambiente(tmp_path, pct=60)
    cache = home / ".cache/orq-revezar"
    cache.mkdir()
    with (cache / "vigia.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        _executa(env, "vigia-rodada")
        assert _pedidos(tmp_path) == []
    _executa(env, "vigia-rodada")
    assert len(_pedidos(tmp_path)) == 1


def test_r061_segunda_falha_igual_para_e_avisa(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    orq = proj / ".orq"
    poe = _com_transcricao(tmp_path, home)
    (orq / "FILA.md").write_text("# Fila\n")
    (orq / "estado.md").write_text("Sem agentes.\n")
    (orq / "crons.md").unlink()
    _roda(env)
    for _ in range(2):
        st = _st(home)
        poe(_usuario(st["pedido"]), _fala(st["codigo"]))
        _roda(env)
    _roda(env)
    assert len(_pedidos(tmp_path)) == 2
    assert _cru(tmp_path).count("orq-telegram.service") == 1
    aviso, = (home / ".cache/orq-revezar/telegram").glob("*.txt")
    assert ".orq/crons.md não existe" in aviso.read_text()


def test_r061_confere_agora_e_troca_barram_evento_posterior(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    poe = _com_transcricao(tmp_path, home)
    st, _ = _prepara_etapa2(tmp_path, env, home, proj)
    _evento(proj / ".orq", time.time())
    texto = ".orq/FILA.md não foi atualizada depois do último evento de tarefa"
    confere = _executa_atual(env, proj, "confere")
    assert confere.returncode == 1 and texto in confere.stdout
    assert texto in _executa_atual(env, proj, "agora").stdout
    poe(_usuario(st["pedido"]), _fala(st["codigo"]))
    _roda(env)
    assert _limpou(tmp_path) == 0 and texto in _instrucao_pedido(proj)


@pytest.mark.parametrize(("tela", "motivo"), [
    ("❯ rascunho\n", "rascunho na caixa de entrada"),
    ("❯ \n  rascunho multilinha\n───\n", "rascunho na caixa de entrada"),
    ("Do you want to proceed?\n❯ 1. Yes\n", "diálogo aberto"),
    ("(esc to interrupt)\n❯ \n", "trabalho em curso"),
    ("Jump to bottom\n", "caixa de entrada não encontrada"),
])
def test_r061_registra_impedimento_exato(tmp_path, tela, motivo):
    env, home, proj = _ambiente(tmp_path, pct=60)
    st, _ = _prepara_etapa2(tmp_path, env, home, proj)
    _com_transcricao(tmp_path, home, _usuario(st["pedido"]), _fala(st["codigo"]))
    (tmp_path / "tela.2").write_text(tela)
    _roda(env)
    assert _limpou(tmp_path) == 0
    assert motivo in (proj / ".orq/revezamentos.jsonl").read_text()


def test_r061_telegram_preserva_aviso_quando_unit_falta(tmp_path, monkeypatch):
    rev = _carrega_revezar()
    cache = tmp_path / "cache"
    eventos = []
    monkeypatch.setattr(rev, "CACHE", cache)
    monkeypatch.setattr(rev, "evento", lambda cwd, tipo, mensagem: eventos.append(mensagem))
    monkeypatch.setattr(rev.subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=5, stderr=b"Failed to start orq-telegram.service: Unit orq-telegram.service not found."))
    rev.telegram(tmp_path, "falha fictícia")
    fila, = (cache / "telegram").glob("*.txt")
    assert fila.read_text().strip() == "Revezamento: falha fictícia"
    assert eventos == ["Telegram pendente na fila local: orq-telegram.service indisponível"]


def test_r061_trabalho_apos_codigo_exige_novo_pedido(tmp_path):
    env, home, proj = _ambiente(tmp_path, pct=60)
    poe = _com_transcricao(tmp_path, home)
    st, _ = _prepara_etapa2(tmp_path, env, home, proj)
    poe(_usuario(st["pedido"]), _fala(st["codigo"]))
    hook.registra(proj / ".orq", "s1", ["Pode responder?"])
    poe(_usuario("Pode responder?"))
    _evento(proj / ".orq", time.time())
    (proj / ".orq/FILA.md").write_text("| 007 | tarefa nova |\n")
    poe(_fala("Sim."))
    _roda(env)
    assert _limpou(tmp_path) == 0 and len(_pedidos(tmp_path)) == 2
    assert "mudaram depois do código" in _instrucao_pedido(proj)


@pytest.mark.parametrize("painel,dono,libera", [("codex codex", "codex", True), ("codex bash", "codex", False),
                                                ("claude2 claude", "claude2", True), ("claude claude", "claude2", False),
                                                ("agy agy", "codex", False), ("codex codex", "", False)])
def test_executor_durante_conferencia(completo, monkeypatch, painel, dono, libera):
    c, rv = completo, _carrega_revezar()
    t = c.orq / "tarefas"
    t.mkdir(exist_ok=True)
    (t / "r1.inicio").touch()
    (t / "r1.md").write_text(f"Clone: {c.wt} (branch teste)")
    if dono:
        (t / "r1.agente").write_text(dono)
    monkeypatch.setattr(rv, "tmux", lambda *args: painel)
    (c.wt / "edicao").touch()
    def conferir():
        return rv.falta_codigo(c.proj, c.orq, "", (c.orq / "estado.md").read_text())
    assert bool(conferir()) != libera
    if libera:
        assert not conferir()
        assert (c.orq / "estado.md").read_text().count(f"executor {dono} | worktree: {c.wt} | tarefa: r1") == 1
    else:
        (c.wt / "edicao").unlink()
        assert conferir()  # até o arquivo já descrito depende do dono da tarefa aberta


@pytest.mark.parametrize("linha, declara", [
    ("Worktree: /x/.worktrees/a", True), ("- Worktree da branch: `/x/.worktrees/a`", True),
    ("Repositório: /x/.worktrees/a", True), ("**Pasta de trabalho:** /x/.worktrees/a", True),
    ("Tarefa crítica. Worktree: /x/.worktrees/a", True), ("Use o clone: /x/.worktrees/a", True),
    ("Não mexa no worktree /x/.worktrees/a", False), ("Leia /x/.worktrees/a/spec.md", False),
])
def test_rotulos_que_declaram_o_worktree(linha, declara):
    rv = _carrega_revezar()
    achados = [p for ln in rv.LINHA_WORKTREE.findall(linha) for p in rv.WORKTREE.findall(ln)]
    assert achados == (["/x/.worktrees/a"] if declara else [])


def test_worktree_so_citado_no_pedido_nao_tem_dono(completo, monkeypatch):
    c, rv = completo, _carrega_revezar()
    t = c.orq / "tarefas"
    t.mkdir(exist_ok=True)
    (t / "r1.inicio").touch()
    (t / "r1.agente").write_text("codex")
    (t / "r1.md").write_text(f"Worktree: /x/.worktrees/outro\nNão mexa em {c.wt}\n")
    monkeypatch.setattr(rv, "tmux", lambda *args: "codex codex")
    (c.wt / "edicao").touch()
    assert "edicao" in rv.falta_codigo(c.proj, c.orq, "", (c.orq / "estado.md").read_text())[0]




def test_hook_recupera_cauda_e_preserva_proxima_mensagem(tmp_path):
    hook.registra(tmp_path, "s", ["primeira"])
    with (tmp_path / "mensagens.jsonl").open("ab") as f:
        f.write(b'{"texto":"incompleto')
    hook.registra(tmp_path, "s", ["segunda"])
    assert [m["texto"] for m in hook.mensagens(tmp_path)] == ["primeira", "segunda"]


def test_hook_preserva_pedido_apos_comando():
    assert hook.automatica("/model opus")
    assert not hook.automatica("/clear, mas antes anote meu pedido")


def test_lote_interrompido_preserva_prova_da_mensagem(tmp_path):
    for nome in ("FILA.md", "estado.md", "crons.md"):
        (tmp_path / nome).touch()
    hook.registra(tmp_path, "s", ["antes da cópia"])
    hook.copia_tudo(tmp_path)
    (tmp_path / "mensagens.jsonl").write_text("")
    (tmp_path / "fila-copias/FILA-29991231-235959-000000.md").touch()
    assert _carrega_revezar().falta_mensagem_da_copia(tmp_path)


def test_vigia_envia_no_meio_da_troca_sem_perder_a_tarefa(completo):
    """O vigia distribui depois da confirmação: a troca segue e a sessão nova encontra a tarefa e o agente."""
    c = completo
    t = c.orq / "tarefas"
    t.mkdir(exist_ok=True)
    (t / "F2.md").write_text("# F2\n")
    (t / "F2.agente").write_text("claude2\n")
    for ext in ("inicio", "vigia"):
        (t / f"F2.{ext}").touch()
    with (c.orq / "eventos.jsonl").open("a") as f:
        for tipo in ("modelo", "envio", "distribuicao"):
            f.write(json.dumps({"ts": time.time() + 5, "de": "vigia", "para": "claude2", "tipo": tipo, "tarefa": "F2"}) + "\n")
    _roda(c.env)
    assert _limpou(c.tmp) == 1
    copia = max((c.orq / "fila-copias").glob("estado-*.md")).read_text()
    assert copia.count("- enviada pelo vigia: F2 | agente: claude2") == 1
    assert _carrega_revezar().tarefas_abertas(c.orq).__next__() == "F2"


def test_vigia_envia_tarefa_fora_da_fila_e_a_troca_espera(completo):
    c = completo
    t = c.orq / "tarefas"
    t.mkdir(exist_ok=True)
    (t / "T99.agente").write_text("claude2")
    for ext in ("inicio", "vigia"):
        (t / f"T99.{ext}").touch()
    _roda(c.env)
    assert _limpou(c.tmp) == 0 and "não contém a tarefa aberta T99" in _instrucao_pedido(c.proj)


def test_hook_pula_linha_com_utf8_invalido(tmp_path):
    hook.registra(tmp_path, "s", ["primeira"])
    hook.registra(tmp_path, "s", ["segunda"])
    arquivo = tmp_path / "mensagens.jsonl"
    primeira, segunda = arquivo.read_bytes().splitlines(keepends=True)
    arquivo.write_bytes(primeira + b'{"texto":"\xff","id":"ruim"}\n' + segunda)
    assert [m["texto"] for m in hook.abertas(tmp_path)] == ["primeira", "segunda"]


def test_telegram_arquiva_aviso_vencido_e_invalido_sem_bloquear_fila(tmp_path, monkeypatch):
    revezar = _carrega_revezar()
    monkeypatch.setattr(revezar, "CACHE", tmp_path)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "ficticio")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "123")
    fila = tmp_path / "telegram"
    fila.mkdir()
    velho, ruim, novo = [fila / f"{n}.txt" for n in range(3)]
    velho.write_text("venceu")
    os.utime(velho, (1, 1))
    ruim.write_bytes(b"\xff")
    novo.write_text("enviar")
    enviados = []

    def envia(req, timeout):
        enviados.append(json.loads(req.data)["text"])
        return io.BytesIO()

    monkeypatch.setattr(revezar.urllib.request, "urlopen", envia)
    assert revezar.envia_telegram() is None
    assert enviados == ["enviar"]
    assert not list(fila.glob("*.txt"))
    assert (fila / "vencidos" / velho.name).read_text() == "venceu"
    assert (fila / "invalidos" / ruim.name).read_bytes() == b"\xff"


def test_tarefas_abertas_inclui_resultado_vazio_e_ignora_abandonada(tmp_path):
    tarefas = tmp_path / "tarefas"
    tarefas.mkdir()
    (tarefas / "vazio.inicio").touch()
    (tarefas / "vazio.resultado.md").touch()
    for nome, dias in (("recente", 6), ("abandonada", 8)):
        marca = tarefas / f"{nome}.inicio"
        marca.touch()
        os.utime(marca, (time.time() - dias * 86400,) * 2)
    revezar = _carrega_revezar()
    assert list(revezar.tarefas_abertas(tmp_path)) == ["recente", "vazio"]
    assert revezar.tarefas_abandonadas(tmp_path) == ["abandonada"]


def test_troca_registra_tarefa_abandonada_sem_travar(completo):
    c = completo
    t = c.orq / "tarefas"
    t.mkdir(exist_ok=True)
    (t / "V1.agente").write_text("codex")
    os.utime(t / "V1.agente", (1, 1))
    _roda(c.env)
    assert _limpou(c.tmp) == 1
    registros = [json.loads(ln) for ln in (c.orq / "revezamentos.jsonl").read_text().splitlines()]
    assert [r["abandonadas"] for r in registros if r["tipo"] == "troca"] == [["V1"]]


def test_registra_lembrete_sem_id(tmp_path):
    estado = tmp_path / "estado.md"
    estado.touch()
    revezar = _carrega_revezar()
    avisos = [("Confira a fila às 15h", {"origin": {"kind": "cron"}})]
    for _ in range(2):
        revezar.anota_avisos(tmp_path, avisos)
    assert estado.read_text().count("Confira a fila às 15h") == 1


def test_troca_manual_sem_claude_falha(tmp_path):
    env, home, _ = _ambiente(tmp_path)
    env.update(FAKE_COMANDO="bash", FAKE_PID="999999999")
    r = subprocess.run([RAIZ / "bin/orq-trocar"], env=env, capture_output=True, text=True)
    assert r.returncode == 1 and "o Claude não está rodando" in r.stderr
    assert not (home / ".cache/orq-revezar/manual.json").exists()


def test_tarefa_de_entrega_incerta_entra_nas_travas(tmp_path):
    tarefas = tmp_path / "tarefas"
    tarefas.mkdir()
    (tarefas / "incerta.entrega-incerta").write_text("codex\n")
    assert list(_carrega_revezar().tarefas_abertas(tmp_path)) == ["incerta"]


# --- comprovante por troca ---

def _troca_feita(c, antiga, nova, agentes=("ag1",)):
    """Deixa o painel numa sessão nova, como a retomada deixa depois do /clear."""
    cache = c.home / ".cache/orq-revezar"
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "retomada.json").unlink(missing_ok=True)
    (cache / "ultima.json").write_text(json.dumps({"sid": antiga, "nova": nova, "cwd": str(c.proj), "ativos": {
        a: {"tipo": "subagente", "texto": "x"} for a in agentes}}))
    transcrito = c.tmp / f"{nova}.jsonl"
    transcrito.write_text("")
    for velho in (c.home / ".cache/agents-dash/claude").glob("*.json"):
        velho.unlink()
    (c.home / f".cache/agents-dash/claude/{nova}.json").write_text(json.dumps({
        "session_id": nova, "tmux_pane": "%1", "_written_at": time.time(), "cwd": str(c.proj),
        "transcript_path": str(transcrito), "context_window": {"used_percentage": 5}}))


def _confere(c):
    return subprocess.run([str(RAIZ / "bin/orq-revezar"), "confere"], env=c.env, cwd=c.proj, capture_output=True, text=True)


def _comprovantes(c):
    return (c.orq / "comprovantes-troca.md").read_text().splitlines()


@pytest.fixture
def trocado(completo):
    _roda(completo.env)
    _troca_feita(completo, "s1", "s2")
    return completo


def test_comprovante_igual_conta_as_trocas_seguidas(trocado):
    c = trocado
    r = _confere(c)
    assert r.returncode == 0, r.stdout + r.stderr
    [linha] = _comprovantes(c)
    assert "tarefas 2→2 · sem resposta 0→0 · agentes 1→1 · igual · 1 seguida igual" in linha
    assert r.stdout.splitlines()[-1] == linha
    _troca_feita(c, "s2", "s3")
    _confere(c)
    assert "2 seguidas iguais" in _comprovantes(c)[-1] and len(_comprovantes(c)) == 2
    _troca_feita(c, "s9", "s10")  # houve troca sem comprovante no meio
    _confere(c)
    assert "1 seguida igual" in _comprovantes(c)[-1]


def test_comprovante_diferente_zera_a_conta(trocado):
    c = trocado
    _confere(c)
    _troca_feita(c, "s2", "s3", agentes=("ag1", "ag2"))
    (c.orq / "FILA.md").write_text("| 007 | a, worktree t7 |\n| 009 | n |\n")
    hook.registra(c.orq, "s3", ["segredo do Enzo"])
    r = _confere(c)
    linha = _comprovantes(c)[-1]
    assert r.returncode == 1
    assert "tarefas saíram F2" in linha and "tarefas entraram 009" in linha and "sem resposta 0→1" in linha
    assert "sem resposta entraram m" in linha and "0 seguidas iguais" in linha and "segredo" not in linha


def test_comprovante_repetido_na_mesma_sessao_atualiza_a_linha_ate_ficar_igual(trocado):
    c = trocado
    fila = c.orq / "FILA.md"
    inteira = fila.read_text()
    fila.write_text("| 007 | a, worktree t7 |\n")
    _confere(c)
    [linha] = _comprovantes(c)
    assert "tarefas 2→1" in linha and "0 seguidas iguais" in linha
    fila.write_text(inteira)
    _confere(c)
    [linha] = _comprovantes(c)
    assert "1 seguida igual" in linha
    fila.write_text(inteira + "| 009 | n |\n")  # trabalho normal depois da troca
    r = _confere(c)
    assert _comprovantes(c) == [linha] and r.stdout.splitlines()[-1] == linha


def test_comprovante_que_nao_grava_avisa_e_nao_derruba(trocado):
    c = trocado
    (c.orq / "comprovantes-troca.tmp").mkdir()
    r = _confere(c)
    assert r.returncode == 0 and "Tudo bate." in r.stdout
    assert "comprovante não gravado" in r.stdout and "1 seguida igual" in r.stdout.splitlines()[-1]
