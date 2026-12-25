"""Fila de prontas: cabeçalho, escolha (função pura) e distribuição pelo vigia."""
import fcntl
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import orq_fila
import pytest
from conftest import RAIZ, agents_dash
from orq_fila import Envio, Estado, abertas, distribuir, escolher, impedimento, ler_prontas
from orq_limite import ler_pedido

AGORA = datetime(2026, 12, 23, 16, 0).astimezone()


def texto(titulo="x", **campos):
    campos = {"pronta": "sim", "agentes": "codex", "critica": "nao", "commit": "sim", "frente": "f"} | campos
    return f"# {titulo}\n" + "".join(f"{k}: {v}\n" for k, v in campos.items() if v is not None) + "\nCorpo.\n"


def ped(ide, **campos):
    return ler_pedido(ide, texto(**({"frente": ide} | campos)))


def est(**campos):
    return Estado(AGORA, **campos)


def em(minutos):
    return AGORA + timedelta(minutes=minutos)


def destino(prontas, estado):
    e = escolher(prontas, estado)
    return e and (e.id, e.agente)


# ---------------------------------------------------------------- cabeçalho
def test_cabecalho_completo():
    p = ler_pedido("t1", texto(agentes="codex, claude2", **{"crítica": "não"}, critica=None, frente="Agentes", depende="t083, T9", autor="agy"))
    assert p.erros == [] and p.pronta and p.agentes == ("codex", "claude2") and p.critica is False and p.commit is True
    assert p.frente == "agentes" and p.depende == ("t083", "T9") and p.autor == {"agy"}


@pytest.mark.parametrize("conteudo", [
    "# x\n\nTexto comum.\n", "# x\nnivel: pesado\nClone: /tmp/x\n", texto(pronta=None), texto(pronta="nao"),
    "# x\nagentes: codex\n\npronta: sim\n",  # fora do cabeçalho
])
def test_sem_a_marca_nunca_e_distribuida(conteudo):
    p = ler_pedido("t1", conteudo)
    assert not p.pronta and escolher([p], est()) is None


@pytest.mark.parametrize(("campos", "erro"), [
    ({"agentes": None}, "agentes"), ({"agentes": "codex, gpt"}, "agentes"), ({"agentes": "codex, codex"}, "agentes"),
    ({"critica": None}, "critica"), ({"commit": "talvez"}, "commit"), ({"frente": None}, "frente"),
    ({"dependem": "t9"}, "desconhecida"), ({"depende": "../x"}, "depende"), ({"nivel": "alto"}, "nível"),
    ({"autor": "fulano"}, "autor"), ({"titulo": "Revisão da 083"}, "autor"),
    ({"agentes": "agy2", "critica": "sim"}, "nenhum agente"), ({"agentes": "codex, claude2", "autor": "codex, claude2"}, "nenhum agente"),
])
def test_cabecalho_errado_segura_a_tarefa(campos, erro):
    p = ler_pedido("t1", texto(**campos))
    assert any(erro in e for e in p.erros) and escolher([p], est()) is None and "cabeçalho" in impedimento(p, est())


@pytest.mark.parametrize(("linha", "nivel"), [
    ("nivel: pesado", "pesado"), ("Nível: Pesado", "pesado"), ("nivel: médio", "medio"), ("nivel : leve", "leve"), ("", "medio"),
    ("nivel: pesado (dados)", None), ("nivel:", None), ("Nível: alto", None), ("nivel: medio\nnivel: leve", "medio"),
])
def test_nivel_e_lido_igual_na_fila_e_no_orq_task_e_nunca_vira_medio_calado(tmp_path, linha, nivel):
    pedido = tmp_path / "t.md"
    pedido.write_text(texto() + linha + "\n")  # fora do cabeçalho também vale
    p = ler_pedido("t", pedido.read_text())
    r = subprocess.run(["bash", "-c", f'. "{RAIZ}/bin/orq-lib.sh"; orq_nivel "{pedido}"'], capture_output=True, text=True)
    if nivel:
        assert p.erros == [] and p.nivel == nivel == r.stdout.strip()
    else:
        assert any("nível inválido" in e for e in p.erros) and r.returncode == 2 and "nível inválido" in r.stderr and not r.stdout


