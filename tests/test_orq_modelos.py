import subprocess
import tomllib

from conftest import RAIZ

LIB = RAIZ / "bin" / "orq-lib.sh"
MAPA = RAIZ / "config" / "modelos.toml"


def lib(cmd, env=None):
    return subprocess.run(["bash", "-c", f'. "{LIB}"; {cmd}'], capture_output=True, text=True, env=env)


def pedido(tmp_path, texto):
    p = tmp_path / "t1.md"
    p.write_text(texto)
    return p


def test_nivel_padrao_medio(tmp_path):
    assert lib(f'orq_nivel "{pedido(tmp_path, "# tarefa\n")}"').stdout.strip() == "medio"


def test_nivel_da_linha(tmp_path):
    assert lib(f'orq_nivel "{pedido(tmp_path, "# t\nnivel: leve\n")}"').stdout.strip() == "leve"


def test_flag_vale_mais_que_linha(tmp_path):
    assert lib(f'orq_nivel "{pedido(tmp_path, "nivel: leve\n")}" pesado').stdout.strip() == "pesado"


def test_nivel_invalido(tmp_path):
    r = lib(f'orq_nivel "{pedido(tmp_path, "nivel: enorme\n")}"')
    assert r.returncode == 2 and "inválido" in r.stderr


def test_mapa_tem_todos_agentes_e_niveis():
    m = tomllib.loads(MAPA.read_text())
    for ag in ("claude", "claude2", "codex", "agy", "agy2"):
        assert "{modelo}" in m[ag]["comando"]
        assert all(m[ag][n] for n in ("leve", "medio", "pesado"))
    assert m["claude2"] == m["claude"]


def test_comando_por_agente():
    esperado = {
        ("claude", "leve"): "haiku\t/model haiku",
        ("codex", "pesado"): "gpt-6.2-astra --reasoning=high\t/model gpt-6.2-astra --reasoning=high",
        ("agy", "leve"): "gemini-4-hydrogen-low\t/model gemini-4-hydrogen-low",
        ("agy2", "pesado"): "claude-opus-5-5-high\t/model claude-opus-5-5-high",
    }
    for (ag, n), linha in esperado.items():
        assert lib(f"orq_modelo {ag} {n}").stdout.rstrip("\n") == linha


def test_mapa_do_usuario_sem_troca(tmp_path):
    f = tmp_path / "m.toml"
    f.write_text('[codex]\ncomando = ""\nleve = "x"\n[claude]\ncomando = "/model {modelo}"\nleve = "y"\n')
    env = {"PATH": "/usr/bin:/bin", "ORQ_MODELOS": str(f)}
    assert lib("orq_modelo codex leve", env).stdout == "x\t\n"
    assert lib("orq_modelo claude leve", env).stdout == "y\t/model y\n"
    assert lib("orq_modelo agy leve", env).stdout == "\t\n"  # agente fora do mapa: sem troca
