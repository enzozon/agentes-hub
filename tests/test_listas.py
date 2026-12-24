"""orq_listas: listas do Enzo na retomada, na conferência da troca e na conferência de publicação."""
import subprocess

import pytest

import orq_listas as listas

from conftest import RAIZ
from test_revezar import _ambiente, _confirma_transcricao, _limpou, _prepara_etapa2, _roda


def _testar(ids=("048", "005", "086", "429", "432", "387"), espera=("047n",), faltam=None, saber="- 003 (22/12): login da Youse.\n"):
    itens = "".join(f"### {i} · Item {i}\n- Situação: para testar · computador\n- Link: https://crm.exemplo/{i}\n\n" for i in ids)
    return ("# Para testar\n"
            f"Última atualização: 23/12 · **Faltam {len(ids) if faltam is None else faltam} para testar** · {len(espera)} esperando data · 0 com erro\n\n"
            "**Os 5 primeiros:** 048, 005, 429, 432, 387.\n\nResponder: `ok 048` tira da lista.\n\n"
            f"## Para testar\n{itens}## Espera uma data\n" + "".join(f"- **{e} · Espera {e}**: coleta.\n" for e in espera)
            + f"\n## Publicado, só para saber (sai com \"ciente\")\n{saber}")


PENDENCIAS = ("# Pendências\n**Total: 2 para decidir agora** · 1 com data\n\n## Decidir agora\n### 080 · Dígito da agência\n- x\n"
              "### 065 · Cancelamento\n- y\n\n## Com data marcada\n### 999 · não entra\n")


def _troca(tmp_path, testar=None, pendencias=None):
    env, home, proj = _ambiente(tmp_path)
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    orq = proj / ".orq"
    for nome, texto in (("testar-crm.md", testar), ("pendencias-enzo.md", pendencias)):
        if texto is not None:
            (orq / nome).write_bytes(texto if isinstance(texto, bytes) else texto.encode())
    _confirma_transcricao(tmp_path, home, st)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    _roda(env)
    assert _limpou(tmp_path) == 1
    return env, proj, orq, (orq / "revezamento-retomada.md").read_text()


def _cmd(env, proj, *args):
    return subprocess.run([str(RAIZ / "bin/orq-revezar"), *args], env=env, cwd=proj, capture_output=True, text=True)


def test_retomada_traz_o_bloco_pronto(tmp_path):
    _, _, orq, texto = _troca(tmp_path, _testar(), PENDENCIAS)
    assert "PRIMEIRA mensagem" in texto and "antes de seguir o trabalho" in texto
    assert "faltam 6" in texto and "1 esperando data" in texto
    for i in ("048", "005", "429", "432", "387"):
        assert f"{i} · Item {i} — https://crm.exemplo/{i}" in texto
    assert "Item 086" not in texto and "`ok 048`" in texto
    assert "Para decidir agora: 2" in texto and "080 · Dígito da agência" in texto and "não entra" not in texto
    assert {f.name.rsplit("-", 3)[0] for f in (orq / "fila-copias").iterdir()} >= {"testar-crm", "pendencias-enzo"}


def test_projeto_sem_listas_nao_muda_nada(tmp_path):
    env, proj, orq, texto = _troca(tmp_path)
    assert "PRIMEIRA mensagem" not in texto and texto.rstrip().endswith("lembretes que faltarem.")
    assert not list((orq / "fila-copias").glob("testar-crm-*"))
    r = _cmd(env, proj, "confere")
    assert r.returncode == 0 and "testar" not in r.stdout
    r = _cmd(env, proj, "publicacao", "HEAD", "HEAD")
    assert r.returncode == 0 and "nada a conferir" in r.stdout


def test_lista_ilegivel_ou_estranha_nao_impede_a_troca(tmp_path):
    env, proj, _, texto = _troca(tmp_path, b"\xff\xfe", "# outra coisa\n")
    assert "não consegui ler .orq/testar-crm.md" in texto and "não consegui ler .orq/pendencias-enzo.md" in texto
    r = _cmd(env, proj, "confere")
    assert r.returncode == 1 and "NÃO BATE: não consegui ler .orq/testar-crm.md" in r.stdout


def test_confere_acusa_item_sumido_e_total_errado(tmp_path):
    env, proj, orq, _ = _troca(tmp_path, _testar(), PENDENCIAS)
    hist = orq / "FILA-historico.md"
    r = _cmd(env, proj, "confere")
    assert r.returncode == 0 and "para testar: 7 antes, 7 agora" in r.stdout
    # 048 sai com registro; 005 sai sem
    (orq / "testar-crm.md").write_text(_testar(ids=("086", "429", "432", "387")))
    hist.write_text("| Data | Nº | Tarefa | Resultado |\n|---|---|---|---|\n| 23/12 | 048 | x | ok dele |\n")
    r = _cmd(env, proj, "confere")
    assert r.returncode == 1 and "item 005 sumiu" in r.stdout and "item 048" not in r.stdout
    (orq / "testar-crm.md").write_text(_testar(faltam=9))
    (orq / "pendencias-enzo.md").write_text(PENDENCIAS.replace("Total: 2", "Total: 3"))
    r = _cmd(env, proj, "confere")
    assert r.returncode == 1 and "diz 9 para testar, contei 6" in r.stdout and "diz 3 para decidir agora, contei 2" in r.stdout