# ---------------------------------------------------------------- escolha
def test_preferido_livre_recebe_e_reservas_padrao():
    assert escolher([ped("a")], est()) == Envio("a", "codex", "codex", "preferido livre")
    for dono, ordem in (("codex", ["claude2", "claude"]), ("claude", ["claude2", "codex"]), ("claude2", ["claude", "codex"])):
        assert ped("a", agentes=dono).candidatos() == [dono, *ordem]
    assert ped("a", agentes="agy").candidatos() == ["agy"]


def test_dono_sem_cota_vai_a_primeira_reserva_livre():
    sem = {"codex": em(60)}
    assert escolher([ped("a")], est(voltas=sem)) == Envio("a", "claude2", "codex", f"codex sem cota até {em(60):%H:%M}")
    assert destino([ped("a")], est(voltas=sem, ocupados={"claude2"})) == ("a", "claude")
    assert destino([ped("a", agentes="codex, agy, claude")], est(voltas=sem)) == ("a", "agy")
    assert destino([ped("a")], est(uso={"codex": (100, em(60))})) == ("a", "claude2")  # visto só pela janela de 5 h


@pytest.mark.parametrize(("minutos", "esperado"), [(15, None), (16, ("a", "claude2")), (-1, ("a", "codex"))])
def test_cota_que_volta_em_ate_15_minutos_espera(minutos, esperado):
    assert destino([ped("a")], est(voltas={"codex": em(minutos)})) == esperado


def test_dono_ocupado_a_reserva_pega_so_sem_tarefa_propria():
    ocupado = est(ocupados={"codex"})
    assert escolher([ped("a")], ocupado) == Envio("a", "claude2", "codex", "codex ocupado")
    assert destino([ped("a"), ped("b", agentes="claude2")], ocupado) == ("b", "claude2")
    # a tarefa própria do claude2 não pode sair agora: ele ajuda o codex
    assert destino([ped("a"), ped("b", agentes="claude2", depende="z")], ocupado) == ("a", "claude2")
    assert destino([ped("a")], est(fora={"codex"})) == ("a", "claude2")


def test_agy2_so_recebe_sem_commit():
    livres = est(ocupados={"codex"})
    assert escolher([ped("a", agentes="codex, agy2", commit="sim")], livres) is None
    assert destino([ped("a", agentes="codex, agy2", commit="nao")], livres) == ("a", "agy2")


def test_critica_nao_vai_ao_agy_nem_ao_agy2_e_exige_pesado():
    p = ped("a", agentes="agy2, agy, claude2", critica="sim", commit="nao", nivel="leve")
    assert p.nivel == "pesado" and destino([p], est()) == ("a", "claude2")
    assert escolher([p], est(ocupados={"claude2"})) is None


@pytest.mark.parametrize("nivel", ["leve", "medio", "pesado"])
def test_codex_e_claude2_recebem_qualquer_nivel_ate_100(nivel):
    for ag in ("codex", "claude2"):
        p = ped("a", agentes=ag, nivel=nivel)
        assert destino([p], est(uso={ag: (99, em(60))})) == ("a", ag)
        assert destino([p], est(uso={ag: (100, em(60))})) != ("a", ag)


@pytest.mark.parametrize(("uso", "esperado"), [
    ({"claude2": (60, em(60)), "claude": (10, em(200))}, "claude"),  # mais cota sobrando
    ({"claude2": (40, em(200)), "claude": (20, em(60))}, "claude"),  # sobra 60 nos dois (claude para em 80): zera antes
    ({"claude2": (40, em(60)), "claude": (20, em(200))}, "claude2"),
    ({"claude2": (0, em(-1)), "claude": (0, em(60)) }, "claude2"),  # sobra 100 contra 80
    ({"claude": (50, em(60))}, "claude"),  # sem leitura fica depois de quem tem
    ({}, "claude2"),  # sem leitura nenhuma: ordem da lista
])
def test_entre_as_reservas_vai_quem_tem_mais_cota_sobrando(uso, esperado):
    assert destino([ped("a")], est(uso=uso, ocupados={"codex"})) == ("a", esperado)
    assert destino([ped("a")], est(uso=uso, voltas={"codex": em(60)})) == ("a", esperado)
    assert destino([ped("a")], est(uso=uso)) == ("a", "codex")  # preferido livre e com cota continua na frente


def test_janela_ja_vencida_nao_conta_como_perto_de_zerar():
    uso = {"claude2": (0, em(-1)), "codex": (0, em(60))}
    assert destino([ped("a", agentes="agy, claude2, codex")], est(uso=uso, ocupados={"agy"})) == ("a", "codex")


