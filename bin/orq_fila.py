#!/usr/bin/env python3
"""orq_fila.py — fila de tarefas prontas: escolhe quem recebe o quê, sem gastar IA.

Só entra na fila o pedido (.orq/tarefas/<id>.md) com `pronta: sim` no cabeçalho, logo abaixo do título:
  pronta: sim
  agentes: codex, claude2      preferido e reservas, em ordem; um nome só usa as reservas padrão
  critica: sim|nao             sim = só claude, claude2 ou codex, no nível pesado
  commit: sim|nao              o agy2 só recebe `nao`
  frente: <nome>               uma tarefa por frente ao mesmo tempo
  depende: t1, t2              opcional; libera com .orq/tarefas/<id>.mesclada, criado pelo orquestrador
  autor: codex                 obrigatório em revisão: quem implementou nunca recebe

CLI (na pasta do repositório, ou com --orq D):
  orq_fila.py mostra      lista as prontas e o que segura cada uma; não envia nada
  orq_fila.py distribui   uma rodada, chamada pelo agentes-vigia a cada minuto; só age com ORQ_DISTRIBUIR=1
Só stdlib.
"""
from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I não inclui a pasta do script

import orq_limite  # noqa: E402
from orq_limite import CLAUDE_MAX, ID, Pedido, pedido_da_tarefa  # noqa: E402

MAX_EXECUTORES = 4
MEM_MIN_GB = float(os.environ.get("ORQ_MEM_MIN_GB", 1.5))
ESPERA_COTA = timedelta(minutes=15)
PARADOS = 180  # segundos com todos parados e tarefa na fila até o aviso por Telegram
COMANDOS = {"claude": {"claude", "node"}, "claude2": {"claude", "node"}, "codex": {"codex", "node"},
            "agy": {"agy"}, "agy2": {"agy"}}  # o que o painel precisa rodar, como no orq-task


@dataclass
class Estado:
    agora: datetime
    ocupados: set[str] = field(default_factory=set)
    frentes: set[str] = field(default_factory=set)
    mescladas: set[str] = field(default_factory=set)
    voltas: dict[str, datetime] = field(default_factory=dict)  # bloqueio visto no painel (limites.json)
    uso: dict[str, tuple[float, datetime]] = field(default_factory=dict)  # janela de 5 h: % e volta
    mem_gb: float = 99.0
    fora: set[str] = field(default_factory=set)  # painel que recusou o envio nesta rodada
    paineis: set[str] = field(default_factory=set)  # agentes com o painel aberto e rodando o agente
    reserva_orq: str = "claude"  # executor que divide a conta com o orquestrador (claude ou claude2)


@dataclass(frozen=True)
class Envio:
    id: str
    agente: str
    dono: str
    motivo: str


def teto(ag: str, est: Estado | None = None) -> int:
    """% das 5 h em que o agente para de receber."""
    protegido = est.reserva_orq if est is not None else orq_limite.executor_do_orquestrador()
    return CLAUDE_MAX if ag == protegido else 100


def sem_cota(ag: str, est: Estado) -> datetime | None:
    """Hora em que o agente volta a poder receber tarefa, ou None se já pode."""
    volta = est.voltas.get(ag)
    if volta and volta > est.agora:
        return volta
    uso, volta = est.uso.get(ag, (0, est.agora))
    return volta if uso >= teto(ag, est) and volta > est.agora else None


def sobra(ag: str, est: Estado) -> tuple[float, datetime]:
    """Chave de ordem das reservas: mais cota sobrando; empate, a janela mais perto de zerar. Sem leitura, por último."""
    if ag not in est.uso:
        return 1, est.agora
    uso, volta = est.uso[ag]
    # janela vencida ainda não começou a contar: não há nada perto de se perder
    return uso - teto(ag, est), volta if volta > est.agora else est.agora + timedelta(hours=5)


def impedimento(p: Pedido, est: Estado) -> str:
    """O que segura a tarefa, qualquer que seja o agente."""
    if p.erros:
        return "cabeçalho: " + "; ".join(p.erros)
    if falta := [d for d in p.depende if d not in est.mescladas]:
        return "espera a mesclagem de " + ", ".join(falta)
    return f"frente {p.frente} em andamento" if p.frente in est.frentes else ""


