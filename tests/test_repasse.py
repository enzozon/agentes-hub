"""Fallback de cota sem orq-wait: orq_limite.repassar (usado pelo agentes-vigia e pelo orq-wait) e o painel."""
import json
import threading
import time
from datetime import datetime, timedelta

import orq_limite
from conftest import agents_dash, render_texto
from orq_limite import AVISO_REPASSE, detectar, repassar

AGORA = datetime(2026, 12, 9, 11, 31).astimezone()


def _orq(tmp_path, limites: dict, tarefas: dict[str, str]):
    """tarefas: id -> agente (em andamento, sem resultado)."""
    orq = tmp_path / ".orq"
    (orq / "tarefas").mkdir(parents=True)
    (orq / "limites.json").write_text(json.dumps(limites), encoding="utf-8")
    for ide, ag in tarefas.items():
        (orq / "tarefas" / f"{ide}.md").write_text(f"# tarefa {ide}\n", encoding="utf-8")
        (orq / "tarefas" / f"{ide}.agente").write_text(ag, encoding="utf-8")
    return orq


def _bloq(volta: datetime) -> dict:
    return {"desde": AGORA.isoformat(), "volta": volta.isoformat()}


class Fakes:
    def __init__(self, orq, recusa=()):
        self.orq, self.recusa, self.envios, self.interrompidos, self.avisos = orq, set(recusa), [], [], []
        self.painel = "parado"  # o que se vê no painel do dono

    def enviar(self, ag, ide, manter):
        time.sleep(0.05)  # janela para a corrida no teste do lock
        if ag in self.recusa:
            return False
        self.envios.append((ag, ide, manter))
        (self.orq / "tarefas" / f"{ide}.agente").write_text(ag, encoding="utf-8")  # o que o orq-task faz
        return True

    def args(self):
        return self.enviar, lambda ag: self.painel, self.interrompidos.append, self.avisos.append


def _eventos(orq):
    return [json.loads(ln) for ln in (orq / "eventos.jsonl").read_text(encoding="utf-8").splitlines()]


def test_vigia_repassa_tarefa_ao_proximo_livre(tmp_path):
    orq = _orq(tmp_path, {"agy": _bloq(AGORA + timedelta(hours=3))}, {"t170q": "agy", "t9": "codex"})
    f = Fakes(orq)
    cod, novo = repassar(orq, "t170q", "agy", "", AGORA, *f.args())
    # codex ocupado com t9 e agy sem cota: vai ao agy2
    assert (cod, novo) == (0, "agy2")
    assert f.envios == [("agy2", "t170q", False)] and f.interrompidos == ["agy"]
    assert AVISO_REPASSE.format(de="agy") in (orq / "tarefas" / "t170q.md").read_text(encoding="utf-8")
    ev = _eventos(orq)[-1]
    assert ev["tipo"] == "fallback" and ev["resumo"] == "t170q: agy → agy2" and ev["para"] == "agy2"
    assert f.avisos and "agy2" in f.avisos[0]


def test_nunca_para_o_autor_e_pula_quem_recusa(tmp_path):
    orq = _orq(tmp_path, {"codex": _bloq(AGORA + timedelta(hours=1))}, {"r1": "codex"})
    f = Fakes(orq, recusa={"agy"})
    assert repassar(orq, "r1", "codex", "agy2", AGORA, *f.args()) == (0, "claude2")
    assert [e[0] for e in f.envios] == ["claude2"]
    assert (orq / "tarefas" / "r1.md").read_text(encoding="utf-8").count("Continuação") == 1


def test_repasse_entra_e_sai_do_claude2(tmp_path):
    so_claudes = {ag: _bloq(AGORA + timedelta(hours=3)) for ag in ("codex", "agy", "agy2")}
    orq = _orq(tmp_path, so_claudes | {"claude": _bloq(AGORA + timedelta(hours=1))}, {"r1": "claude"})
    f = Fakes(orq)
    assert repassar(orq, "r1", "claude", "", AGORA, *f.args()) == (0, "claude2") and f.interrompidos == ["claude"]
    (orq / "limites.json").write_text(json.dumps(so_claudes | {"claude2": _bloq(AGORA + timedelta(hours=1))}))
    assert repassar(orq, "r1", "claude2", "", AGORA, *f.args()) == (0, "claude") and f.interrompidos == ["claude", "claude2"]


