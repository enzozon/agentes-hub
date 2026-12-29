import fcntl
import json
import os
import subprocess
from datetime import UTC, datetime, timedelta

import pytest
from conftest import RAIZ


@pytest.fixture
def entrega(tmp_path):
    subprocess.run(["git", "init", "-q", tmp_path], check=True)
    tarefas = tmp_path / ".orq/tarefas"
    tarefas.mkdir(parents=True)
    (tarefas / "r1.md").write_text("# exemplo")
    (tarefas / "r1.resultado.md").write_text("anterior")
    for nome, script in {
        "sleep": "exit 0",
        "tmux": """echo "$*" >> chamadas-tmux
case "$1" in
list-panes) echo "%2 $AGENTE";;
display-message) echo "$PROCESSO";;
capture-pane) if [ "$MODO" = resumo ]; then echo '● PR approved and merged (auto-approved)'
    if [ -e digitado ]; then echo 'Working (esc to interrupt)'; else echo '›'; fi
  elif [ "$MODO" = pedido ]; then printf 'Approve this command?\n›\n'
  elif [ -e digitado ] && [ "$MODO" = ok ]; then echo 'Working (esc to interrupt)'
  elif [[ "$MODO" = agy-* ]]; then
    if [ "$MODO" = agy-quebrada ]; then printf '> Auto mode: edits & safe commands auto-appr\noved (shift+tab to cycle)\n'
    else echo '> Auto mode: edits & safe commands auto-approved (shift+tab to cycle)'; fi
    if [ "$MODO" = agy-permissao ]; then echo 'Approve this command?'; fi
    if [ -e digitado ]; then echo 'esc to cancel'; fi
  elif [ "$MODO" = iniciando ]; then echo iniciando
  elif [ "$MODO" = rascunho ]; then echo '› texto do Enzo'
  elif [ "$MODO" = cursor ] && [ ! -e digitado ]; then printf '› \033[7mA\033[0;2mlguma sugestão\033[0m\n'
  elif [ "$MODO" = cursor ]; then echo 'Working (esc to interrupt)'
  else printf '\033[1m%s\033[0m\u00a0\033[2mAlguma sugestão\033[0m\n' "$CAMPO"; yes '' | head -30; fi;;
send-keys) echo "$*" >> teclas; case "$*" in *'[fim:r1]'*) touch digitado;;
  *' Enter') if [ "$MODO" = morto ] && [ -e digitado ]; then kill -KILL "$PPID"; fi;;
  esac;;
esac""",
    }.items():
        p = tmp_path / nome
        p.write_text("#!/bin/bash\n" + script)
        p.chmod(0o755)

    def envia(modo, *args, agente="codex", processo=None):
        env = {**os.environ, "PATH": f"{tmp_path}:/usr/bin:/bin", "MODO": modo, "AGENTE": agente,
               "PROCESSO": processo or agente, "CAMPO": "›" if agente == "codex" else "❯",
               "ORQ_VAULTS": str(tmp_path), "ORQ_SESSION": "teste", "HOME": str(tmp_path),
               "CODEX_HOME": str(tmp_path / ".codex")}
        return subprocess.run([RAIZ / "bin/orq-task", agente, "r1", "--manter-contexto", *args],
                              cwd=tmp_path, env=env, capture_output=True)
    return tarefas, envia


@pytest.mark.parametrize("modo", ["iniciando", "rascunho", "sem_aceite", "ok", "cursor"])
def test_entrega_confirmada(entrega, modo):
    t, envia = entrega
    r = envia(modo)
    if modo in ("ok", "cursor"):
        assert r.returncode == 0
        assert not (t / "r1.resultado.md").exists()
        assert any(p.read_text() == "anterior" for p in t.glob("r1.resultado.md.anterior.*"))
        assert (t / "r1.agente").read_text().strip() == "codex"
    else:
        assert r.returncode == 1
        assert not (t.parent / "eventos.jsonl").exists()
        if modo == "sem_aceite":
            assert not (t / "r1.resultado.md").exists()  # o antigo não passa por novo
            assert (t / "r1.agente").read_text().strip() == "codex" and (t / "r1.inicio").exists()
            assert any(p.read_text() == "anterior" for p in t.glob("r1.resultado.md.anterior.*"))
            assert (t / "r1.entrega-incerta").read_text().strip() == "codex"
            assert envia("ok").returncode == 1
            (t / "r1.resultado.md").write_text("novo")
            (t / "r1.resultado-pronto").touch()
            (t.parent.parent / "digitado").unlink()
            assert envia("ok").returncode == 0 and not (t / "r1.entrega-incerta").exists()
        else:
            assert (t / "r1.resultado.md").read_text() == "anterior"
            assert not (t / "r1.agente").exists()
            assert not (t.parent.parent / "teclas").exists()