def test_revisao_nunca_vai_ao_autor():
    p = ped("a", titulo="Revisão da 083", autor="codex")
    assert destino([p], est()) == ("a", "claude2") and destino([p], est(ocupados={"claude2"})) == ("a", "claude")
    assert escolher([p], est(ocupados={"claude2", "claude"})) is None
    pelo_arquivo = ler_pedido("t1-rev", texto(), "codex")  # <id>.autor, o que o repasse já usa
    assert pelo_arquivo.erros == [] and destino([pelo_arquivo], est()) == ("t1-rev", "claude2")


def test_uma_tarefa_por_frente():
    duas = [ped("a", frente="Banco"), ped("b", frente="banco", agentes="claude2")]
    assert escolher(duas, est(frentes={"banco"})) is None
    assert destino([*duas, ped("c")], est(frentes={"banco"})) == ("c", "codex")


def test_depende_so_libera_com_a_marca_de_mesclada():
    p = ped("a", depende="t1, t2")
    assert escolher([p], est(mescladas={"t1"})) is None and "t2" in impedimento(p, est(mescladas={"t1"}))
    assert destino([p], est(mescladas={"t1", "t2"})) == ("a", "codex")


@pytest.mark.parametrize(("uso", "esperado"), [(79, "claude"), (80, "claude2"), (100, "claude2")])
def test_conta_1_em_80_por_cento_guarda_cota_para_o_orquestrador(uso, esperado):
    p = ped("a", agentes="claude", nivel="leve")
    assert destino([p], est(uso={"claude": (uso, em(60))})) == ("a", esperado)


def test_limite_de_executores_e_memoria():
    p = ped("a", agentes="agy")
    assert escolher([p], est(ocupados={"codex", "claude", "claude2", "agy2"})) is None
    assert destino([p], est(ocupados={"codex", "claude", "claude2"})) == ("a", "agy")
    assert escolher([p], est(mem_gb=1.49)) is None and destino([p], est(mem_gb=1.5)) == ("a", "agy")


def test_conta_1_esgotada_codex_e_claude2_continuam():
    fila = [ped("a", agentes="claude"), ped("b", agentes="claude"), ped("c", agentes="claude")]
    sem = {"voltas": {"claude": em(120)}}
    assert destino(fila, est(**sem)) == ("a", "claude2")
    assert destino(fila[1:], est(ocupados={"claude2"}, **sem)) == ("b", "codex")
    assert escolher(fila[2:], est(ocupados={"claude2", "codex"}, **sem)) is None


# ---------------------------------------------------------------- rodada
@pytest.fixture
def orq(tmp_path):
    (tmp_path / ".orq/tarefas").mkdir(parents=True)
    return tmp_path / ".orq"


def poe(orq, ide, idade=0, **campos):
    f = orq / "tarefas" / f"{ide}.md"
    f.write_text(texto(**({"frente": ide} | campos)), encoding="utf-8")
    os.utime(f, (1_800_000_000 - idade,) * 2)


