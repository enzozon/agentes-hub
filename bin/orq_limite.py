#!/usr/bin/env python3
"""orq_limite.py — detecta fim de cota dos provedores no texto do painel e escolhe o próximo agente livre.

CLI (estado em <.orq>/limites.json; diretório por --orq, $ORQ_DIR ou ./.orq):
  orq_limite.py detecta <agente> [--orq D]        lê stdin; sai 1 se não há limite. Se há: registra
                                                   e imprime "novo|ja<TAB>volta<TAB>trecho".
  orq_limite.py limpa <agente> [--forcar] [--orq D] remove entrada vencida do agente (--forcar: qualquer uma).
  orq_limite.py livre [--excluir a,b] [--orq D]   imprime o próximo agente livre ou sai 1.
  orq_limite.py status <agente> [--orq D]         imprime a volta (HH:MM hoje, DD/MM HH:MM nos demais dias) e sai 0 se bloqueado; senão sai 1.
  orq_limite.py cota-codex <nivel>              consulta a janela de 5 h; sai 3 se estiver em 100% (qualquer nível).
  orq_limite.py cota-claude2 <nivel>            o mesmo, com a janela de 5 h da conta 2 do Claude.
  orq_limite.py publicado <pedido sem extensão>   sai 0 se o resultado da tarefa já vale como pronto.
  orq_limite.py sem-dica                          repete o stdin sem a dica do campo vazio do agy.
  orq_limite.py situacao                          lê a tela inteira no stdin; imprime trabalhando|parado|incerto.
  orq_limite.py nivel <pedido.md>                 imprime o nível escrito no pedido (medio se não houver), sem conferir.
  orq_limite.py volta-min [--excluir a,b] [--orq D]  imprime o epoch da menor volta futura; sai 1 se nenhuma.
  orq_limite.py log <tipo> <resumo>               linha no daily log do DevVault ($ORQ_DEVVAULT); ignora se não existir.
  orq_limite.py repassa <id> --de <agente> [--autor a] [--orq D]
                                                   passa a tarefa do agente sem cota ao próximo livre (lock por tarefa).
                                                   0 = repassada (imprime o novo) · 1 = ninguém livre (imprime o epoch
                                                   da espera; fica em <id>.aguardando) · 3 = nada a fazer (imprime o atual;
                                                   inclui o dono que voltou a trabalhar: o limite dele é apagado)
                                                   4 = parou depois de 2 repasses (<id>.repasse-limite; imprime o atual).
Só stdlib.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

# agy2 = Claude via agy (cota Claude da conta Google) · claude2 = conta 2 do Claude; o claude divide a cota com o orquestrador
ORDEM = ("codex", "agy", "agy2", "claude2", "claude")
SEM_HORA_MIN = 60
SECAO_LOG = "## Limites dos provedores (orq)"
DEVVAULT_PADRAO = "/mnt/c/Users/user/Documents/DevVault"

SINAIS = re.compile(
    r"hit your (?:session |weekly |usage )?limit|usage limit reached|\d+-hour limit reached"
    r"|wait for (?:the )?limit to reset"
    r"|RESOURCE_EXHAUSTED|exhausted your capacity|quota (?:limit )?(?:exceeded|exhausted|reached)"
    r"|(?:API Error|HTTP|status|error)[:\s]+429\b|\b429\b.{0,30}(?:Too Many Requests|RESOURCE_EXHAUSTED|rate|quota)"
    r"|rate.?limit(?:ed| exceeded| reached)",
    re.IGNORECASE,
)
HORA = re.compile(
    r"(?:try again at|continue automatically at|resets?(?: at)?)\s+(\d{1,2})(?::(\d{2}))?(?:\s*([ap])\.?\s*m\b\.?)?(?:\s*\(([\w/+-]+)\))?",
    re.IGNORECASE,
)
_UNIDADE = r"(?:days?|hours?|minutes?|seconds?|d|h|m|s)(?![a-zA-Z])"
DURACAO = re.compile(rf"\b(?:after|in)\s+((?:\d+\s*{_UNIDADE}\s*)+)", re.IGNORECASE)
_PARTE_DURACAO = re.compile(rf"(\d+)\s*({_UNIDADE})", re.IGNORECASE)


RECEM_PASSOU = timedelta(minutes=30)  # horário vencido há menos disso = "já voltou"


TRABALHANDO = re.compile(r"esc to int|Working \(", re.I)
PROGRESSO = re.compile(r"…\s*\(\d+[hms]")  # painel estreito corta o "esc to interrupt"; a linha de progresso fica
MENU_LIMITE = re.compile(r"what do you want to do", re.I)  # menu do Claude ao bater no limite: não é pedido de permissão
DIALOGO = re.compile(r"do you want|would you like to|allow (?:once|this|command)|\bapprove\b|\(y/n\)|yes, and", re.I)


# dica do campo vazio do agy ("auto-approved" casaria com pedido de permissão); o terminal pode quebrá-la no meio
_DICA_AGY = "Auto mode: edits & safe commands auto-approved (shift+tab to cycle)"
DICA_AGY = re.compile(
    r"^[ \t]*(>[ \t]*)?" + r"\s*".join(map(re.escape, _DICA_AGY.replace(" ", ""))) + r"[ \t]*$", re.M)


def sem_dica_agy(tela: str) -> str:
    """Tira só a dica exata, preservando o `>` do campo."""
    return DICA_AGY.sub(r"\1", tela)


def situacao_painel(tela: str) -> str:
    """trabalhando | parado (mensagem de limite à vista) | incerto. Só `parado` permite passar a tarefa a outro."""
    fim = "\n".join([ln for ln in sem_dica_agy(tela).splitlines() if ln.strip()][-20:])
    if TRABALHANDO.search(fim):
        return "trabalhando"
    if menu_limite_aberto(fim):  # o "Esc to cancel" dele não é agente trabalhando
        return "parado"
    if PROGRESSO.search(fim):
        return "trabalhando"
    limite = SINAIS.search(" ".join(fim.split()))
    if limite and MENU_LIMITE.search(fim):
        return "parado"
    if DIALOGO.search(fim):
        return "incerto"
    if re.search(r"esc to can", fim, re.I):  # agy trabalhando; nos diálogos, tratados acima, é só o rodapé
        return "trabalhando"
    return "parado" if limite else "incerto"


def menu_limite_aberto(tela: str) -> bool:
    """Cabeçalho do menu com a opção selecionada logo abaixo: qualquer tecla ali pode escolher algo pago."""
    fim = "\n".join([ln for ln in tela.splitlines() if ln.strip()][-20:])
    m = MENU_LIMITE.search(fim)
    return bool(m and re.search(r"^\s*❯\s*\d\.", fim[m.end():], re.M))


def _hora_volta(texto: str, agora: datetime) -> datetime | None:
    m = DURACAO.search(texto)
    if m:
        seg = {"d": 86400, "h": 3600, "m": 60, "s": 1}
        total = sum(int(n) * seg[u[0].lower()] for n, u in _PARTE_DURACAO.findall(m.group(1)))
        return agora + timedelta(seconds=total) if total > 0 else None
    m = HORA.search(texto)
    if not m:
        return None
    h, mi, ap, tz = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower(), m.group(4)
    if ap:
        if h == 0 or h > 12:
            return None
        h = h % 12 + (12 if ap == "p" else 0)
    if h > 23 or mi > 59:
        return None
    try:
        zona = ZoneInfo(tz) if tz else None
    except (KeyError, ValueError):
        zona = None
    base = agora.astimezone(zona) if zona else agora
    alvo = base.replace(hour=h, minute=mi, second=0, microsecond=0)
    if alvo <= base:  # hora já passada hoje = amanhã, salvo se passou há pouco (tela sem segundos)
        if base - alvo > RECEM_PASSOU:
            alvo += timedelta(days=1)
    elif alvo - base > timedelta(days=1) - RECEM_PASSOU:  # virada da meia-noite: era ontem, há pouco
        alvo -= timedelta(days=1)
    if zona:  # volta ao fuso de `agora` (naive = local)
        alvo = alvo.astimezone(agora.tzinfo) if agora.tzinfo else alvo.astimezone().replace(tzinfo=None)
    return alvo


def _hash_tela(texto: str) -> str:
    norm = "\n".join(linha.rstrip() for linha in texto.splitlines()).strip()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def detectar(texto: str, agora: datetime) -> dict | None:
    junto = " ".join(texto.split())  # mensagens quebradas em linhas pelo terminal
    m = SINAIS.search(junto)
    if not m:
        return None
    ini = max(0, m.start() - 20)
    volta = _hora_volta(junto[m.start():], agora) or _hora_volta(junto, agora)  # hora costuma vir depois do sinal
    return {"volta": volta, "trecho": junto[ini:ini + 120].strip()}


def _dt(v) -> datetime | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        dt = v
    else:
        try:
            dt = datetime.fromisoformat(v)
        except (TypeError, ValueError):
            return None
    return dt.astimezone() if dt.tzinfo is None else dt


def formata_volta(volta: datetime, agora: datetime) -> str:
    """Mostra a data quando a volta cai em outro dia no fuso de agora."""
    if agora.tzinfo:
        volta = volta.astimezone(agora.tzinfo)
    return volta.strftime("%H:%M" if volta.date() == agora.date() else "%d/%m %H:%M")


def _linhas_reversas(arquivo: Path) -> Iterator[bytes]:
    with arquivo.open("rb") as f:
        pos = f.seek(0, os.SEEK_END)
        fragmentos = []
        while pos:
            tamanho = min(pos, 64 * 1024)
            pos -= tamanho
            f.seek(pos)
            linhas = f.read(tamanho).split(b"\n")
            if len(linhas) > 1:
                fragmentos.append(linhas.pop())
                yield b"".join(reversed(fragmentos))
                yield from reversed(linhas[1:])
                fragmentos.clear()
            fragmentos.append(linhas[0])
        yield b"".join(reversed(fragmentos))


def _ultima_cota_sessao(arquivo: Path) -> tuple[datetime, float, datetime] | None:
    try:
        for linha in _linhas_reversas(arquivo):
            if b'"rate_limits"' not in linha:
                continue
            try:
                evento = json.loads(linha)
            except (ValueError, RecursionError):
                continue
            payload = evento.get("payload") if isinstance(evento, dict) else None
            limites = payload.get("rate_limits") if isinstance(payload, dict) else None
            if not isinstance(limites, dict) or limites.get("primary") is None:
                continue
            for nome in ("primary", "secondary"):
                janela = limites.get(nome)
                if not isinstance(janela, dict) or janela.get("window_minutes") != 300:
                    continue
                uso, reset = janela.get("used_percent"), janela.get("resets_at")
                if type(uso) not in (int, float) or not 0 <= uso < float("inf"):
                    continue
                if type(reset) not in (int, float):
                    continue
                ts = _dt(evento.get("timestamp"))
                if ts is None:
                    continue
                try:
                    volta = datetime.fromtimestamp(reset, UTC).astimezone()
                except (OSError, OverflowError, ValueError):
                    continue
                return ts, uso, volta
    except OSError:
        pass
    return None


def uso_codex_5h(sessoes: Path, agora: datetime) -> tuple[float, datetime] | None:
    """Retorna o uso e a volta da janela de 5 h mais recente, por horário do registro."""
    mais_recente = None
    try:
        for arquivo in sessoes.glob("*/*/*/*.jsonl"):
            cota = _ultima_cota_sessao(arquivo)
            if cota is not None and (mais_recente is None or cota[0] > mais_recente[0]):
                mais_recente = cota
    except OSError:
        pass
    if mais_recente is None:
        return None
    _, uso, volta = mais_recente
    return (0 if volta <= _dt(agora) else uso), volta


def uso_claude_5h(snaps: Path, conta: Path, agora: datetime) -> tuple[float, datetime] | None:
    """Uso e volta da janela de 5 h da conta, pelos snapshots do claude-statusline.
    Sessão parada regrava número antigo com hora nova: vale o maior uso da janela que termina por último."""
    janelas = []
    for arquivo in snaps.glob("*.json"):
        try:
            d = json.loads(arquivo.read_text(encoding="utf-8"))
            if os.path.realpath(d.get("_account_dir") or "") != os.path.realpath(conta):
                continue
            j = d["rate_limits"]["five_hour"]
            janelas.append((datetime.fromtimestamp(j["resets_at"], UTC).astimezone(), float(j["used_percentage"])))
        except (OSError, OverflowError, ValueError, KeyError, TypeError, AttributeError):
            continue
    if not janelas:
        return None
    volta, uso = max(janelas)
    return (0 if volta <= _dt(agora) else uso), volta


def _checa_cota(agente: str, agora: datetime) -> int:
    if agente == "claude2":
        cota = uso_claude_5h(Path.home() / ".cache/agents-dash/claude", Path.home() / ".claude-conta2", agora)
    else:
        codex_home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        cota = uso_codex_5h(codex_home / "sessions", agora)
    if cota is None:
        print(f"orq-task: aviso — cota de 5 h do {agente} indisponível; seguindo com o envio", file=sys.stderr)
        return 0
    uso, volta = cota
    if uso >= 100:
        print(f"orq-task: {agente} usou {uso:g}% da cota de 5 h (volta às {formata_volta(volta, agora)}). "
              "Aguarde ou use outro agente.", file=sys.stderr)
        return 3
    return 0


RESERVAS = {"codex": ("codex", "claude2", "claude"), "claude": ("claude", "claude2", "codex"),
            "claude2": ("claude2", "claude", "codex")}  # só para `agentes:` com um nome
CRITICOS = {"claude", "claude2", "codex"}
CLAUDE_MAX = 80  # % das 5 h da conta do orquestrador: o resto fica para o orquestrador
MAX_REPASSES = 2
NIVEIS = ("leve", "medio", "pesado")
CHAVES = {"pronta", "agentes", "critica", "commit", "frente", "depende", "autor", "nivel"}
ID = re.compile(r"[A-Za-z0-9_-]{1,40}")


@dataclass
class Pedido:
    """Cabeçalho do pedido: linhas `chave: valor` logo abaixo do título, até a primeira linha em branco."""
    id: str
    pronta: bool = False
    agentes: tuple[str, ...] = ()
    critica: bool | None = None
    commit: bool | None = None
    frente: str = ""
    depende: tuple[str, ...] = ()
    autor: frozenset[str] = frozenset()
    nivel: str = "medio"
    erros: list[str] = field(default_factory=list)

    def candidatos(self) -> list[str]:
        """Quem pode fazer, em ordem. Sem `agentes:`, a ordem geral do repasse."""
        base = RESERVAS.get(self.agentes[0], self.agentes) if len(self.agentes) == 1 else self.agentes or ORDEM
        return [ag for ag in base if ag not in self.autor and not (self.critica and ag not in CRITICOS)
                and not (self.commit and ag == "agy2")]


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c)).casefold().strip()


def nivel_do_pedido(texto: str) -> str:
    """Primeira linha `nivel:` do pedido, em qualquer lugar; sem ela, medio. Quem chama confere se está em NIVEIS."""
    m = re.search(r"^[ \t]*nivel[ \t]*:(.*)$", _sem_acento(texto), re.M)
    return m[1].strip() if m else "medio"


def ler_pedido(ide: str, texto: str, autor: str = "") -> Pedido:
    """`autor`: conteúdo de <id>.autor, somado ao do cabeçalho. Os erros só importam em pedido marcado como pronto."""
    linhas = texto.lstrip("\ufeff \r\n").splitlines()
    titulo = linhas.pop(0) if linhas and linhas[0].startswith("# ") else ""
    while linhas and not linhas[0].strip():
        linhas.pop(0)
    campos, erros = {}, []
    for ln in linhas:
        if not ln.strip():
            break
        chave, sep, valor = ln.partition(":")
        chave = _sem_acento(chave)
        if not sep or chave not in CHAVES:
            erros.append(f"linha desconhecida no cabeçalho: {ln.strip()[:40]}")
        elif chave in campos:
            erros.append(f"`{chave}:` repetido")
        else:
            campos[chave] = _sem_acento(valor) if chave != "depende" else valor.strip()

    def lista(chave: str) -> list[str]:
        valor = campos.get(chave, "")
        return [] if _sem_acento(valor) in ("", "-", "nenhum", "nenhuma") else [x.strip() for x in valor.split(",") if x.strip()]

    def sim_nao(chave: str) -> bool | None:
        valor = {"sim": True, "nao": False}.get(campos.get(chave, ""))
        if valor is None:
            erros.append(f"`{chave}:` precisa ser sim ou nao")
        return valor

    p = Pedido(ide, campos.get("pronta") == "sim", tuple(lista("agentes")), sim_nao("critica"), sim_nao("commit"),
               campos.get("frente", ""), tuple(lista("depende")),
               frozenset(lista("autor")) | {x.strip() for x in autor.split(",") if x.strip()}, erros=erros)
    p.nivel = nivel_do_pedido(texto)
    if p.nivel not in NIVEIS:
        erros.append(f"nível inválido: '{p.nivel}'")
    if p.critica:
        p.nivel = "pesado"
    if not p.agentes or len(set(p.agentes)) < len(p.agentes) or set(p.agentes) - set(ORDEM):
        erros.append("`agentes:` vazio, repetido ou desconhecido")
        p.agentes = tuple(dict.fromkeys(a for a in p.agentes if a in ORDEM))
    if not p.frente:
        erros.append("falta `frente:`")
    if any(not ID.fullmatch(d) for d in p.depende):
        erros.append("`depende:` com id inválido")
    if p.autor - set(ORDEM) - {"orquestrador"}:
        erros.append("`autor:` desconhecido")
    if not p.autor and (re.search(r"\brevis[aeo]", _sem_acento(titulo)) or re.search(r"(^|[_-])rev([_-]|$)", ide)):
        erros.append("revisão sem `autor:`")
    if p.agentes and not p.candidatos():
        erros.append("nenhum agente da lista pode fazer a tarefa")
    return p


def pedido_da_tarefa(tarefas: Path, ide: str) -> Pedido:
    def le(ext: str) -> str:
        try:
            return (tarefas / f"{ide}{ext}").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
    return ler_pedido(ide, le(".md"), le(".autor").strip())


def proximo_livre(estado: dict, agora: datetime, excluir: set[str], ordem=ORDEM) -> str | None:
    ref = _dt(agora)
    for ag in ordem:
        volta = _dt((estado.get(ag) or {}).get("volta"))
        if ag not in excluir and not (volta and volta > ref):
            return ag
    return None


def _orq_dir(args: list[str]) -> Path:
    if "--orq" in args:
        return Path(args[args.index("--orq") + 1])
    return Path(os.environ.get("ORQ_DIR") or ".orq")


def _excluir(args: list[str]) -> set[str]:
    if "--excluir" not in args:
        return set()
    i = args.index("--excluir") + 1
    if i >= len(args):
        return set()
    return {x.strip() for x in args[i].split(",") if x.strip()}


@contextmanager
def _lock(orq: Path):
    orq.mkdir(parents=True, exist_ok=True)
    with (orq / "limites.json.lock").open("a+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


class LimitesInvalidos(ValueError):
    pass


def _ler(orq: Path) -> dict:
    arquivo = orq / "limites.json"
    try:
        estado = json.loads(arquivo.read_text(encoding="utf-8"))
    except FileNotFoundError:
        if not arquivo.is_symlink():
            return {}
        raise LimitesInvalidos(f"{arquivo}: destino ausente") from None
    except (OSError, ValueError) as erro:
        raise LimitesInvalidos(f"{arquivo}: leitura inválida ({type(erro).__name__})") from None
    if not isinstance(estado, dict) or any(
        not isinstance(e, dict) or not _dt(e.get("volta")) for e in estado.values()
    ):
        raise LimitesInvalidos(f"{arquivo}: formato de cotas inválido")
    return estado


def _escrever(orq: Path, estado: dict) -> None:
    orq.mkdir(parents=True, exist_ok=True)
    tmp = orq / f"limites.json.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(orq / "limites.json")


def _gravar(orq: Path, estado: dict) -> None:
    with _lock(orq):
        _escrever(orq, estado)


def limpar(orq: Path, ag: str, agora: datetime, forcar: bool = False) -> None:
    if not (orq / "limites.json").exists():
        return
    with _lock(orq):
        estado = _ler(orq)
        volta = _dt((estado.get(ag) or {}).get("volta"))
        if ag in estado and (forcar or not (volta and volta > agora)):
            del estado[ag]
            _escrever(orq, estado)


def registrar_log(tipo: str, resumo: str, agora: datetime, vault: Path) -> bool:
    pasta = vault / "99-Daily-Logs"
    if not pasta.is_dir():
        return False
    arq = pasta / f"{agora:%Y-%m-%d}.md"
    if arq.exists():
        linhas = arq.read_text(encoding="utf-8").splitlines()
    else:
        linhas = [
            "---",
            "type: daily",
            f"date: {agora:%Y-%m-%d}",
            "tags: [daily]",
            "ai-first: true",
            "---",
        ]
    nova = f"- {agora:%H:%M} {tipo}: {resumo}"
    if SECAO_LOG not in linhas:
        linhas += (["", SECAO_LOG] if linhas else [SECAO_LOG])
    i = linhas.index(SECAO_LOG) + 1
    while i < len(linhas) and not linhas[i].startswith("#"):  # fim da seção
        i += 1
    while i > linhas.index(SECAO_LOG) + 1 and not linhas[i - 1].strip():
        i -= 1
    linhas.insert(i, nova)
    tmp = pasta / f".{arq.name}.{os.getpid()}.tmp"
    tmp.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    tmp.replace(arq)
    return True


AVISO_REPASSE = (
    "continuação: o agente {de} parou sem cota; confira o que já existe no worktree "
    "(`git status`/`git log`) e termine."
)


# resultado sem a marca: vale depois de parado por este tempo acordado
ESTAVEL_MS = 60_000
PASSO_MS = 30_000  # máximo somado entre duas olhadas: uma suspensão não completa os 60 s sozinha


def resultado_publicado(tarefas: Path, ide: str) -> bool:
    """Única regra de "tarefa pronta": resultado não vazio e, em envio que exige marca, a marca ou o arquivo parado."""
    try:
        st = (tarefas / f"{ide}.resultado.md").stat()
    except FileNotFoundError:
        return False
    if not st.st_size:
        return False
    if not (tarefas / f"{ide}.resultado-exige-marca").exists() or (tarefas / f"{ide}.resultado-pronto").exists():
        return True
    return _parado(tarefas / f"{ide}.resultado-visto", f"{st.st_ino}:{st.st_size}:{st.st_mtime_ns}")


def _parado(visto: Path, assinatura: str) -> bool:
    """Acumula em <id>.resultado-visto o tempo acordado que o arquivo passou igual, entre quem quer que olhe."""
    agora = time.monotonic_ns() // 1_000_000
    try:
        antes, total, ultimo = visto.read_text().split()
        total = int(total) + min(max(agora - int(ultimo), 0), PASSO_MS) if antes == assinatura else 0
    except (OSError, ValueError):
        total = 0
    try:
        tmp = visto.with_name(f"{visto.name}.{os.getpid()}.tmp")
        tmp.write_text(f"{assinatura} {total} {agora}")
        tmp.replace(visto)
    except OSError:
        pass
    return total >= ESTAVEL_MS


def _ocupados(tarefas: Path, menos: str) -> set[str]:
    """Agentes com outra tarefa em andamento ou com envio não confirmado (sem resultado e não cancelada)."""
    occ = set()
    for a in (*tarefas.glob("*.agente"), *tarefas.glob("*.entrega-incerta")):
        ide = a.stem
        if ide == menos or (tarefas / f"{ide}.cancelada").exists():
            continue
        if not resultado_publicado(tarefas, ide):
            occ.add(a.read_text(encoding="utf-8").strip())
    return occ


def _evento(orq: Path, para: str, tarefa: str, tipo: str, resumo: str, de: str = "orquestrador") -> None:
    linha = {"ts": round(datetime.now().timestamp(), 1), "de": de, "para": para,
             "tarefa": tarefa, "tipo": tipo, "resumo": resumo[:300]}
    with (orq / "eventos.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")


def repassar(orq: Path, ide: str, de: str, autor: str, agora: datetime, enviar, situacao, interromper, notificar, *, herda_travas=False,
             guardar_claude: bool | str = False) -> tuple[int, str]:
    """Passa <ide> de `de` (sem cota) ao próximo agente livre. Lock por tarefa: orq-wait e vigia juntos
    repassam uma vez só. enviar(ag, ide, manter) -> bool | "sem-cota"; situacao(ag) -> situacao_painel; interromper(ag); notificar(msg).
    O dono pode ter voltado a trabalhar (429 passageiro): aí a tarefa continua com ele. Sem certeza, espera.
    guardar_claude: a conta do orquestrador está perto do fim; o executor dela (claude ou claude2) não recebe tarefa de outro."""
    t = orq / "tarefas"
    t.mkdir(parents=True, exist_ok=True)
    with (t / f"{ide}.envio.lock").open("a+", encoding="utf-8") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        ag_arq, esp = t / f"{ide}.agente", t / f"{ide}.aguardando"
        atual = ag_arq.read_text(encoding="utf-8").strip() if ag_arq.exists() else ""
        if atual != de or resultado_publicado(t, ide) or (t / f"{ide}.cancelada").exists():
            return 3, atual  # já repassada por outro, pronta ou cancelada
        duvida = t / f"{ide}.painel-incerto"

        def continua_com_o_dono() -> tuple[int, str]:
            esp.unlink(missing_ok=True)
            duvida.unlink(missing_ok=True)
            limpar(orq, de, agora, forcar=True)
            return 3, atual

        if situacao(de) == "trabalhando":
            return continua_com_o_dono()
        contador, limite = t / f"{ide}.repasses", t / f"{ide}.repasse-limite"
        if limite.exists():
            return 4, atual
        try:
            repasses, motivo = int(contador.read_text()) if contador.exists() else 0, f"parada depois de {MAX_REPASSES} repasses"
        except ValueError:  # vazio ou estragado: não dá para saber quantos foram, vale como limite
            repasses, motivo = MAX_REPASSES, "parada, contador de repasses ilegível"
        pendente = t / f"{ide}.entrega-incerta"
        try:
            ate = int(esp.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            ate = 0
        esperando = esp.exists()  # já avisou: tenta de novo a cada chamada, sem repetir evento nem aviso
        estado = _ler(orq)
        pedido_lido = pedido_da_tarefa(t, ide)
        autores = pedido_lido.autor | {x.strip() for x in autor.split(",")}
        protegido = ("claude" if guardar_claude is True else guardar_claude) if guardar_claude else ""
        exc = set(autores) | _ocupados(t, ide) | ({protegido} - {de} if protegido else set())
        ordem = (de, *(ag for ag in pedido_lido.candidatos() if ag != de))  # cota de volta: continua quem já estava nela
        if repasses >= MAX_REPASSES and proximo_livre(estado, agora, set(), (de,)) is None:
            limite.touch()
            esp.unlink(missing_ok=True)
            msg = f"{ide}: {motivo} ({de} sem cota); pare o {de} e decida quem continua"
            _evento(orq, "orquestrador", ide, "fallback", msg)
            notificar(msg)
            return 4, atual

        def saiu_do_antigo() -> None:
            tmp = contador.with_suffix(".repasses.tmp")
            tmp.write_text(str(repasses + 1))
            tmp.replace(contador)
            interromper(de)  # o antigo retomaria sozinho quando a cota voltar: dois no mesmo worktree

        nivel = pedido_lido.nivel  # tarefa crítica vai com --nivel pesado: a linha errada não impede
        if nivel not in NIVEIS and not pedido_lido.critica:  # o orq-task recusaria em todos: parece falta de provedor
            if not esperando:
                msg = f"{ide}: não repassei, nível inválido '{nivel}' no pedido (leve|medio|pesado)"
                _evento(orq, "orquestrador", ide, "fallback", msg)
                notificar(msg)
            ate = int(agora.timestamp()) + 60
            esp.write_text(str(ate), encoding="utf-8")
            return 1, str(ate)

        avisado = incerto = False
        while (novo := proximo_livre(estado, agora, exc, ordem)):
            exc.add(novo)
            with (t / f".{novo}.painel.lock").open("a+") as painel:
                try:
                    fcntl.flock(painel, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                if novo in _ocupados(t, ide):
                    continue
                mesmo = novo == de  # a cota do próprio agente voltou: reenvia sem /clear
                if not mesmo and (visto := situacao(de)) != "parado":  # a cada tentativa: a anterior leva até 1 min
                    if visto == "trabalhando":
                        return continua_com_o_dono()
                    incerto = True
                    break
                duvida.unlink(missing_ok=True)
                if not mesmo and not avisado:
                    avisado = True
                    pedido, aviso = t / f"{ide}.md", AVISO_REPASSE.format(de=de)
                    if not pedido.read_text(encoding="utf-8").rstrip().endswith(aviso):  # tentativa anterior já escreveu
                        with pedido.open("a", encoding="utf-8") as f:
                            f.write(f"\n\n## Continuação (repasse automático)\n{aviso}\n")
                pendente.unlink(missing_ok=True)  # `de` está sem cota: a dúvida do envio anterior acabou
                fds = (lk.fileno(), painel.fileno()) if herda_travas else ()
                envio = enviar(novo, ide, mesmo, *fds)
                if envio is True:
                    esp.unlink(missing_ok=True)
                    if not mesmo:
                        saiu_do_antigo()
                    _evento(orq, novo, ide, "fallback", f"{ide}: {de} → {novo}")
                    notificar(f"{ide}: {de} sem cota → {novo}")
                    return 0, novo
                if pendente.exists():  # o novo pode ter recebido: fica dono, e o antigo não retoma em paralelo
                    esp.unlink(missing_ok=True)
                    if not mesmo:
                        saiu_do_antigo()
                    _evento(orq, novo, ide, "fallback", f"{ide}: {de} → {novo} (envio sem confirmação)")
                    notificar(f"{ide}: envio sem confirmação em {novo}; confira o painel")
                    return 0, novo
                if ag_arq.read_text(encoding="utf-8").strip() != atual:
                    tmp = ag_arq.with_suffix(".agente.tmp")
                    tmp.write_text(atual + "\n", encoding="utf-8")
                    tmp.replace(ag_arq)
                if mesmo and envio == "sem-cota":
                    # A janela de 5 h ainda impede o envio. O dono pode acordar sozinho:
                    # mantenha a tarefa com ele e deixe o vigia tentar na próxima rodada.
                    ate = max(ate, int(agora.timestamp()) + 60)
                    esp.write_text(str(ate), encoding="utf-8")
                    return 1, str(ate)
                if mesmo:  # tem cota e não aceitou: pode ter retomado sozinho. Outro agente aqui seriam dois no worktree
                    esp.unlink(missing_ok=True)
                    return 3, atual
        if incerto and not duvida.exists():
            duvida.touch()
            msg = f"{ide}: não repassei, o painel do {de} não mostra se ele parou; confira"
            _evento(orq, "orquestrador", ide, "fallback", msg)
            notificar(msg)
        if ate > agora.timestamp():
            return 1, str(ate)
        voltas = [v for ag, e in estado.items() if ag not in autores and (v := _dt((e or {}).get("volta"))) and v > agora]
        ate = int(min(voltas).timestamp()) if voltas else int(agora.timestamp()) + 3600
        esp.write_text(str(ate), encoding="utf-8")
        if esperando or incerto:
            return 1, str(ate)
        horario = formata_volta(datetime.fromtimestamp(ate, agora.tzinfo), agora)
        _evento(orq, "orquestrador", ide, "fallback", f"{ide}: sem provedor livre ({de} bloqueado); espera até {horario}")
        notificar(f"{ide}: sem provedor livre até {horario}")
        return 1, str(ate)


BIN = Path(__file__).resolve().parent


def roda_orq_task(orq: Path, ag: str, ide: str, extra: list[str], fds: tuple[int, int], origem: str) -> int:
    """Único caminho de envio. Empresta as travas da tarefa e do painel; roda na raiz do repositório do .orq."""
    env = {**os.environ, "ORQ_FD_TAREFA": str(fds[0]), "ORQ_FD_PAINEL": str(fds[1]), "ORQ_ORIGEM": origem}
    return subprocess.run([str(BIN / "orq-task"), ag, ide, *extra], cwd=orq.resolve().parent, env=env, pass_fds=fds,
                          capture_output=True, text=True).returncode


def avisa_windows(orq: Path, msg: str) -> None:
    subprocess.run([str(BIN / "notificar"), "Orquestrador", msg], cwd=orq.resolve().parent, capture_output=True)


def avisa_telegram(orq: Path, msg: str) -> None:
    """Pela fila do orq-revezar: o token só existe no serviço orq-telegram."""
    subprocess.run([str(BIN / "orq-revezar"), "avisa-telegram", msg], cwd=orq.resolve().parent, capture_output=True)


def conta_do_arquivo(home: Path | None = None) -> int:
    """Conta escolhida e persistida em ~/.config/agentes-hub/conta-orquestrador (1 ou 2)."""
    casa = home or Path.home()
    r = subprocess.run(
        ["bash", "-c", f'. "{BIN}/orq-lib.sh" && orq_conta_atual'],
        env={**os.environ, "HOME": str(casa)},
        capture_output=True,
        text=True,
    )
    return 2 if r.returncode == 0 and r.stdout.strip() == "2" else 1


def _conta_por_pasta(account_dir: str | None, casa: Path) -> int:
    raw = str(account_dir or "").rstrip("/")
    if not raw:
        return 1
    if raw.endswith("/.claude-conta2") or os.path.realpath(raw) == os.path.realpath(casa / ".claude-conta2"):
        return 2
    return 1


def _painel_orquestrador_tmux(casa: Path) -> tuple[str, str, str] | None:
    env = {**os.environ, "HOME": str(casa)}
    for args in (
        ["list-panes", "-s", "-t", "orq", "-F", "#{pane_id}\t#{@role}\t#{pane_current_command}\t#{pane_pid}"],
        ["list-panes", "-a", "-F", "#{pane_id}\t#{@role}\t#{pane_current_command}\t#{pane_pid}"],
    ):
        try:
            r = subprocess.run(["tmux", *args], env=env, capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if r.returncode != 0:
            continue
        for ln in r.stdout.splitlines():
            partes = ln.split("\t")
            if len(partes) == 4 and partes[1] == "orquestrador" and partes[0]:
                return partes[0], partes[2], partes[3]
    return None


def _claude_pid_no_painel(cmd: str, pane_pid: str) -> int | None:
    if not pane_pid.isdigit():
        return None
    try:
        r = subprocess.run(["pgrep", "-P", pane_pid, "-x", "claude"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0:
            for tok in r.stdout.split():
                if tok.isdigit():
                    return int(tok)
    except (OSError, subprocess.TimeoutExpired):
        pass
    if "claude" in cmd.lower():
        return int(pane_pid)
    return None


def _snapshot_painel(casa: Path, pane_id: str, min_ts: float) -> dict | None:
    snaps = casa / ".cache/agents-dash/claude"
    if not snaps.is_dir():
        return None
    melhor: dict | None = None
    melhor_ts = -1.0
    for arq in snaps.glob("*.json"):
        try:
            d = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or d.get("tmux_pane") != pane_id:
            continue
        try:
            ts = float(d.get("_written_at") or arq.stat().st_mtime)
        except (OSError, TypeError, ValueError):
            continue
        if ts < min_ts:
            continue
        if ts > melhor_ts:
            melhor = d
            melhor_ts = ts
    return melhor


def _proc_inicio_epoch(pid: int) -> float | None:
    try:
        btime = next(
            int(ln.split()[1])
            for ln in Path("/proc/stat").read_text(encoding="utf-8").splitlines()
            if ln.startswith("btime ")
        )
        stat_txt = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        ticks = int(stat_txt[stat_txt.rfind(")") + 2 :].split()[19])
        return btime + ticks / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError, StopIteration):
        return None


def estado_painel_orquestrador(
    home: Path | None = None,
    *,
    aceitar_morto_sem_arquivo: bool = False,
) -> tuple[int, bool, str]:
    """Devolve (conta, vivo, fonte) dando prioridade ao processo aberto (_account_dir do painel)."""
    casa = home or Path.home()
    painel = _painel_orquestrador_tmux(casa)
    vivo = False
    if painel:
        pane_id, cmd, pane_pid = painel
        claude_pid = _claude_pid_no_painel(cmd, pane_pid)
        vivo = claude_pid is not None
        min_ts = 0.0
        if claude_pid is not None:
            inicio = _proc_inicio_epoch(claude_pid)
            min_ts = (inicio - 0.5) if inicio is not None else 0.0
            pend = casa / ".config/agentes-hub/troca-pendente"
            if pend.is_file():
                try:
                    dp = json.loads(pend.read_text(encoding="utf-8"))
                    if isinstance(dp, dict) and isinstance(dp.get("ts"), int | float):
                        min_ts = max(min_ts, float(dp["ts"]))
                except (OSError, ValueError):
                    pass
        snap = _snapshot_painel(casa, pane_id, min_ts if vivo else 0.0)
        if snap and snap.get("_account_dir"):
            conta_snap = _conta_por_pasta(str(snap["_account_dir"]), casa)
            if vivo:
                return conta_snap, True, "processo"
            if aceitar_morto_sem_arquivo and not (casa / ".config/agentes-hub/conta-orquestrador").is_file():
                return conta_snap, False, "snapshot_painel"
    return conta_do_arquivo(casa), vivo, "arquivo"


def conta_orquestrador(home: Path | None = None) -> int:
    """Conta do orquestrador (1 ou 2): processo aberto pelo painel; sem processo, arquivo de escolha."""
    return estado_painel_orquestrador(home)[0]


def executor_do_orquestrador(conta: int | None = None) -> str:
    """Executor que divide a conta com o orquestrador: claude (conta 1) ou claude2 (conta 2)."""
    c = conta if conta is not None else conta_orquestrador()
    return "claude2" if c == 2 else "claude"


def uso_conta1(agora: datetime) -> tuple[float, datetime] | None:
    return uso_claude_5h(Path.home() / ".cache/agents-dash/claude", Path.home() / ".claude", agora)


def uso_conta2(agora: datetime) -> tuple[float, datetime] | None:
    return uso_claude_5h(Path.home() / ".cache/agents-dash/claude", Path.home() / ".claude-conta2", agora)


def guardar_executor_orquestrador(agora: datetime) -> str | bool:
    """Devolve o executor ('claude' ou 'claude2') a proteger acima de CLAUDE_MAX, ou False."""
    conta = conta_orquestrador()
    uso = uso_conta2(agora) if conta == 2 else uso_conta1(agora)
    return executor_do_orquestrador(conta) if (uso or (0,))[0] >= CLAUDE_MAX else False


def _repassar_cli(orq: Path, argv: list[str], agora: datetime) -> int:
    def opt(nome: str) -> str:
        return argv[argv.index(nome) + 1] if nome in argv and argv.index(nome) + 1 < len(argv) else ""

    def enviar(ag: str, ide: str, manter: bool, tarefa_fd: int, painel_fd: int) -> bool | Literal["sem-cota"]:
        extra = ["--manter-contexto"] if manter else ["--nivel", "pesado"] if pedido_da_tarefa(orq / "tarefas", ide).critica else []
        codigo = roda_orq_task(orq, ag, ide, extra, (tarefa_fd, painel_fd), "repasse")
        return "sem-cota" if codigo == 3 else codigo == 0

    def painel(ag: str) -> str:
        sessao = os.environ.get("ORQ_SESSION", "crm-dev")
        r = subprocess.run(["tmux", "list-panes", "-s", "-t", sessao, "-F", "#{pane_id} #{@role}"],
                           capture_output=True, text=True)
        return next((ln.split()[0] for ln in r.stdout.splitlines() if ln.split()[1:] == [ag]), "")

    def situacao(ag: str) -> str:
        if not (pane := painel(ag)):
            return "incerto"
        r = subprocess.run(["tmux", "capture-pane", "-p", "-t", pane], capture_output=True, text=True, errors="replace")
        return situacao_painel(r.stdout) if r.returncode == 0 else "incerto"

    def interromper(ag: str) -> None:
        if pane := painel(ag):  # Escape + /clear, como o orq-wait fazia
            for k in (["Escape"], ["-l", "/clear"], ["Enter"]):
                subprocess.run(["tmux", "send-keys", "-t", pane, *k])
                time.sleep(1)
                if k == ["Escape"]:  # o menu de limite não fechou: nada se digita nele
                    r = subprocess.run(["tmux", "capture-pane", "-p", "-t", pane], capture_output=True, text=True, errors="replace")
                    if menu_limite_aberto(r.stdout):
                        return

    avisos = []

    def notificar(msg: str) -> None:
        avisos.append(msg)
        avisa_windows(orq, msg)
        vault = os.environ.get("ORQ_DEVVAULT", DEVVAULT_PADRAO).strip()
        if vault:
            registrar_log("fallback", msg, agora, Path(vault))

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", argv[1]):
        print(f"id inválido '{argv[1]}'", file=sys.stderr)
        return 2
    cod, saida = repassar(orq, argv[1], opt("--de"), opt("--autor"), agora, enviar, situacao, interromper, notificar, herda_travas=True,
                          guardar_claude=guardar_executor_orquestrador(agora))
    if avisos and (cod == 4 or (cod == 0 and saida != opt("--de"))):
        avisa_telegram(orq, avisos[-1])
    if saida:
        print(saida)
    return cod


def main(argv: list[str]) -> int:
    try:
        return _main(argv)
    except LimitesInvalidos as erro:
        print(erro, file=sys.stderr)
        return 2


def _main(argv: list[str]) -> int:
    agora = datetime.now().astimezone()
    cmd = argv[0] if argv else ""
    if cmd in ("cota-codex", "cota-claude2") and len(argv) >= 2:
        return _checa_cota(cmd.removeprefix("cota-"), agora)
    if cmd == "sem-dica":
        sys.stdout.write(sem_dica_agy(sys.stdin.read()))
        return 0
    if cmd == "situacao":
        print(situacao_painel(sys.stdin.read()))
        return 0
    if cmd == "nivel" and len(argv) >= 2:
        print(nivel_do_pedido(Path(argv[1]).read_text(encoding="utf-8", errors="replace")))
        return 0
    if cmd == "conta-orq":
        conta, vivo, fonte = estado_painel_orquestrador(
            aceitar_morto_sem_arquivo="--aceitar-morto-sem-arquivo" in argv
        )
        print(f"{conta}\t{1 if vivo else 0}\t{fonte}")
        return 0
    if cmd == "publicado" and len(argv) >= 2:
        pedido = Path(argv[1])  # caminho do pedido sem extensão
        return 0 if resultado_publicado(pedido.parent, pedido.name) else 1
    if cmd == "log" and len(argv) >= 3:
        vault = os.environ.get("ORQ_DEVVAULT", DEVVAULT_PADRAO).strip()
        if vault:
            registrar_log(argv[1], argv[2], agora, Path(vault))
        return 0
    orq = _orq_dir(argv)
    if cmd == "repassa" and len(argv) >= 2 and "--de" in argv:
        return _repassar_cli(orq, argv, agora)
    if cmd == "detecta" and len(argv) >= 2:
        ag, texto = argv[1], sys.stdin.read()
        r = detectar(texto, agora)
        if not r:
            return 1
        tela_hash = _hash_tela(texto)
        with _lock(orq):
            estado = _ler(orq)
            atual = estado.get(ag) or {}
            volta_atual = _dt(atual.get("volta"))
            if volta_atual and volta_atual > agora:
                print(f"ja\t{formata_volta(volta_atual, agora)}\t{atual.get('trecho', '')}")
                return 0
            if atual:
                if r["volta"] is None:
                    mesma_tela = atual.get("tela") == tela_hash if "tela" in atual else atual.get("trecho") == r["trecho"]
                    if mesma_tela:
                        return 1
                else:
                    if "tela" in atual and atual.get("tela") == tela_hash:
                        return 1
                    if volta_atual:
                        rv = r["volta"].astimezone(agora.tzinfo)
                        va = volta_atual.astimezone(agora.tzinfo)
                        if (rv.hour, rv.minute) == (va.hour, va.minute):
                            return 1
            volta = r["volta"] or agora + timedelta(minutes=SEM_HORA_MIN)
            estado[ag] = {
                "desde": agora.isoformat(timespec="seconds"),
                "volta": volta.isoformat(timespec="seconds"),
                "trecho": r["trecho"],
                "tela": tela_hash,
            }
            _escrever(orq, estado)
        print(f"novo\t{formata_volta(volta, agora)}\t{r['trecho']}")
        return 0
    if cmd == "limpa" and len(argv) >= 2:
        limpar(orq, argv[1], agora, "--forcar" in argv)
        return 0
    estado = _ler(orq)
    if cmd == "livre":
        ag = proximo_livre(estado, agora, _excluir(argv))
        if ag:
            print(ag)
        return 0 if ag else 1
    if cmd == "status" and len(argv) >= 2:
        volta = _dt((estado.get(argv[1]) or {}).get("volta"))
        if volta and volta > agora:
            print(f"{formata_volta(volta, agora)}")
            return 0
        return 1
    if cmd == "volta-min":
        exc = _excluir(argv)
        voltas = [
            v
            for ag, e in estado.items()
            if ag not in exc and (v := _dt((e or {}).get("volta"))) and v > agora
        ]
        if not voltas:
            return 1
        print(int(min(voltas).timestamp()))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