@pytest.mark.parametrize(("modo", "codigo"), [("resumo", 0), ("pedido", 1)])
def test_approved_no_resumo_nao_e_pedido_de_permissao(entrega, modo, codigo):
    tarefas, envia = entrega
    r = envia(modo)
    assert r.returncode == codigo, r.stderr
    assert (tarefas.parent.parent / "teclas").exists() == (codigo == 0)


@pytest.mark.parametrize("ocupado", ["outro", "r1.envio.lock", ".codex.painel.lock", "painel_global"])
def test_recusa_entrega_concorrente(entrega, ocupado):
    t, envia = entrega
    arquivo = t / ocupado
    if ocupado == "painel_global":
        arquivo = t.parent.parent / ".cache/agentes-hub/paineis/%2.lock"
        arquivo.parent.mkdir(parents=True)
    with arquivo.open("a") as f:
        if ocupado == "outro":
            (t / "r2.agente").write_text("codex")
        else:
            fcntl.flock(f, fcntl.LOCK_EX)
        assert envia("ok").returncode == 1
        assert not (t.parent.parent / "teclas").exists()


def test_vigia_avisa_painel_ausente_uma_vez(tmp_path, entrega):
    tarefas, _ = entrega
    (tarefas / "r1.resultado.md").unlink()
    (tarefas / "r1.agente").write_text("agy2")
    est = tmp_path / ".config/agentes-hub"
    est.mkdir(parents=True)
    (est / "ultimo-dev").write_text(str(tmp_path))
    (tmp_path / "tmux").write_text("#!/bin/sh\nexit 0\n")
    env = {**os.environ, "HOME": str(tmp_path), "ORQ_REVEZAR": "0", "ORQ_SESSION": "teste",
           "PATH": f"{tmp_path}:/usr/bin:/bin"}
    for _ in range(2):
        subprocess.run([RAIZ / "bin/agentes-vigia"], cwd=tmp_path, env=env, check=True)
    avisos = (tmp_path / ".local/state/agentes-hub/erros.jsonl").read_text().splitlines()
    assert len(avisos) == 1 and "agy2" in avisos[0] and "r1" in avisos[0]



def registro_cota(agora, uso, *, minutos=300, reset=None, secundaria=False):
    janela = {"window_minutes": minutos, "used_percent": uso,
              "resets_at": int((reset or agora + timedelta(hours=1)).timestamp())}
    limites = {"primary": {"window_minutes": 10080}, "secondary": janela} if secundaria else {"primary": janela}
    return {"timestamp": agora.isoformat(), "payload": {"type": "token_count", "rate_limits": limites}}


def escreve_sessao(tmp_path, nome, *registros):
    pasta = tmp_path / ".codex/sessions/2026/12/23"
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / nome
    arquivo.write_text("".join(json.dumps(r) + "\n" if isinstance(r, dict) else r for r in registros))
    return arquivo


