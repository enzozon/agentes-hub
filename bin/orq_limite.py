#!/usr/bin/env python3
"""orq_limite.py — detecta fim de cota dos provedores no texto do painel e escolhe o próximo agente livre.

CLI (estado em <.orq>/limites.json; diretório por --orq, $ORQ_DIR ou ./.orq):
  orq_limite.py detecta <agente> [--orq D]   lê stdin; sai 1 se não há limite. Se há: registra (uma vez por trecho)
                                              e imprime "novo|ja<TAB>HH:MM<TAB>trecho".
  orq_limite.py livre [--excluir a,b] [--orq D]   imprime o próximo agente livre ou sai 1.
  orq_limite.py status <agente> [--orq D]    imprime HH:MM da volta e sai 0 se bloqueado; senão sai 1.
  orq_limite.py volta-min [--orq D]          imprime o epoch da menor volta futura; sai 1 se nenhuma.
  orq_limite.py log <tipo> <resumo>          linha no daily log do DevVault ($ORQ_DEVVAULT); ignora se não existir.
Só stdlib.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ORDEM = ("codex", "agy", "claude")
SEM_HORA_MIN = 60
SECAO_LOG = "## Limites dos provedores (orq)"

SINAIS = re.compile(
    r"hit your (?:session |weekly |usage )?limit|usage limit reached|\d+-hour limit reached"
    r"|RESOURCE_EXHAUSTED|exhausted your capacity|quota (?:exceeded|exhausted)|\b429\b"
    r"|rate.?limit(?:ed| exceeded)",
    re.IGNORECASE,
)
HORA = re.compile(
    r"(?:try again at|resets?(?: at)?)\s+(\d{1,2})(?::(\d{2}))?\s*([ap])?\.?\s*m?\.?(?:\s*\(([\w/+-]+)\))?",
    re.IGNORECASE,
)
DURACAO = re.compile(r"after\s+((?:\d+\s*[hms]\s*)+)", re.IGNORECASE)


def _hora_volta(texto: str, agora: datetime) -> datetime | None:
    m = DURACAO.search(texto)
    if m:
        seg = {"h": 3600, "m": 60, "s": 1}
        total = sum(int(n) * seg[u.lower()] for n, u in re.findall(r"(\d+)\s*([hms])", m.group(1), re.I))
        return agora + timedelta(seconds=total)
    m = HORA.search(texto)
    if not m:
        return None
    h, mi, ap, tz = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower(), m.group(4)
    if ap:
        h = h % 12 + (12 if ap == "p" else 0)
    if h > 23 or mi > 59:
        return None
    try:
        zona = ZoneInfo(tz) if tz else None
    except (KeyError, ValueError):
        zona = None
    base = agora.astimezone(zona) if zona else agora
    alvo = base.replace(hour=h, minute=mi, second=0, microsecond=0)
    if alvo <= base:  # hora já passada hoje = amanhã
        alvo += timedelta(days=1)
    if zona:  # volta ao fuso de `agora` (naive = local)
        alvo = alvo.astimezone(agora.tzinfo) if agora.tzinfo else alvo.astimezone().replace(tzinfo=None)
    return alvo


def detectar(texto: str, agora: datetime) -> dict | None:
    junto = " ".join(texto.split())  # mensagens quebradas em linhas pelo terminal
    m = SINAIS.search(junto)
    if not m:
        return None
    ini = max(0, m.start() - 20)
    volta = _hora_volta(junto[m.start():], agora) or _hora_volta(junto, agora)  # hora costuma vir depois do sinal
    return {"volta": volta, "trecho": junto[ini:ini + 120].strip()}


def _dt(v) -> datetime | None:
    if isinstance(v, datetime) or v is None:
        return v
    try:
        return datetime.fromisoformat(v)
    except (TypeError, ValueError):
        return None


def proximo_livre(estado: dict, agora: datetime, excluir: set[str]) -> str | None:
    for ag in ORDEM:
        volta = _dt((estado.get(ag) or {}).get("volta"))
        if ag not in excluir and not (volta and volta > agora):
            return ag
    return None


def _orq_dir(args: list[str]) -> Path:
    if "--orq" in args:
        return Path(args[args.index("--orq") + 1])
    return Path(os.environ.get("ORQ_DIR") or ".orq")


def _ler(orq: Path) -> dict:
    try:
        return json.loads((orq / "limites.json").read_text())
    except (OSError, ValueError):
        return {}


def _gravar(orq: Path, estado: dict) -> None:
    tmp = orq / "limites.json.tmp"
    tmp.write_text(json.dumps(estado, ensure_ascii=False, indent=1))
    tmp.replace(orq / "limites.json")


def registrar_log(tipo: str, resumo: str, agora: datetime, vault: Path) -> bool:
    pasta = vault / "99-Daily-Logs"
    if not pasta.is_dir():
        return False
    arq = pasta / f"{agora:%Y-%m-%d}.md"
    linhas = arq.read_text().splitlines() if arq.exists() else []
    nova = f"- {agora:%H:%M} {tipo}: {resumo}"
    if SECAO_LOG not in linhas:
        linhas += (["", SECAO_LOG] if linhas else [SECAO_LOG])
    i = linhas.index(SECAO_LOG) + 1
    while i < len(linhas) and not linhas[i].startswith("#"):  # fim da seção
        i += 1
    while i > linhas.index(SECAO_LOG) + 1 and not linhas[i - 1].strip():
        i -= 1
    linhas.insert(i, nova)
    arq.write_text("\n".join(linhas) + "\n")
    return True


def main(argv: list[str]) -> int:
    agora = datetime.now().astimezone()
    cmd = argv[0] if argv else ""
    if cmd == "log" and len(argv) >= 3:
        registrar_log(argv[1], argv[2], agora, Path(os.environ.get("ORQ_DEVVAULT") or "/mnt/c/Users/user/Documents/DevVault"))
        return 0
    orq = _orq_dir(argv)
    estado = _ler(orq)
    if cmd == "detecta" and len(argv) >= 2:
        ag, r = argv[1], detectar(sys.stdin.read(), agora)
        if not r:
            return 1
        atual = estado.get(ag) or {}
        volta_atual = _dt(atual.get("volta"))
        # mesmo trecho = mesma mensagem ainda na tela (inclusive depois de vencida): não registra de novo
        if volta_atual and volta_atual > agora:
            print(f"ja\t{volta_atual:%H:%M}\t{atual.get('trecho', '')}")
            return 0
        if atual.get("trecho") == r["trecho"]:  # mensagem antiga ainda na tela, volta vencida: livre
            return 1
        volta = r["volta"] or agora + timedelta(minutes=SEM_HORA_MIN)
        estado[ag] = {"desde": agora.isoformat(timespec="seconds"), "volta": volta.isoformat(timespec="seconds"),
                      "trecho": r["trecho"]}
        _gravar(orq, estado)
        print(f"novo\t{volta:%H:%M}\t{r['trecho']}")
        return 0
    if cmd == "livre":
        exc = set(argv[argv.index("--excluir") + 1].split(",")) if "--excluir" in argv else set()
        ag = proximo_livre(estado, agora, exc)
        if ag:
            print(ag)
        return 0 if ag else 1
    if cmd == "status" and len(argv) >= 2:
        volta = _dt((estado.get(argv[1]) or {}).get("volta"))
        if volta and volta > agora:
            print(f"{volta:%H:%M}")
            return 0
        return 1
    if cmd == "volta-min":
        voltas = [v for v in (_dt((e or {}).get("volta")) for e in estado.values()) if v and v > agora]
        if not voltas:
            return 1
        print(int(min(voltas).timestamp()))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