def test_claude2_nao_revisa_o_que_implementou(tmp_path):
    orq = _orq(tmp_path, {ag: _bloq(AGORA + timedelta(hours=3)) for ag in ("codex", "agy", "agy2")}, {"r1": "codex"})
    assert repassar(orq, "r1", "codex", "claude2", AGORA, *Fakes(orq).args()) == (0, "claude")


def test_cota_do_proprio_agente_voltou_reenvia_sem_clear(tmp_path):
    orq = _orq(tmp_path, {"codex": _bloq(AGORA - timedelta(minutes=1))}, {"t1": "codex"})
    f = Fakes(orq)
    assert repassar(orq, "t1", "codex", "", AGORA, *f.args()) == (0, "codex")
    assert f.envios == [("codex", "t1", True)] and f.interrompidos == []
    assert "Continuação" not in (orq / "tarefas" / "t1.md").read_text(encoding="utf-8")


def test_lock_orq_wait_e_vigia_juntos_repassam_uma_vez(tmp_path):
    orq = _orq(tmp_path, {"codex": _bloq(AGORA + timedelta(hours=1))}, {"t2": "codex"})
    f = Fakes(orq)
    res = []
    th = [threading.Thread(target=lambda: res.append(repassar(orq, "t2", "codex", "", AGORA, *f.args())))
          for _ in range(2)]
    for t in th:
        t.start()
    for t in th:
        t.join()
    assert len(f.envios) == 1
    assert sorted(r[0] for r in res) == [0, 3]  # o segundo vê a tarefa já com o agy
    assert len([e for e in _eventos(orq) if e["tipo"] == "fallback"]) == 1


def test_ninguem_livre_fica_na_fila_ate_a_menor_volta(tmp_path):
    voltas = {ag: AGORA + timedelta(hours=h) for ag, h in (("codex", 3), ("agy", 2), ("agy2", 4), ("claude2", 6), ("claude", 5))}
    orq = _orq(tmp_path, {ag: _bloq(v) for ag, v in voltas.items()}, {"t3": "agy"})
    f = Fakes(orq)
    cod, ate = repassar(orq, "t3", "agy", "", AGORA, *f.args())
    assert cod == 1 and int(ate) == int(voltas["agy"].timestamp())
    assert (orq / "tarefas" / "t3.aguardando").read_text() == ate
    assert f.envios == [] and len(f.avisos) == 1 and "sem provedor livre" in _eventos(orq)[-1]["resumo"]
    # nova verificação antes da volta: espera calada (sem novo aviso)
    assert repassar(orq, "t3", "agy", "", AGORA + timedelta(minutes=5), *f.args())[0] == 1
    assert len(f.avisos) == 1
    # cota do agy voltou: reenvia a ele mesmo e limpa a espera
    depois = voltas["agy"] + timedelta(minutes=1)
    assert repassar(orq, "t3", "agy", "", depois, *f.args()) == (0, "agy")
    assert not (orq / "tarefas" / "t3.aguardando").exists()


def test_espera_termina_quando_um_agente_fica_livre_antes_da_cota(tmp_path):
    bloqueados = {ag: _bloq(AGORA + timedelta(hours=2)) for ag in ("agy2", "codex")}
    orq = _orq(tmp_path, bloqueados, {"r1": "agy2", "a": "agy", "b": "claude2", "c": "claude"})
    f = Fakes(orq)
    assert repassar(orq, "r1", "agy2", "", AGORA, *f.args())[0] == 1
    for minuto in (1, 2):  # todos ainda ocupados: calado
        assert repassar(orq, "r1", "agy2", "", AGORA + timedelta(minutes=minuto), *f.args())[0] == 1
    assert len(f.avisos) == 1 and len(_eventos(orq)) == 1
    (orq / "tarefas/b.resultado.md").write_text("pronto")  # claude2 livre muito antes da volta da cota
    assert repassar(orq, "r1", "agy2", "", AGORA + timedelta(minutes=3), *f.args()) == (0, "claude2")
    assert not (orq / "tarefas/r1.aguardando").exists()