@pytest.mark.parametrize(("uso", "nivel", "codigo"), [
    (51, "pesado", 0), (81, "medio", 0), (99, "pesado", 0), (100, "pesado", 3), (100, "leve", 3),
])
def test_cota_antes_de_tocar_no_painel_ou_arquivos(tmp_path, entrega, uso, nivel, codigo):
    tarefas, envia = entrega
    agora = datetime.now(UTC)
    reset = agora + timedelta(hours=1)
    escreve_sessao(tmp_path, "a.jsonl", registro_cota(agora, uso, reset=reset, secundaria=True))
    escreve_sessao(tmp_path, "z.jsonl", registro_cota(agora - timedelta(minutes=1), 100))
    (tarefas / "r1.md").write_text(f"# exemplo\nnivel: {nivel}\n")
    exclude = tmp_path / ".git/info/exclude"
    anterior = exclude.read_bytes()

    resultado = envia("ok")

    assert resultado.returncode == codigo
    if codigo == 3:
        assert f"{uso}%".encode() in resultado.stderr
        assert reset.astimezone().strftime("%H:%M").encode() in resultado.stderr
        assert b"use outro agente" in resultado.stderr
        assert not (tmp_path / "chamadas-tmux").exists()
        assert not (tmp_path / ".cache").exists()
        assert not (tarefas.parent / "eventos.jsonl").exists()
        assert exclude.read_bytes() == anterior
        assert {p.name for p in tarefas.iterdir()} == {"r1.md", "r1.resultado.md"}
        assert (tarefas / "r1.resultado.md").read_text() == "anterior"
    else:
        assert (tarefas / "r1.agente").read_text().strip() == "codex"


def test_cota_vencida_ignora_registro_nulo_e_linha_truncada(tmp_path, entrega):
    _, envia = entrega
    agora = datetime.now(UTC)
    vencido = registro_cota(agora - timedelta(minutes=10), 99, reset=agora - timedelta(minutes=1))
    nulo = registro_cota(agora, 99, secundaria=True)
    nulo["payload"]["rate_limits"]["primary"] = None
    linha_grande = json.dumps({"payload": {"text": "x" * (180 * 1024)}}) + "\n"
    escreve_sessao(tmp_path, "a.jsonl", vencido, linha_grande, nulo, '{"payload":{"rate_limits":')
    resultado = envia("ok", "--nivel", "pesado")
    assert resultado.returncode == 0
    assert resultado.stderr == b""


@pytest.mark.parametrize("fonte", ["sem_sessao", "truncado", "sem_janela"])
def test_cota_indisponivel_avisa_e_envia(tmp_path, entrega, fonte):
    _, envia = entrega
    if fonte == "truncado":
        escreve_sessao(tmp_path, "a.jsonl", '{"payload":{"rate_limits":')
    elif fonte == "sem_janela":
        escreve_sessao(tmp_path, "a.jsonl", registro_cota(datetime.now(UTC), 99, minutos=10080))
    resultado = envia("ok", "--nivel", "pesado")
    assert resultado.returncode == 0
    assert "cota de 5 h do codex indisponível" in resultado.stderr.decode()


def test_erro_inesperado_na_leitura_da_cota_nao_trava(tmp_path, entrega):
    _, envia = entrega
    p = tmp_path / "python3"
    p.write_text('#!/bin/bash\ncase "$*" in *cota-codex*) exit 1;; esac\nexec /usr/bin/python3 "$@"\n')
    p.chmod(0o755)
    assert envia("ok", "--nivel", "pesado").returncode == 0


def snapshot_claude(home, conta, uso, reset, nome="s", escrito=0):
    pasta = home / ".cache/agents-dash/claude"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"{conta}-{nome}.json").write_text(json.dumps({
        "_account_dir": str(home / conta), "_written_at": escrito,
        "rate_limits": {"five_hour": {"used_percentage": uso, "resets_at": int(reset.timestamp())}}}))


@pytest.mark.parametrize(("processo", "codigo"), [("claude", 0), ("node", 0), ("bash", 1), ("codex", 1)])
def test_claude2_recebe_tarefa_so_com_o_claude_no_painel(entrega, processo, codigo):
    tarefas, envia = entrega
    r = envia("ok", "--nivel", "pesado", agente="claude2", processo=processo)
    assert r.returncode == codigo, r.stderr
    if codigo == 0:
        assert (tarefas / "r1.agente").read_text().strip() == "claude2"
        assert "/model claude-opus-5-6" in (tarefas.parent.parent / "teclas").read_text()
        assert "cota de 5 h do claude2 indisponível" in r.stderr.decode()
    else:
        assert not (tarefas.parent.parent / "teclas").exists()