def escolher(prontas: list[Pedido], est: Estado) -> Envio | None:
    """Próximo envio, ou None. `prontas` em ordem de prioridade. Função pura."""
    if len(est.ocupados) >= MAX_EXECUTORES or est.mem_gb < MEM_MIN_GB:
        return None
    reserva = None
    for p in prontas:
        if not p.pronta or impedimento(p, est):
            continue
        dono, *outros = p.candidatos()
        livres = sorted((ag for ag in outros if ag not in est.ocupados | est.fora and not sem_cota(ag, est)),
                        key=lambda ag: sobra(ag, est))
        volta = sem_cota(dono, est)
        if volta and volta - est.agora <= ESPERA_COTA:
            continue
        if volta:
            if livres:
                return Envio(p.id, livres[0], dono, f"{dono} sem cota até {orq_limite.formata_volta(volta, est.agora)}")
        elif dono not in est.ocupados | est.fora:
            return Envio(p.id, dono, dono, "preferido livre")
        elif livres and not reserva:  # só vale se nenhum agente livre tiver tarefa própria pronta
            reserva = Envio(p.id, livres[0], dono, f"{dono} ocupado" if dono in est.ocupados else f"painel do {dono} indisponível")
    return reserva


# ---------------------------------------------------------------- leitura do .orq e do sistema
def _existe(t: Path, ide: str, *exts: str) -> bool:
    return any((t / f"{ide}{e}").exists() for e in exts)


def travados(t: Path, sufixo: str) -> set[str]:
    """Nomes dos arquivos *<sufixo> travados agora, sem o sufixo. Lê /proc/locks: testar com flock faria falhar o orq-task que chega."""
    presos = {ln.split()[-3] for ln in Path("/proc/locks").read_text().splitlines() if " FLOCK " in ln and "->" not in ln}
    achados = set()
    for f in t.glob(f"*{sufixo}"):
        st = f.stat()
        if f"{os.major(st.st_dev):02x}:{os.minor(st.st_dev):02x}:{st.st_ino}" in presos:
            achados.add(f.name.removesuffix(sufixo).removeprefix("."))
    return achados


def abertas(t: Path) -> dict[str, str]:
    """Tarefa em andamento -> agente ("" = envio em curso). Envio sem confirmação conta como em andamento."""
    em_curso = dict.fromkeys(travados(t, ".envio.lock"), "")
    for ext in (".agente", ".entrega-incerta"):
        for f in t.glob(f"*{ext}"):
            ide = f.name.removesuffix(ext)
            if not _existe(t, ide, ".cancelada") and not orq_limite.resultado_publicado(t, ide):
                try:
                    em_curso[ide] = f.read_text(encoding="utf-8").strip()
                except FileNotFoundError:
                    continue
    return em_curso


def ler_prontas(t: Path) -> list[Pedido]:
    """Marcadas e nunca enviadas, da mais antiga para a mais nova (data do pedido)."""
    achadas = []
    for f in t.glob("*.md"):
        if ID.fullmatch(f.stem) and not _existe(t, f.stem, ".agente", ".entrega-incerta", ".cancelada", ".resultado.md", ".mesclada"):
            p = pedido_da_tarefa(t, f.stem)
            if p.pronta:
                achadas.append((f.stat().st_mtime, f.stem, p))
    return [p for *_, p in sorted(achadas, key=lambda a: a[:2])]


def mem_disponivel_gb() -> float:
    for ln in Path("/proc/meminfo").read_text().splitlines():
        if ln.startswith("MemAvailable:"):
            return int(ln.split()[1]) / 1024**2
    return 0


def paineis_prontos() -> set[str]:
    try:
        r = subprocess.run(["tmux", "list-panes", "-s", "-t", os.environ.get("ORQ_SESSION", "crm-dev"),
                            "-F", "#{@role} #{pane_current_command}"], capture_output=True, text=True)
    except OSError:
        return set()
    return {c[0] for ln in r.stdout.splitlines() if len(c := ln.split()) == 2 and c[1] in COMANDOS.get(c[0], ())}


def medir(orq: Path, agora: datetime) -> Estado:
    """Cotas e memória: lidas uma vez por rodada."""
    voltas = {ag: v for ag, e in orq_limite._ler(orq).items() if (v := orq_limite._dt((e or {}).get("volta")))}
    codex = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"
    uso = {"codex": orq_limite.uso_codex_5h(codex, agora),
           "claude": orq_limite.uso_conta1(agora),
           "claude2": orq_limite.uso_conta2(agora)}
    return Estado(agora, voltas=voltas, uso={ag: u for ag, u in uso.items() if u}, mem_gb=mem_disponivel_gb(),
                  paineis=paineis_prontos(), reserva_orq=orq_limite.executor_do_orquestrador())