def test_espera_vencida_ou_recusada_nao_repete_aviso(tmp_path):
    orq = _orq(tmp_path, {"codex": _bloq(AGORA + timedelta(minutes=30))}, {"r1": "codex"})
    f = Fakes(orq, recusa=orq_limite.ORDEM)
    for minuto in (0, 1, 2):
        assert repassar(orq, "r1", "codex", "", AGORA + timedelta(minutes=minuto), *f.args())[0] == 1
    # a cota do codex voltou e o painel não aceita: pode ter retomado sozinho, então ninguém mais recebe
    assert repassar(orq, "r1", "codex", "", AGORA + timedelta(minutes=40), *f.args()) == (3, "codex")
    assert not (orq / "tarefas/r1.aguardando").exists()
    assert len(f.avisos) == 1 and len(_eventos(orq)) == 1
    assert (orq / "tarefas/r1.md").read_text(encoding="utf-8").count("Continuação") == 1


def test_no_maximo_dois_repasses(tmp_path):
    orq = _orq(tmp_path, {}, {"r1": "codex"})
    f, voltas = Fakes(orq), {}
    for de, para in (("codex", "agy"), ("agy", "agy2")):
        voltas[de] = _bloq(AGORA + timedelta(hours=3))
        (orq / "limites.json").write_text(json.dumps(voltas))
        assert repassar(orq, "r1", de, "", AGORA, *f.args()) == (0, para)
    voltas["agy2"] = _bloq(AGORA + timedelta(hours=1))
    (orq / "limites.json").write_text(json.dumps(voltas))
    for minuto in (0, 1, 90):  # claude2 e claude livres; depois, até a cota de volta: parada até o orquestrador decidir
        assert repassar(orq, "r1", "agy2", "", AGORA + timedelta(minutes=minuto), *f.args()) == (4, "agy2")
    assert len(f.envios) == 2 and len(f.avisos) == 3 and "parada depois de 2 repasses" in f.avisos[-1]
    assert (orq / "tarefas/r1.repasse-limite").exists()


def test_repasse_segue_o_cabecalho(tmp_path):
    orq = _orq(tmp_path, {"codex": _bloq(AGORA + timedelta(hours=3))}, {"r1": "codex"})
    pedido = orq / "tarefas/r1.md"
    pedido.write_text("# x\nagentes: codex, agy, agy2, claude\ncritica: sim\ncommit: sim\n")
    f = Fakes(orq)
    assert repassar(orq, "r1", "codex", "", AGORA, *f.args(), guardar_claude=True)[0] == 1  # agy e agy2 não fazem crítica
    assert repassar(orq, "r1", "codex", "", AGORA, *f.args()) == (0, "claude")


def test_repasse_do_cabecalho_exclui_o_autor(tmp_path):
    orq = _orq(tmp_path, {"codex": _bloq(AGORA + timedelta(hours=3))}, {"r1": "codex"})
    (orq / "tarefas/r1.md").write_text("# Revisão\nagentes: codex\nautor: claude2\n")
    assert repassar(orq, "r1", "codex", "", AGORA, *Fakes(orq).args()) == (0, "claude")


def test_tarefa_pronta_ou_ja_repassada_nada_faz(tmp_path):
    orq = _orq(tmp_path, {"agy": _bloq(AGORA + timedelta(hours=1))}, {"t4": "codex", "t5": "agy"})
    (orq / "tarefas" / "t5.resultado.md").write_text("ok", encoding="utf-8")
    f = Fakes(orq)
    assert repassar(orq, "t4", "agy", "", AGORA, *f.args()) == (3, "codex")
    assert repassar(orq, "t5", "agy", "", AGORA, *f.args()) == (3, "agy")
    assert f.envios == []


def test_cli_repassa_id_invalido(tmp_path):
    assert orq_limite.main(["repassa", "../x", "--de", "agy", "--orq", str(tmp_path)]) == 2


# ---------------------------------------------------------------- painel
def _orq_painel(tarefas, eventos):
    return {"tarefas": tarefas, "eventos": eventos}