@pytest.mark.parametrize(("conta1", "conta2", "nivel", "codigo"), [
    (100, 10, "pesado", 0), (0, 81, "pesado", 0), (0, 99, "medio", 0), (0, 100, "leve", 3),
])
def test_cota_do_claude2_usa_so_a_conta_2(tmp_path, entrega, conta1, conta2, nivel, codigo):
    tarefas, envia = entrega
    reset = datetime.now(UTC) + timedelta(hours=1)
    snapshot_claude(tmp_path, ".claude", conta1, reset)
    snapshot_claude(tmp_path, ".claude-conta2", conta2, reset)
    # sessão parada: regravou agora um número antigo da mesma janela, e outra ficou na janela anterior
    snapshot_claude(tmp_path, ".claude-conta2", 1, reset, "parada", escrito=9e9)
    snapshot_claude(tmp_path, ".claude-conta2", 99, reset - timedelta(hours=5), "ontem", escrito=9e9)
    r = envia("ok", "--nivel", nivel, agente="claude2", processo="claude")
    assert r.returncode == codigo, r.stderr
    if codigo == 3:
        assert f"claude2 usou {conta2}%" in r.stderr.decode()
        assert not (tmp_path / "chamadas-tmux").exists() and not (tarefas / "r1.agente").exists()


def test_cota_vencida_do_claude2_nao_barra(tmp_path, entrega):
    _, envia = entrega
    snapshot_claude(tmp_path, ".claude-conta2", 99, datetime.now(UTC) - timedelta(minutes=1))
    r = envia("ok", "--nivel", "pesado", agente="claude2", processo="claude")
    assert r.returncode == 0 and r.stderr == b""


@pytest.mark.parametrize(("bloqueado", "livre"), [("claude", "claude2"), ("claude2", "claude")])
def test_bloqueio_de_uma_conta_nao_barra_a_outra(entrega, bloqueado, livre):
    tarefas, envia = entrega
    volta = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    (tarefas.parent / "limites.json").write_text(json.dumps({bloqueado: {"volta": volta}}))
    assert envia("ok", agente=bloqueado, processo="claude").returncode == 3
    assert envia("ok", agente=livre, processo="claude").returncode == 0


@pytest.mark.parametrize("com_conversa", [True, False])
@pytest.mark.parametrize(("papel", "nome", "conta"), [
    ("claude2", "executor2", ".claude-conta2"), ("claude", "executor", ".claude")])
def test_vigia_relanca_na_conta_certa_com_resume(tmp_path, papel, nome, conta, com_conversa):
    est, cache = tmp_path / ".config/agentes-hub", tmp_path / ".cache/agents-dash/claude"
    est.mkdir(parents=True)
    cache.mkdir(parents=True)
    (est / "ultimo-dev").write_text(str(tmp_path))
    certo = "11111111-0000-4000-8000-000000000000"
    outra = ".claude" if conta == ".claude-conta2" else ".claude-conta2"
    conversas = [("22222222-0000-4000-8000-000000000000", outra, 900)] + ([(certo, conta, 100)] if com_conversa else [])
    for sid, dona, quando in conversas:  # a mais nova é da outra conta: não pode ser retomada
        transcrito = tmp_path / f"{sid}.jsonl"
        transcrito.write_text("{}")
        (cache / f"{sid}.json").write_text(json.dumps({
            "session_id": sid, "session_name": nome, "cwd": str(tmp_path), "_account_dir": str(tmp_path / dona),
            "_written_at": quando, "transcript_path": str(transcrito)}))
    fake = tmp_path / "tmux"
    fake.write_text(f"""#!/bin/bash
case "$*" in
  list-panes*) echo '%9 {papel}';;
  *pane_current_command*) echo bash;;
  *pane_pid*) echo 999999999;;
  send-keys*) echo "$4" >> {tmp_path}/teclas;;
esac""")
    fake.chmod(0o755)
    env = {"HOME": str(tmp_path), "ORQ_REVEZAR": "0", "ORQ_SESSION": "teste", "PATH": f"{tmp_path}:/usr/bin:/bin"}
    for _ in range(2):  # só na segunda verificação seguida
        assert not (tmp_path / "teclas").exists()
        subprocess.run([RAIZ / "bin/agentes-vigia"], cwd=tmp_path, env=env, check=True, capture_output=True)
    limpa = "" if papel == "claude2" else "unset CLAUDE_CONFIG_DIR; "
    prefixo = f"CLAUDE_CONFIG_DIR={tmp_path}/.claude-conta2 " if papel == "claude2" else ""
    args = f"--append-system-prompt-file {RAIZ}/prompts/executor.md --autocompact 300000 -n {nome}"
    nova = f"{prefixo}claude {args}"
    esperado = f"{limpa}{prefixo}claude --resume {certo} {args} || {nova}" if com_conversa else f"{limpa}{nova}"
    assert (tmp_path / "teclas").read_text().splitlines() == [esperado]