def test_registro_antigo_no_historico_nao_vale(tmp_path):
    env, home, proj = _ambiente(tmp_path)
    (proj / ".orq/FILA-historico.md").write_text("| 22/12 | 048 | Testes | ok dele |\n")
    st, eco = _prepara_etapa2(tmp_path, env, home, proj)
    (proj / ".orq/testar-crm.md").write_text(_testar())
    _confirma_transcricao(tmp_path, home, st)
    (tmp_path / "tela").write_text(f"{eco}\n● {st['codigo']}\n❯ \n")
    _roda(env)
    (proj / ".orq/testar-crm.md").write_text(_testar(ids=("005", "086", "429", "432", "387")))
    assert "item 048 sumiu" in _cmd(env, proj, "confere").stdout


@pytest.mark.parametrize(("historico", "sumiram"), [
    ('- 23/12/2026: "ok 020": prévia aprovada.', {"047n"}),
    ('| 23/12 | - | Testes | "ok todos" |', {"047n"}),
    ('| 23/12 | - | `ok todos` | Testes aprovados |', {"047n"}),
    ('| 23/12 | 020 | Retomada | anotou a fila |', {"020", "047n"}),
    ('| 23/12 | 020, 047n | Retomada | lembrete: responder "ok todos" |', {"020", "047n"}),
    ('| 23/12 | 020 | Testes de outro item | ok 021 |', {"020", "047n"}),
    ('| 23/12 | 020 | Testes | cancelado |\n| 23/12 | 047n | Testes | ciente |', set()),
])
def test_confere_distingue_baixa_de_mencao(tmp_path, historico, sumiram):
    (tmp_path / listas.TESTAR).write_text(_testar(ids=("020",)))
    (tmp_path / "fila-copias").mkdir()
    listas.copia(tmp_path, "2026-12-22", str)
    (tmp_path / listas.TESTAR).write_text(_testar(ids=(), espera=()))
    (tmp_path / listas.HISTORICO).write_text(historico)
    _, faltas = listas.confere(tmp_path, str)
    assert {f.split()[1] for f in faltas} == sumiram


@pytest.mark.parametrize("secao", ["Espera uma data", "Publicado, só para saber"])
def test_confere_le_lista_sem_secao_vazia(tmp_path, secao):
    md = _testar(ids=("020",), espera=(), saber="")
    md = "\n".join(ln for ln in md.splitlines() if not ln.startswith(f"## {secao}"))
    (tmp_path / listas.TESTAR).write_text(md)
    assert "020 · Item 020" in listas.bloco(tmp_path)
    assert listas.confere(tmp_path, str) == ([], [])

    (tmp_path / listas.TESTAR).write_text(md.replace("## Para testar", "## Outra seção"))
    assert "sem a seção Para testar" in listas.confere(tmp_path, str)[1][0]


def test_confere_movido_para_saber_em_grupo(tmp_path):
    (tmp_path / listas.TESTAR).write_text(_testar(ids=("402", "423", "424", "005"), espera=()))
    (tmp_path / "fila-copias").mkdir()
    listas.copia(tmp_path, "2026-12-22", str)
    (tmp_path / listas.TESTAR).write_text(
        _testar(ids=(), espera=(), saber="- **#423, #424 e #402** (23/12): grupo menciona 005 no texto.\n")
    )
    _, faltas = listas.confere(tmp_path, str)
    assert len(faltas) == 1 and "item 005 sumiu" in faltas[0]


def test_publicacao_aponta_o_que_falta_na_lista(tmp_path):
    env, _, proj = _ambiente(tmp_path)
    git = ["git", "-C", str(proj), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "init", "-q"], check=True)
    for assunto in ("chore: início", "feat(a): na lista pela PR (#429)", "fix(b): só no saber (#397)",
                    "feat(c): ligada pela FILA (#475) (#507)", "perf(d): tarefa no assunto t086",
                    "feat(e): só a issue bate (#463) (#484)", "fix(f): esquecida (#999)", "fix(g): PR alheia (#998)", "docs: ignorado (#1000)"):
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", assunto], check=True)
    orq = proj / ".orq"
    (orq / "testar-crm.md").write_text(_testar(saber="- Correções (#397).\n- 463 (23/12): MAPFRE.\n"))
    (orq / "FILA.md").write_text(
        "| 048 | descrição menciona PR #998 | PR #507 mesclada; depende da PR #998 | time | #475 |\n"
    )
    antes = (orq / "testar-crm.md").read_bytes()
    r = _cmd(env, proj, "publicacao", "HEAD~8", "HEAD")
    assert r.returncode == 1 and (orq / "testar-crm.md").read_bytes() == antes
    assert "PR alheia" in r.stdout and "esquecida" in r.stdout and "só a issue bate" in r.stdout and "conferir" in r.stdout
    for s in ("na lista pela PR", "só no saber", "ligada pela FILA", "tarefa no assunto", "ignorado"):
        assert s not in r.stdout
    (orq / "testar-crm.md").write_text(_testar(espera=()).replace("## Espera uma data\n", ""))
    assert _cmd(env, proj, "publicacao", "HEAD", "HEAD").returncode == 0
    r = _cmd(env, proj, "publicacao", "naoexiste", "HEAD")
    assert r.returncode == 1 and "git log" in r.stderr
