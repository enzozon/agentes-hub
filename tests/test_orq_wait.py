import json
import os
import subprocess

import pytest

import orq_limite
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


def _envio_novo(tarefas):
    (tarefas / "t1.resultado-exige-marca").touch()
    (tarefas / "t1.resultado.md").write_text("pronto, sem marca\n")


def test_resultado_estavel_sem_marca_e_aceito_apos_60s_acordado(tmp_path, monkeypatch):
    agora = [0]
    monkeypatch.setattr(orq_limite.time, "monotonic_ns", lambda: agora[0] * 1_000_000_000)
    _envio_novo(tmp_path)

    def publicado(segundo):
        agora[0] = segundo
        return orq_limite.resultado_publicado(tmp_path, "t1")

    assert not publicado(0) and not publicado(30) and not publicado(59)
    assert publicado(61) and publicado(61)
    (tmp_path / "t1.resultado.md").write_text("mudou de novo\n")
    assert not publicado(62)
    assert not publicado(7200)  # um salto (suspensão) vale no máximo 30 s
    (tmp_path / "t1.resultado-pronto").touch()
    assert publicado(7200)


def test_timeout_avisa_que_ha_resultado_sem_marca(espera):
    tarefas, roda = espera
    _envio_novo(tarefas)
    r = roda("nada", timeout=0)
    assert r.returncode == 124 and "resultado sem a marca" in r.stderr


def test_orq_wait_aceita_resultado_estavel_sem_marca(espera):
    tarefas, roda = espera
    _envio_novo(tarefas)
    st = (tarefas / "t1.resultado.md").stat()
    (tarefas / "t1.resultado-visto").write_text(f"{st.st_ino}:{st.st_size}:{st.st_mtime_ns} 60000 0")
    r = roda("nada")
    assert r.returncode == 0 and r.stdout.endswith("pronto, sem marca\n")


def _relogio_falso(tarefas, passo_ms, fim_em=40):
    """monotonic anda `passo_ms` a cada sleep 5; o resultado aparece na volta `fim_em`."""
    raiz = tarefas.parent.parent
    (raiz / "python3").write_text("""#!/bin/bash
case "$*" in *monotonic_ns*) cat relogio 2>/dev/null || echo 0;; *) exec /usr/bin/python3 "$@";; esac""")
    (raiz / "sleep").write_text(f"""#!/bin/bash
[ "$1" = 5 ] || exit 0
n=$(( $(cat voltas 2>/dev/null || echo 0) + 1 )); echo $n > voltas
echo $(( n * {passo_ms} )) > relogio
if [ $n -ge {fim_em} ]; then printf 'completo\\n' > .orq/tarefas/t1.resultado.md; fi""")
    (tarefas / "t1.agente").write_text("codex")


@pytest.mark.parametrize("limites, codigo", [("", 124), ('{"codex": 1}', 124)])
def test_limites_invalidos_nao_pausam_o_prazo(espera, limites, codigo):
    tarefas, roda = espera
    _relogio_falso(tarefas, 5000)
    (tarefas / "t1.aguardando").write_text("9999999999")
    (tarefas.parent / "limites.json").write_text(limites)
    r = roda("nada", timeout=3)
    assert r.returncode == codigo and "timeout" in r.stderr


def test_espera_valida_pausa_o_prazo(espera):
    tarefas, roda = espera
    _relogio_falso(tarefas, 5000, fim_em=20)
    (tarefas / "t1.aguardando").write_text("9999999999")
    volta = '"2099-01-01T00:00:00+00:00"'
    cotas = ", ".join(f'"{a}": {{"volta": {volta}}}' for a in ("codex", "agy", "agy2", "claude2", "claude"))
    (tarefas.parent / "limites.json").write_text("{" + cotas + "}")
    r = roda("nada", timeout=12)
    assert r.returncode == 0 and r.stdout.endswith("completo\n")


def test_salto_do_monotonico_soma_no_maximo_10s(espera):
    tarefas, roda = espera
    _relogio_falso(tarefas, 3_600_000, fim_em=2)  # a suspensão do Windows aparecendo no monotônico do WSL
    r = roda("nada", timeout=25)
    assert r.returncode == 0 and r.stdout.endswith("completo\n")