def eventos(orq):
    f = orq / "eventos.jsonl"
    return [json.loads(ln) for ln in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


class Entregador:
    """O que o orq-task faz: 0 grava o dono; `recusas` = código por agente; `incertos` = sem confirmação."""
    def __init__(self, orq, recusas=None, incertos=()):
        self.t, self.recusas, self.incertos, self.tentativas = orq / "tarefas", recusas or {}, incertos, []

    def __call__(self, e, fds):
        self.tentativas.append((e.id, e.agente))
        if cod := self.recusas.get(e.agente):
            return cod
        (self.t / f"{e.id}.agente").write_text(e.agente)
        if e.agente in self.incertos:
            (self.t / f"{e.id}.entrega-incerta").write_text(e.agente)
            return 1
        return 0


def roda(orq, entregador, avisos=None, telegramas=None, agora=AGORA, **estado):
    avisar, telegram = ([] if x is None else x for x in (avisos, telegramas))
    return [(e.id, e.agente) for e in distribuir(orq, Estado(agora, **estado), entregador, avisar.append, telegram.append)]


def test_rodada_envia_uma_por_agente_na_ordem_do_pedido(orq):
    poe(orq, "nova", idade=1)
    poe(orq, "antiga", idade=9)
    poe(orq, "outra", agentes="claude2")
    poe(orq, "solta", pronta=None)
    assert roda(orq, Entregador(orq)) == [("antiga", "codex"), ("outra", "claude2"), ("nova", "claude")]
    ev = eventos(orq)[0]
    assert (ev["de"], ev["para"], ev["tipo"]) == ("vigia", "codex", "distribuicao")
    assert "antiga: codex → codex · preferido livre" == ev["resumo"]
    assert roda(orq, Entregador(orq)) == []


def test_codex_sem_cota_com_tarefa_nunca_enviada(orq):
    poe(orq, "a")
    assert roda(orq, Entregador(orq), voltas={"codex": em(90)}) == [("a", "claude2")]
    assert eventos(orq)[-1]["resumo"] == f"a: codex → claude2 · codex sem cota até {em(90):%H:%M}"


def test_cota_de_volta_pega_a_proxima_e_nao_toma_a_repassada(orq):
    poe(orq, "a", idade=5)
    assert roda(orq, Entregador(orq), voltas={"codex": em(90)}) == [("a", "claude2")]
    poe(orq, "b")
    assert roda(orq, Entregador(orq)) == [("b", "codex")] and abertas(orq / "tarefas") == {"a": "claude2", "b": "codex"}


def test_painel_que_recusa_passa_a_vez_a_reserva(orq):
    poe(orq, "a")
    ent = Entregador(orq, recusas={"codex": 1, "claude2": 3})
    assert roda(orq, ent) == [("a", "claude")] and ent.tentativas == [("a", "codex"), ("a", "claude2"), ("a", "claude")]


def test_envio_sem_confirmacao_nunca_vai_a_outro(orq):
    poe(orq, "a")
    avisos, ent = [], Entregador(orq, incertos={"codex"})
    assert roda(orq, ent, avisos) == [("a", "codex")] and len(avisos) == 1
    assert "sem confirmação" in eventos(orq)[-1]["resumo"]
    (orq / "tarefas/a.agente").unlink()  # só a marca de dúvida basta para segurar
    assert roda(orq, ent, avisos, voltas={"codex": em(90)}) == [] and ent.tentativas == [("a", "codex")]
    assert abertas(orq / "tarefas") == {"a": "codex"} and ler_prontas(orq / "tarefas") == []


def test_frente_vale_para_tarefa_enviada_a_mao(orq):
    (orq / "tarefas/m.md").write_text("# manual\nfrente: banco\n")
    (orq / "tarefas/m.agente").write_text("agy")
    poe(orq, "a", frente="Banco")
    assert roda(orq, Entregador(orq)) == []
    (orq / "tarefas/m.resultado.md").write_text("pronto")
    assert roda(orq, Entregador(orq)) == [("a", "codex")]


def test_envio_manual_em_curso_ocupa_a_frente_e_a_vaga(orq):
    t = orq / "tarefas"
    (t / "m.md").write_text("# manual\nfrente: banco\n")
    (t / "m.resultado.md").write_text("anterior")  # reenvio: o resultado velho só sai depois da entrega
    for ide in ("x", "y"):
        (t / f"{ide}.agente").write_text({"x": "agy", "y": "agy2"}[ide])
    (t / "velha.envio.lock").touch()  # trava solta não conta
    poe(orq, "a", idade=2, frente="banco")
    poe(orq, "b", agentes="codex, claude2")
    ent = Entregador(orq)
    with (t / "m.envio.lock").open("a") as tarefa, (t / ".claude.painel.lock").open("a") as painel:
        fcntl.flock(tarefa, fcntl.LOCK_EX)
        fcntl.flock(painel, fcntl.LOCK_EX)
        assert roda(orq, ent) == [("b", "codex")]  # `a` espera a frente; b é o quarto executor
        poe(orq, "c", agentes="claude2")
        assert roda(orq, ent) == []
        assert ent.tentativas == [("b", "codex")]
    (t / "b.resultado.md").write_text("pronto")
    assert roda(orq, ent) == [("a", "codex"), ("c", "claude2")]


def test_entrega_nao_libera_dependencia_so_a_mesclagem(orq):
    poe(orq, "a")
    poe(orq, "b", agentes="claude2", depende="a")
    ent = Entregador(orq)
    assert roda(orq, ent) == [("a", "codex")]
    (orq / "tarefas/a.resultado.md").write_text("entregue")
    assert roda(orq, ent) == []
    (orq / "tarefas/a.mesclada").touch()
    assert roda(orq, ent) == [("b", "claude2")]


def test_dois_vigias_ao_mesmo_tempo_no_mesmo_processo(orq):
    poe(orq, "a")
    ent = Entregador(orq)
    with ThreadPoolExecutor(4) as pool:
        feitos = [x for r in pool.map(lambda _: roda(orq, ent), range(4)) for x in r]
    assert feitos == [("a", "codex")] == ent.tentativas


# ---------------------------------------------------------------- com o orq-task de verdade e tmux falso
@pytest.fixture
def ambiente(tmp_path, orq):
    subprocess.run(["git", "init", "-q", tmp_path], check=True)
    falso = tmp_path / "falso"
    falso.mkdir()
    for nome, script in {
        "sleep": "exec /usr/bin/sleep 0.02",
        "systemctl": f'echo "$*" >> {tmp_path}/systemctl',
        "tmux": f"""cd {tmp_path}
case "$1" in list-panes) printf '%%1 claude\n%%2 codex\n%%3 agy\n%%4 agy2\n%%5 claude2\n'; exit;; has-session) exit 0;; esac
p=$(grep -oE '%[1-5]' <<<"$*" | head -1); p=${{p#%}}
case "$1" in
display-message) case "$*" in *pane_pid*) echo 999999999;; *) set -- x claude codex agy agy claude; shift "$p"; echo "$1";; esac;;
capture-pane) if [ -e "digitado$p" ]; then echo 'Working (esc to interrupt) (esc to cancel)'; elif [ -e "tela$p" ]; then cat "tela$p"; else set -- x '❯' '›' '>' '>' '❯'; shift "$p"; echo "$1 "; fi;;
send-keys) case "$*" in *'[fim:'*) echo "$p $*" >> envios; [ -n "${{MUDO:-}}" ] || touch "digitado$p";; esac;;
esac""",
    }.items():
        (falso / nome).write_text("#!/bin/bash\n" + script)
        (falso / nome).chmod(0o755)
    env = {"PATH": f"{falso}:/usr/bin:/bin", "HOME": str(tmp_path), "ORQ_VAULTS": str(tmp_path), "ORQ_DEVVAULT": "", "ORQ_SESSION": "teste",
           "ORQ_REVEZAR": "0", "ORQ_DISTRIBUIR": "1", "ORQ_MEM_MIN_GB": "0"}
    (tmp_path / ".config/agentes-hub").mkdir(parents=True)
    (tmp_path / ".config/agentes-hub/ultimo-dev").write_text(str(tmp_path))

    def chama(*cmd, **mais):
        return subprocess.run([RAIZ / "bin" / cmd[0], *cmd[1:]], cwd=tmp_path, env=env | mais, capture_output=True, text=True)

    def envios():
        f = tmp_path / "envios"
        return f.read_text().splitlines() if f.exists() else []
    return chama, envios


def test_vigia_distribui_pelo_orq_task_so_quando_ligado(orq, ambiente):
    chama, envios = ambiente
    poe(orq, "a", critica="sim", nivel="leve")
    (orq / "limites.json").write_text(json.dumps({"codex": {"volta": (datetime.now().astimezone() + timedelta(hours=2)).isoformat()}}))
    for desligado in ("0", ""):
        assert chama("agentes-vigia", ORQ_DISTRIBUIR=desligado).returncode == 0 and envios() == []
    assert chama("agentes-vigia").returncode == 0
    assert len(envios()) == 1 and envios()[0].startswith("5 ")
    assert (orq / "tarefas/a.agente").read_text().strip() == "claude2" and (orq / "tarefas/a.vigia").exists()
    evs = eventos(orq)
    assert {e["de"] for e in evs} == {"vigia"} and [e["tipo"] for e in evs] == ["modelo", "envio", "distribuicao"]
    assert "nível pesado" in evs[0]["resumo"]


def test_dois_vigias_em_processos_separados_sem_envio_duplo(orq, ambiente):
    chama, envios = ambiente
    poe(orq, "a")
    poe(orq, "b", agentes="agy")
    with ThreadPoolExecutor(3) as pool:
        assert all(r.returncode == 0 for r in pool.map(lambda _: chama("agentes-vigia"), range(3)))
    assert sorted(ln[0] for ln in envios()) == ["2", "3"]


def test_orquestrador_nao_reenvia_a_outro_o_que_o_vigia_enviou(orq, ambiente):
    chama, envios = ambiente
    poe(orq, "a")
    chama("agentes-vigia")
    r = chama("orq-task", "claude2", "a")
    assert r.returncode == 1 and "o vigia já enviou a ao codex" in r.stderr and len(envios()) == 1
    (orq / "tarefas/a.vigia").unlink()  # troca pedida de propósito
    assert chama("orq-task", "claude2", "a").returncode == 0 and len(envios()) == 2


def test_mostra_explica_a_espera_sem_enviar(orq, ambiente):
    chama, envios = ambiente
    poe(orq, "a", idade=3)
    poe(orq, "b", idade=2, depende="z")
    poe(orq, "c", idade=1, critica=None)
    saida = chama("orq_fila.py", "mostra").stdout.splitlines()
    assert saida[0] == "a: próxima, codex (preferido livre)" and saida[1] == "b: espera a mesclagem de z"
    assert "critica" in saida[2] and envios() == []


# ---------------------------------------------------------------- avisos e painel
def test_todos_parados_avisa_uma_vez_por_telegram(orq):
    poe(orq, "a", depende="z")
    (orq / "tarefas/z.md").write_text("# z\n")
    tg, ent = [], Entregador(orq)
    for minuto in range(6):
        roda(orq, ent, telegramas=tg, agora=em(minuto))
    assert tg == ["todos os agentes parados com 1 tarefa(s) na fila: a (espera a mesclagem de z)"]
    assert [e["tipo"] for e in eventos(orq)] == ["aviso"]
    # alguém trabalhando zera a conta; agente sem cota com tarefa aberta também é agente parado
    (orq / "tarefas/m.agente").write_text("agy")
    roda(orq, ent, telegramas=tg, agora=em(7))
    for minuto in (8, 9, 10, 11):
        roda(orq, ent, telegramas=tg, agora=em(minuto), voltas={"agy": em(90)})
    assert len(tg) == 2


def test_distribuicao_normal_nao_manda_telegram(orq):
    poe(orq, "a")
    tg = []
    assert roda(orq, Entregador(orq), telegramas=tg, voltas={"codex": em(90)}) == [("a", "claude2")] and tg == []


def test_cabecalho_errado_avisa_uma_vez(orq):
    poe(orq, "a", critica=None)
    avisos = []
    for _ in range(3):
        assert roda(orq, Entregador(orq), avisos) == []
    assert len(avisos) == 1 and "critica" in avisos[0] and len(eventos(orq)) == 1


def test_dependencia_errada_ou_cancelada_avisa_uma_vez_sem_cancelar(orq):
    poe(orq, "a", depende="t99, velha, boa")
    for ide in ("velha", "boa"):
        (orq / "tarefas" / f"{ide}.md").write_text("# x\n")
    (orq / "tarefas/velha.cancelada").touch()
    avisos, ent = [], Entregador(orq)
    for _ in range(3):
        assert roda(orq, ent, avisos) == []
    assert len(avisos) == 1 == len(eventos(orq)) and "t99 (não existe), velha (cancelada)" in avisos[0] and "boa" not in avisos[0]
    assert not (orq / "tarefas/a.cancelada").exists()
    for ide in ("t99", "velha", "boa"):
        (orq / "tarefas" / f"{ide}.mesclada").touch()
    assert roda(orq, ent, avisos) == [("a", "codex")] and len(avisos) == 1


def test_notificar_escapa_aspas_curvas_para_o_powershell(tmp_path):
    falso = tmp_path / "powershell.exe"
    falso.write_text(f'#!/bin/bash\nprintf %s "$3" > {tmp_path}/ps\n')
    falso.chmod(0o755)
    subprocess.run([RAIZ / "bin/notificar", "x", "a ‘b’ ‚c‛ 'd' “e” é"], cwd=tmp_path, check=True,
                   env={"PATH": f"{tmp_path}:/usr/bin:/bin", "LC_ALL": "C"})
    assert "<text>a ‘‘b’’ ‚‚c‛‛ ''d'' “e” é</text>" in (tmp_path / "ps").read_text()


def test_painel_mostra_a_distribuicao(orq):
    agora = datetime.now().astimezone()
    assert "desligada" in agents_dash.linha_distribuicao(orq, agora.timestamp()).plain
    poe(orq, "a")
    poe(orq, "b", depende="a")
    roda(orq, Entregador(orq), agora=agora, voltas={"codex": agora + timedelta(hours=1)})
    linha = agents_dash.linha_distribuicao(orq, agora.timestamp()).plain
    assert "ligada" in linha and "a: codex → claude2 · codex sem cota até" in linha and "na fila b: espera a mesclagem de a" in linha
    assert "desligada" in agents_dash.linha_distribuicao(orq, agora.timestamp() + 400).plain


LIMITE = "■ You've hit your usage limit. Try again at 2:06 PM.\n\n› \n"


@pytest.mark.parametrize("comando", [("agentes-vigia",), ("orq-wait", "a", "3")])
def test_dono_trabalhando_de_novo_nao_perde_a_tarefa(orq, ambiente, tmp_path, comando):
    chama, envios = ambiente
    poe(orq, "a")
    (orq / "tarefas/a.agente").write_text("codex")
    (orq / "tarefas/a.aguardando").write_text("9999999999")
    (orq / "limites.json").write_text(json.dumps({"codex": {"volta": (datetime.now().astimezone() + timedelta(hours=1)).isoformat()}}))
    (tmp_path / "tela2").write_text("API Error: 429 Too Many Requests\n• Working (3s • esc to interrupt)\n› \n")
    chama(*comando, ORQ_DISTRIBUIR="0")  # o orq-wait repassa na 6ª volta (o sleep é falso)
    assert envios() == [] and not (orq / "tarefas/a.aguardando").exists()
    assert (orq / "tarefas/a.agente").read_text() == "codex" and json.loads((orq / "limites.json").read_text()) == {}


def test_vigia_nao_le_limite_no_painel_de_quem_trabalha(orq, ambiente, tmp_path):
    chama, envios = ambiente
    poe(orq, "a")
    (orq / "tarefas/a.agente").write_text("codex")
    (orq / "tarefas/a.inicio").touch()
    os.utime(orq / "tarefas/a.inicio", (1, 1))
    (tmp_path / "tela2").write_text("API Error: 429 Too Many Requests\n" + "linha\n" * 5 + "• Working (3s • esc to interrupt)\n› \n")
    chama("agentes-vigia", ORQ_DISTRIBUIR="0")
    assert envios() == [] and eventos(orq) == [] and not (orq / "limites.json").exists()


def test_repasse_pelo_vigia_manda_telegram(orq, ambiente, tmp_path):
    chama, envios = ambiente
    poe(orq, "a")
    (tmp_path / "tela2").write_text(LIMITE)
    (orq / "tarefas/a.agente").write_text("codex")
    (orq / "tarefas/a.aguardando").write_text("9999999999")
    (orq / "limites.json").write_text(json.dumps({"codex": {"volta": (datetime.now().astimezone() + timedelta(hours=2)).isoformat()}}))
    assert chama("agentes-vigia", ORQ_DISTRIBUIR="0").returncode == 0  # espera marcada para muito depois: não segura
    assert [ln[0] for ln in envios()] == ["5"] and (orq / "tarefas/a.repasses").read_text() == "1"
    fila = list((tmp_path / ".cache/orq-revezar/telegram").glob("*.txt"))
    assert [f.read_text().strip() for f in fila] == ["Orquestrador: a: codex sem cota → claude2"]


def test_parada_no_limite_acorda_o_orq_wait_e_o_reenvio_zera_a_conta(orq, ambiente):
    chama, envios = ambiente
    poe(orq, "a")
    marcas = [orq / "tarefas" / f"a.{ext}" for ext in ("repasse-limite", "repasses", "aguardando", "vigia")]
    for m in marcas:
        m.write_text("2")
    (orq / "tarefas/a.agente").write_text("codex")
    r = chama("orq-wait", "a", "60")
    assert r.returncode == 125 and "Pare o codex" in r.stderr
    assert chama("agentes-vigia").returncode == 0 and envios() == []  # o vigia também não insiste
    # a marca do vigia não barra a troca: quem decide depois do limite é o orquestrador
    assert chama("orq-task", "claude2", "a").returncode == 0 and [ln[0] for ln in envios()] == ["5"]
    assert not any(m.exists() for m in marcas)


@pytest.mark.parametrize("conteudo", ["", "x"])
def test_contador_de_repasses_estragado_para_e_avisa(orq, ambiente, tmp_path, conteudo):
    chama, envios = ambiente
    poe(orq, "a")
    (tmp_path / "tela2").write_text(LIMITE)
    (orq / "tarefas/a.agente").write_text("codex")
    (orq / "tarefas/a.aguardando").write_text("9999999999")
    (orq / "tarefas/a.repasses").write_text(conteudo)
    (orq / "limites.json").write_text(json.dumps({"codex": {"volta": (datetime.now().astimezone() + timedelta(hours=2)).isoformat()}}))
    for _ in range(2):
        chama("agentes-vigia", ORQ_DISTRIBUIR="0")
    assert envios() == [] and (orq / "tarefas/a.repasse-limite").exists()
    avisos = [e["resumo"] for e in eventos(orq) if e["tipo"] == "fallback"]
    assert len(avisos) == 1 and "contador" in avisos[0] and "pare o codex" in avisos[0]


def test_repasse_que_quebra_vira_erro_registrado_uma_vez(orq, ambiente, tmp_path):
    chama, envios = ambiente
    poe(orq, "a")
    (orq / "tarefas/a.agente").write_text("codex")
    (orq / "tarefas/a.aguardando").write_text("9999999999")
    (orq / "tarefas/a.envio.lock").mkdir()  # qualquer falha inesperada do repassa
    for _ in range(2):
        chama("agentes-vigia", ORQ_DISTRIBUIR="0")
    erros = (tmp_path / ".local/state/agentes-hub/erros.jsonl").read_text().splitlines()
    assert len(erros) == 1 and "repasse de a" in erros[0] and envios() == []


def test_fila_prioriza_marca_de_entrega_incerta_sobre_dono_anterior(tmp_path):
    (tmp_path / "r1.agente").write_text("codex")
    (tmp_path / "r1.entrega-incerta").write_text("agy")
    assert abertas(tmp_path) == {"r1": "agy"}


def test_fila_conserva_dono_ate_publicacao_do_resultado(tmp_path):
    (tmp_path / "r1.agente").write_text("codex")
    (tmp_path / "r1.resultado-exige-marca").touch()
    (tmp_path / "r1.resultado.md").write_text("parcial")
    assert abertas(tmp_path) == {"r1": "codex"}
    (tmp_path / "r1.resultado-pronto").touch()
    assert abertas(tmp_path) == {}


# ---------------------------------------------------------------- reserva vazia
def reservas(orq, agora=AGORA, **estado):
    """Uma rodada com o claude2 de painel pronto e cota lida; devolve os avisos."""
    avisos, tg = [], []
    campos = {"paineis": {"claude2"}, "uso": {"claude2": (10, em(120))}} | estado
    roda(orq, Entregador(orq), avisos, tg, agora, **campos)
    assert tg == []
    return [a for a in avisos if a.startswith("reserva")]


VAZIA = ["reserva vazia: claude2 livre, com cota e sem tarefa pronta"]


def test_reserva_vazia_avisa_uma_vez_e_de_novo_depois_de_receber(orq):
    assert reservas(orq) == VAZIA and reservas(orq) == []  # o estado vem do disco: vale após reiniciar
    assert [(e["tipo"], e["para"], e["resumo"]) for e in eventos(orq)] == [("reserva", "orquestrador", VAZIA[0])]
    assert reservas(orq, uso={}) == [] and reservas(orq) == []  # leitura que some não rearma
    poe(orq, "a", agentes="claude2")
    assert reservas(orq) == []
    (orq / "tarefas/a.resultado.md").write_text("ok")
    assert reservas(orq) == VAZIA


@pytest.mark.parametrize("estado", [
    {"uso": {}}, {"uso": {"claude2": (100, em(60))}}, {"voltas": {"claude2": em(60)}},
    {"paineis": set()}, {"fora": set(), "paineis": {"agy"}},  # agy não tem leitura de cota
])
def test_reserva_nao_avisa_sem_cota_leitura_ou_painel(orq, estado):
    assert reservas(orq, **estado) == []


def test_reserva_nao_avisa_ocupado(orq):
    (orq / "tarefas/m.agente").write_text("claude2")
    assert reservas(orq) == []


@pytest.mark.parametrize(("campos", "avisos"), [
    ({"agentes": "agy"}, VAZIA),  # só de outro agente
    ({"agentes": "claude2", "depende": "z"}, []),  # sai quando a dependência terminar
    ({"agentes": "claude2", "depende": "sumida"}, VAZIA),  # nunca vai sair
    ({"agentes": "claude2", "critica": None}, VAZIA),  # cabeçalho errado
])
def test_reserva_conta_so_tarefa_que_o_executor_pode_receber(orq, campos, avisos):
    (orq / "tarefas/z.md").write_text("# z\n")
    poe(orq, "a", **campos)
    assert reservas(orq) == avisos


def test_painel_pronto_e_o_que_roda_o_agente(monkeypatch):
    saida = "claude2 claude\ncodex bash\nagy agy\ndia python3\n"
    monkeypatch.setattr(orq_fila.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, saida))
    assert orq_fila.paineis_prontos() == {"claude2", "agy"}
