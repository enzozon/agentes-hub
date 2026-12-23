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
Só stdlib.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I não inclui a pasta do script

from orq_limite import Pedido, cota_barra  # noqa: E402

MAX_EXECUTORES = 4
MEM_MIN_GB = 1.5
ESPERA_COTA = timedelta(minutes=15)
CLAUDE_MAX = 80  # % das 5 h da conta 1: o resto fica para o orquestrador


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


@dataclass(frozen=True)
class Envio:
    id: str
    agente: str
    dono: str
    motivo: str


def sem_cota(ag: str, nivel: str, est: Estado) -> datetime | None:
    """Hora em que o agente volta a poder receber tarefa deste nível, ou None se já pode."""
    volta = est.voltas.get(ag)
    if volta and volta > est.agora:
        return volta
    uso, volta = est.uso.get(ag, (0, est.agora))
    limite = uso >= CLAUDE_MAX if ag == "claude" else uso >= 100 or cota_barra(uso, nivel)
    return volta if limite and volta > est.agora else None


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
        livres = [ag for ag in outros if ag not in est.ocupados | est.fora and not sem_cota(ag, p.nivel, est)]
        volta = sem_cota(dono, p.nivel, est)
        if volta and volta - est.agora <= ESPERA_COTA:
            continue
        if volta:
            if livres:
                return Envio(p.id, livres[0], dono, f"{dono} sem cota até {volta:%H:%M}")
        elif dono not in est.ocupados | est.fora:
            return Envio(p.id, dono, dono, "preferido livre")
        elif livres and not reserva:  # só vale se nenhum agente livre tiver tarefa própria pronta
            reserva = Envio(p.id, livres[0], dono, f"{dono} ocupado" if dono in est.ocupados else f"painel do {dono} indisponível")
    return reserva