def com_tarefas(base: Estado, t: Path, fora: set[str], meu: Envio | None = None) -> Estado:
    """`meu`: envio cujas travas são desta rodada; não conta como trabalho de outro."""
    em_curso = abertas(t)
    paineis = travados(t, ".painel.lock")
    if meu:
        paineis.discard(meu.agente)
        if not em_curso.get(meu.id):
            em_curso.pop(meu.id, None)
    return replace(base, ocupados=set(em_curso.values()) - {""} | paineis, fora=fora, mescladas={f.stem for f in t.glob("*.mesclada")},
                   frentes={fr for ide in em_curso if (fr := pedido_da_tarefa(t, ide).frente)})


def dependencia_presa(p: Pedido, est: Estado, t: Path) -> str:
    """Dependência que ninguém vai mesclar: id que não existe ou tarefa cancelada."""
    ruins = [f"{d} ({'cancelada' if _existe(t, d, '.cancelada') else 'não existe'})" for d in p.depende
             if d not in est.mescladas and (_existe(t, d, ".cancelada") or not _existe(t, d, ".md"))]
    return "depende de " + ", ".join(ruins) if ruins else ""


def espera(p: Pedido, est: Estado) -> str:
    """Por que a tarefa continua na fila."""
    if motivo := impedimento(p, est):
        return motivo
    if est.mem_gb < MEM_MIN_GB:
        return f"pouca memória ({est.mem_gb:.1f} GB)"
    if len(est.ocupados) >= MAX_EXECUTORES:
        return f"{MAX_EXECUTORES} executores trabalhando"
    volta = sem_cota(p.candidatos()[0], est)
    return f"{p.candidatos()[0]} volta às {orq_limite.formata_volta(volta, est.agora)}" if volta else "nenhum agente permitido livre"


def sem_reserva(prontas: list[Pedido], est: Estado, t: Path) -> list[str]:
    """Executores livres, com cota lida e painel pronto, sem tarefa para agora nem para depois de uma dependência."""
    futuras = [p for p in prontas if not p.erros and not dependencia_presa(p, est, t)
               and (p.depende and set(p.depende) - est.mescladas or not impedimento(p, est))]
    cobertos = {ag for p in futuras for ag in p.candidatos()}
    return [ag for ag in orq_limite.ORDEM if ag in est.paineis and ag in est.uso and not sem_cota(ag, est)
            and ag not in est.ocupados | est.fora | cobertos]


# ---------------------------------------------------------------- distribuição
@contextmanager
def _trava(arq: Path):
    """Entrega o arquivo travado, ou None se outro processo já o usa."""
    with arq.open("a+", encoding="utf-8") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield None
        else:
            yield f


def _enviar(orq: Path, e: Envio, confere: Callable[[], bool], enviar) -> int | None:
    """Envia com as travas da tarefa e do painel, as mesmas do orq-task e do repasse. None = tarefa ou painel em uso."""
    t = orq / "tarefas"
    with _trava(t / f"{e.id}.envio.lock") as tarefa, _trava(t / f".{e.agente}.painel.lock") as painel:
        if not tarefa or not painel or not confere():
            return None
        return enviar(e, (tarefa.fileno(), painel.fileno()))


def _registra(orq: Path, est: Estado, prontas: list[Pedido], feitos: list[Envio], avisar, telegram) -> None:
    """Situação da fila para o painel (.orq/distribuicao.json) e avisos, cada um uma vez só."""
    t, arq = orq / "tarefas", orq / "distribuicao.json"
    try:
        antes = json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        antes = {}
    agora = est.agora.timestamp()
    agora_dict = {"ts": agora, "prontas": [{"id": p.id, "espera": espera(p, est)} for p in prontas], "ultimo": antes.get("ultimo"),
                  "invalidas": {p.id: "; ".join(p.erros) for p in prontas if p.erros},
                  "presas": {p.id: m for p in prontas if not p.erros and (m := dependencia_presa(p, est, t))}}
    if feitos:
        e = feitos[-1]
        agora_dict["ultimo"] = {"ts": agora, "resumo": f"{e.id}: {e.dono} → {e.agente} · {e.motivo}"}
    for grupo in ("invalidas", "presas"):
        for ide, erro in agora_dict[grupo].items():
            if antes.get(grupo, {}).get(ide) != erro:
                msg = f"{ide}: não distribuo, {erro}"
                orq_limite._evento(orq, "orquestrador", ide, "aviso", msg, de="vigia")
                avisar(msg)
    trabalhando = [ide for ide, ag in abertas(t).items() if not _existe(t, ide, ".aguardando", ".repasse-limite")
                   and not (ag in est.voltas and est.voltas[ag] > est.agora)]
    # um aviso por período: o nome só sai da lista quando o executor recebe tarefa
    com_tarefa = set(abertas(t).values()) | {e.agente for e in feitos}
    avisados = set(antes.get("reserva", [])) - com_tarefa
    for ag in sem_reserva(prontas, est, t):
        if ag not in avisados | com_tarefa:
            msg = f"reserva vazia: {ag} livre, com cota e sem tarefa pronta"
            orq_limite._evento(orq, "orquestrador", "-", "reserva", msg, de="vigia")
            avisar(msg)
            avisados.add(ag)
    agora_dict["reserva"] = sorted(avisados)
    validas = [p for p in prontas if not p.erros]
    if validas and not feitos and not trabalhando:
        desde = agora_dict["parados_desde"] = antes.get("parados_desde") or agora
        agora_dict["avisou"] = antes.get("avisou", False)
        if agora - desde >= PARADOS and not agora_dict["avisou"]:
            agora_dict["avisou"] = True
            lista = "; ".join(f"{p.id} ({espera(p, est)})" for p in validas[:3])
            msg = f"todos os agentes parados com {len(validas)} tarefa(s) na fila: {lista}"
            orq_limite._evento(orq, "orquestrador", "-", "aviso", msg, de="vigia")
            telegram(msg)
    tmp = arq.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(agora_dict, ensure_ascii=False), encoding="utf-8")
    tmp.replace(arq)


