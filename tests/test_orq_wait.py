import json
import os
import subprocess

import pytest

from conftest import RAIZ


@pytest.fixture
def espera(tmp_path):
    subprocess.run(["git", "init", "-q", tmp_path], check=True)
    tarefas = tmp_path / ".orq/tarefas"
    tarefas.mkdir(parents=True)
    for nome, script in {
        "date": 'if [ -e acordado ]; then echo 999999; else echo 1; fi',
        "python3": """case "$*" in
          *monotonic_ns*) if [ -e acordado ]; then echo 5000; else echo 0; fi;;
          *) exec /usr/bin/python3 "$@";;
        esac""",
        "sleep": """case "$MODO:$1" in
          parcial:2) if [ ! -e acordado ]; then printf 'ainda parcial\n' > .orq/tarefas/t1.resultado.md; fi;;
          relogio:5) if [ ! -e acordado ]; then touch acordado; exit 0; fi; printf 'completo\n' > .orq/tarefas/t1.resultado.md;;
          marcado:5)
            printf 'completo\n' > .orq/tarefas/t1.resultado.md
            touch .orq/tarefas/t1.resultado-pronto;;
          parcial:5) touch acordado; printf 'completo\n' > .orq/tarefas/t1.resultado.md;;
        esac""",
    }.items():
        p = tmp_path / nome
        p.write_text("#!/bin/bash\n" + script)
        p.chmod(0o755)

    def roda(modo, timeout=20):
        env = {**os.environ, "HOME": str(tmp_path), "ORQ_VAULTS": str(tmp_path),
               "PATH": f"{tmp_path}:/usr/bin:/bin", "MODO": modo}
        return subprocess.run([RAIZ / "bin/orq-wait", "t1", str(timeout)], cwd=tmp_path,
                              env=env, capture_output=True, text=True, timeout=15)

    return tarefas, roda


def test_resultado_modificado_durante_conferencia(espera):
    tarefas, roda = espera
    (tarefas / "t1.resultado.md").write_text("parcial")
    r = roda("parcial")
    assert r.returncode == 0 and r.stdout.endswith("completo\n")


def test_cancelamento_nao_vira_timeout(espera):
    tarefas, roda = espera
    (tarefas / "t1.cancelada").touch()
    r = roda("cancelada", timeout=0)
    assert r.returncode == 130 and "cancelada" in r.stderr
    assert not (tarefas.parent / "eventos.jsonl").exists()


def test_salto_do_relogio_nao_vence_tempo_acordado(espera):
    tarefas, roda = espera
    r = roda("relogio")
    assert r.returncode == 0 and r.stdout.endswith("completo\n")
    eventos = [json.loads(linha) for linha in (tarefas.parent / "eventos.jsonl").read_text().splitlines()]
    assert [e["tipo"] for e in eventos] == ["resultado"]


def test_resultado_de_envio_novo_aguarda_marca_de_publicacao(espera):
    tarefas, roda = espera
    (tarefas / "t1.resultado-exige-marca").touch()
    (tarefas / "t1.resultado.md").write_text("parcial estável")
    r = roda("marcado")
    assert r.returncode == 0 and r.stdout.endswith("completo\n")
