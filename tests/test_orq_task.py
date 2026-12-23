import fcntl
import os
import subprocess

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
        "tmux": """case "$1" in
list-panes) echo '%2 codex';;
display-message) echo codex;;
capture-pane) if [ -e digitado ] && [ "$MODO" = ok ]; then echo 'Working (esc to interrupt)'
  elif [ "$MODO" = iniciando ]; then echo iniciando
  elif [ "$MODO" = rascunho ]; then echo '› texto do Enzo'
  elif [ "$MODO" = cursor ] && [ ! -e digitado ]; then printf '› \033[7mA\033[0;2mlguma sugestão\033[0m\n'
  elif [ "$MODO" = cursor ]; then echo 'Working (esc to interrupt)'
  else printf '\033[1m›\033[0m\u00a0\033[2mAlguma sugestão\033[0m\n'; yes '' | head -30; fi;;
send-keys) echo "$*" >> teclas; case "$*" in *'[fim:r1]'*) touch digitado;; esac;;
esac""",
    }.items():
        p = tmp_path / nome
        p.write_text("#!/bin/bash\n" + script)
        p.chmod(0o755)

    def envia(modo):
        env = {**os.environ, "PATH": f"{tmp_path}:/usr/bin:/bin", "MODO": modo,
               "ORQ_VAULTS": str(tmp_path), "ORQ_SESSION": "teste", "HOME": str(tmp_path)}
        return subprocess.run([RAIZ / "bin/orq-task", "codex", "r1", "--manter-contexto"],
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
            (t.parent.parent / "digitado").unlink()
            assert envia("ok").returncode == 0 and not (t / "r1.entrega-incerta").exists()
        else:
            assert (t / "r1.resultado.md").read_text() == "anterior"
            assert not (t / "r1.agente").exists()
            assert not (t.parent.parent / "teclas").exists()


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
