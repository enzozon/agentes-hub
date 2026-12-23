"""Fila de prontas: cabeçalho, escolha (função pura) e distribuição pelo vigia."""
from datetime import datetime, timedelta

import pytest
from orq_fila import Envio, Estado, escolher, impedimento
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
    # pesado não cabe acima de 50% da janela: conta como sem cota
    assert destino([ped("a", critica="sim")], est(uso={"codex": (51, em(60))})) == ("a", "claude2")
    assert destino([ped("a")], est(uso={"codex": (51, em(60))})) == ("a", "codex")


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