def test_painel_sem_cota_e_tarefa_repassada():
    agora = datetime.now().astimezone()
    volta = agora + timedelta(hours=3)
    lim = {"agy": {"desde": (agora - timedelta(minutes=2)).isoformat(), "volta": volta.isoformat()}}
    orq = _orq_painel([{"id": "t170q", "agente": "agy2", "status": "andamento", "titulo": "x", "inicio": None}],
                      [{"ts": agora.timestamp() - 60, "tipo": "fallback", "resumo": "t170q: agy → agy2"}])
    rot, linha = agents_dash.sem_cota("agy", orq, lim)
    assert rot == f"sem cota até {volta:%H:%M}" and linha.plain == "t170q · repassada → agy2"
    assert agents_dash.sem_cota("agy2", orq, lim) is None
    card = agents_dash.card("AGY", "agy", "sem cota", [linha], None, "Alt+3", rot)
    txt = render_texto(card)
    assert "sem cota até" in txt and "trabalhando" not in txt


def test_painel_aguardando_cota():
    agora = datetime.now().astimezone()
    lim = {"codex": {"volta": (agora + timedelta(hours=1)).isoformat()}}
    orq = _orq_painel([{"id": "t7", "agente": "codex", "status": "andamento", "titulo": "y", "inicio": None}], [])
    assert agents_dash.sem_cota("codex", orq, lim)[1].plain.endswith("aguardando cota")
    lim["codex"]["volta"] = (agora - timedelta(minutes=1)).isoformat()  # volta vencida: não bloqueia
    assert agents_dash.sem_cota("codex", orq, lim) is None


# ---------------------------------------------------------------- mensagens reais (limites.json/eventos.jsonl)
def test_regex_mensagens_reais_de_todos_os_provedores():
    agora = datetime(2026, 12, 9, 11, 0)
    casos = {
        # agy/Gemini
        "xpand) ⚠ Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 3h8m58s.":
            agora + timedelta(hours=3, minutes=8, seconds=58),
        "5-hour third-party usage limit reached. Switch to Gemini models or wait for your limit to reset. Resets in 4h53m0s. Err":
            agora + timedelta(hours=4, minutes=53),
        "o.md. ⚠ Third-party quota reached. Please switch to Gemini models or upgrade your subscription to increase your limits.":
            None,
        "[API Error: 429 RESOURCE_EXHAUSTED] Resource has been exhausted": None,
        # Claude Code
        "merica/Sao_Paulo) ● Usage limit reached · set to continue automatically at 12:30am ▸ plugin panel hidden":
            datetime(2026, 12, 10, 0, 30),
        "You've hit your limit · resets 3pm (America/Sao_Paulo)": None,  # hora com fuso: ver test_orq_limite
        "Claude usage limit reached. Your limit will reset at 5:30 PM.": datetime(2026, 12, 9, 17, 30),
        # Codex
        "m:t98-rev] ■ You’ve hit your usage limit. Upgrade to Pro (https://chatgpt.com/ explore/pro), visit "
        "https://chatgpt.com/settings/usage to purchase more credits or try again at 2:06 PM.": datetime(2026, 12, 9, 14, 6),
        "stream error: exceeded retry limit, last status: 429 Too Many Requests": None,
        "Rate limit reached for gpt-5 in organization. Please try again in 20s.": agora + timedelta(seconds=20),
    }
    for texto, volta in casos.items():
        r = detectar(texto, agora)
        assert r is not None, texto
        if volta is not None:
            assert r["volta"] == volta, texto