@pytest.mark.parametrize("agente", ["agy", "agy2"])
@pytest.mark.parametrize(("modo", "codigo"), [("agy-dica", 0), ("agy-quebrada", 0), ("agy-permissao", 1)])
def test_dica_do_agy_nao_e_permissao(entrega, agente, modo, codigo):
    tarefas, envia = entrega
    resultado = envia(modo, agente=agente, processo="agy")
    assert resultado.returncode == codigo, resultado.stderr
    assert (tarefas.parent.parent / "teclas").exists() == (codigo == 0)


def test_limites_ilegivel_impede_envio(entrega):
    tarefas, envia = entrega
    (tarefas.parent / "limites.json").write_text("{")
    r = envia("ok")
    assert r.returncode == 2 and b"limites.json" in r.stderr
    assert not (tarefas.parent.parent / "chamadas-tmux").exists()


def test_vigia_e_wait_veem_dono_depois_de_sigkill_no_enter(tmp_path, entrega):
    tarefas, envia = entrega
    assert envia("morto").returncode == -9
    assert not (tarefas / "r1.agente").exists()
    assert (tarefas / "r1.entrega-incerta").read_text().strip() == "codex"

    est = tmp_path / ".config/agentes-hub"
    est.mkdir(parents=True)
    (est / "ultimo-dev").write_text(str(tmp_path))
    (tmp_path / "tmux").write_text('#!/bin/sh\nexit 0\n')
    env = {**os.environ, "HOME": str(tmp_path), "ORQ_SESSION": "teste",
           "ORQ_REVEZAR": "0", "ORQ_DISTRIBUIR": "0", "PATH": f"{tmp_path}:/usr/bin:/bin"}
    for _ in range(2):
        subprocess.run([RAIZ / "bin/agentes-vigia"], cwd=tmp_path, env=env, check=True, timeout=15)
    aviso = tmp_path / ".local/state/agentes-hub/erros.jsonl"
    (tarefas / "r1.resultado.md").write_text("novo")
    assert (tarefas / "r1.resultado-exige-marca").exists()
    (tarefas / "r1.resultado-pronto").touch()
    r = subprocess.run([RAIZ / "bin/orq-wait", "r1", "10"], cwd=tmp_path, env=env,
                       capture_output=True, check=True, timeout=15)
    assert b"r1 (codex)" in r.stdout
    assert len(aviso.read_text().splitlines()) == 1 and "entrega incerta" in aviso.read_text()


def test_status_mostra_entrega_incerta_com_dono_anterior(tmp_path, entrega):
    tarefas, _ = entrega
    (tarefas / "r1.resultado.md").unlink()
    (tarefas / "r1.agente").write_text("codex")
    (tarefas / "r1.entrega-incerta").write_text("agy")
    r = subprocess.run([RAIZ / "bin/orq-status"], cwd=tmp_path, capture_output=True, check=True, text=True)
    assert "r1 agy entrega incerta exemplo" in [" ".join(linha.split()) for linha in r.stdout.splitlines()]