def distribuir(orq: Path, base: Estado, enviar, avisar, telegram) -> list[Envio]:
    """Uma rodada: um envio por agente livre. enviar(envio, travas) -> código do orq-task; avisar(msg) no Windows; telegram(msg)."""
    t = orq / "tarefas"
    t.mkdir(parents=True, exist_ok=True)
    feitos: list[Envio] = []
    with _trava(t / ".distribuicao.lock") as trava:
        if not trava:
            return feitos  # outro vigia está distribuindo
        fora: set[str] = set()
        pular: set[str] = set()

        def proximo(meu: Envio | None = None) -> Envio | None:
            return escolher([p for p in ler_prontas(t) if p.id not in pular], com_tarefas(base, t, fora, meu))

        while e := proximo():
            cod = _enviar(orq, e, lambda e=e: proximo(e) == e, enviar)
            incerto = _existe(t, e.id, ".entrega-incerta")
            if cod == 0 or incerto:
                nota = " (envio sem confirmação)" if incerto else ""
                orq_limite._evento(orq, e.agente, e.id, "distribuicao", f"{e.id}: {e.dono} → {e.agente} · {e.motivo}{nota}", de="vigia")
                feitos.append(e)
                if incerto:
                    avisar(f"{e.id}: envio sem confirmação em {e.agente}; confira o painel")
            if cod in (None, 2) or _existe(t, e.id, ".agente", ".entrega-incerta"):
                pular.add(e.id)  # em uso por outro, pedido recusado ou já entregue: não insiste nesta rodada
            else:
                fora.add(e.agente)  # painel não aceitou: a tarefa pode ir a uma reserva
        _registra(orq, com_tarefas(base, t, fora), ler_prontas(t), feitos, avisar, telegram)
    return feitos


def main(argv: list[str]) -> int:
    orq = orq_limite._orq_dir(argv)
    if argv[:1] == ["mostra"]:
        est = com_tarefas(medir(orq, datetime.now().astimezone()), orq / "tarefas", set())
        prontas = ler_prontas(orq / "tarefas")
        proximo = escolher(prontas, est)
        for p in prontas:
            print(f"{p.id}: " + (f"próxima, {proximo.agente} ({proximo.motivo})" if proximo and proximo.id == p.id else espera(p, est)))
        if not prontas:
            print("nenhuma tarefa com `pronta: sim`")
        return 0
    if argv[:1] == ["distribui"]:
        if os.environ.get("ORQ_DISTRIBUIR") != "1":
            print("distribuição automática desligada (ORQ_DISTRIBUIR=1 liga)", file=sys.stderr)
            return 0

        def enviar(e: Envio, fds: tuple[int, int]) -> int:
            critica = pedido_da_tarefa(orq / "tarefas", e.id).critica
            return orq_limite.roda_orq_task(orq, e.agente, e.id, ["--nivel", "pesado"] if critica else [], fds, "vigia")

        for e in distribuir(orq, medir(orq, datetime.now().astimezone()), enviar, lambda msg: orq_limite.avisa_windows(orq, msg),
                            lambda msg: orq_limite.avisa_telegram(orq, msg)):
            print(f"{e.id}: {e.dono} → {e.agente} · {e.motivo}")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except orq_limite.LimitesInvalidos as erro:
        sys.exit(str(erro))