def test_repasse_reserva_destino_para_uma_tarefa(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    orq = _orq(tmp_path, {"codex": _bloq(AGORA + timedelta(hours=1))}, {"r1": "codex", "r2": "codex"})
    f = Fakes(orq)
    entrou, libera = threading.Event(), threading.Event()

    def enviar(ag, ide, manter):
        if ide == "r1":
            entrou.set()
            assert libera.wait(5)
        return f.enviar(ag, ide, manter)

    def tenta(ide):
        return repassar(orq, ide, "codex", "", AGORA, enviar, lambda _: "parado", lambda _: None, lambda _: None)

    with ThreadPoolExecutor(2) as pool:
        primeiro = pool.submit(tenta, "r1")
        assert entrou.wait(5)
        try:
            segundo = tenta("r2")
        finally:
            libera.set()
        assert primeiro.result() == (0, "agy")
        assert segundo == (0, "agy2")


def test_repasse_falho_preserva_dono(tmp_path):
    orq = _orq(tmp_path, {"codex": _bloq(AGORA + timedelta(hours=1))}, {"r1": "codex"})
    dono = orq / "tarefas/r1.agente"

    def falha(ag, ide, manter):
        dono.write_text(ag)
        return False

    assert repassar(orq, "r1", "codex", "", AGORA, falha, lambda _: "parado", lambda _: None, lambda _: None)[0] == 1
    assert dono.read_text().strip() == "codex"


def test_repasse_sem_confirmacao_muda_o_dono_e_para_o_antigo(tmp_path):
    orq = _orq(tmp_path, {"codex": _bloq(AGORA + timedelta(hours=1))}, {"r1": "codex"})
    f, incerta = Fakes(orq), orq / "tarefas/r1.entrega-incerta"
    incerta.write_text("codex")  # dúvida de um envio anterior ao próprio codex

    def incerto(ag, ide, manter):
        assert not incerta.exists()
        incerta.write_text(ag)
        (orq / "tarefas/r1.agente").write_text(ag)
        return False

    assert repassar(orq, "r1", "codex", "", AGORA, incerto, *f.args()[1:]) == (0, "agy")
    assert f.interrompidos == ["codex"] and len(f.avisos) == 1
    assert (orq / "tarefas/r1.agente").read_text() == "agy"


# ---------------------------------------------------------------- o dono voltou a trabalhar: nunca dois no mesmo worktree
def test_dono_trabalhando_de_novo_fica_com_a_tarefa(tmp_path):
    orq = _orq(tmp_path, {"codex": _bloq(AGORA + timedelta(hours=1)), "agy": _bloq(AGORA + timedelta(hours=1))}, {"r1": "codex"})
    (orq / "tarefas/r1.aguardando").write_text("9999999999")
    (orq / "tarefas/r1.repasses").write_text("2")  # nem a parada por limite vale para quem está trabalhando
    f = Fakes(orq)
    f.painel = "trabalhando"
    assert repassar(orq, "r1", "codex", "", AGORA, *f.args()) == (3, "codex")
    assert f.envios == [] == f.interrompidos and not (orq / "tarefas/r1.aguardando").exists()
    assert not (orq / "tarefas/r1.repasse-limite").exists()
    assert set(json.loads((orq / "limites.json").read_text())) == {"agy"}  # só o limite do dono sai


def test_dono_que_retoma_durante_as_tentativas_fica_com_a_tarefa(tmp_path):
    orq = _orq(tmp_path, {"codex": _bloq(AGORA + timedelta(hours=1))}, {"r1": "codex"})
    f = Fakes(orq)

    def enviar(ag, ide, manter):
        f.painel = "trabalhando"  # retomou enquanto o agy recusava
        return ag != "agy" and f.enviar(ag, ide, manter)

    assert repassar(orq, "r1", "codex", "", AGORA, enviar, *f.args()[1:]) == (3, "codex") and f.envios == []


def test_painel_incerto_avisa_uma_vez_e_espera(tmp_path):
    orq = _orq(tmp_path, {"codex": _bloq(AGORA + timedelta(hours=1))}, {"r1": "codex"})
    f = Fakes(orq)
    f.painel = "incerto"
    for minuto in (0, 1, 2):
        assert repassar(orq, "r1", "codex", "", AGORA + timedelta(minutes=minuto), *f.args())[0] == 1
    assert f.envios == [] == f.interrompidos and len(f.avisos) == 1 == len(_eventos(orq)) and "painel do codex" in f.avisos[0]
    f.painel = "parado"
    assert repassar(orq, "r1", "codex", "", AGORA + timedelta(minutes=3), *f.args()) == (0, "agy")


def test_situacao_do_painel():
    limite = "■ You’ve hit your usage limit. Try again at 2:06 PM.\n"
    for tela, esperado in {
        limite + "› Ask Codex to do anything\n": "parado",
        "Claude usage limit reached.\nWhat do you want to do?\n❯ 1. Stop and wait for limit to reset\n": "parado",
        limite + "• Working (3s • esc to interrupt)\n› \n": "trabalhando",
        limite + "⠋ Generating... esc to can…\n": "trabalhando",
        limite + "Do you want to proceed?\n❯ 1. Yes\n": "incerto",
        "": "incerto", "user@host:~$ \n": "incerto", "❯ \n": "incerto",
    }.items():
        assert orq_limite.situacao_painel(tela) == esperado, tela
