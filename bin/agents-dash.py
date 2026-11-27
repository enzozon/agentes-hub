#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["rich>=13"]
# ///
"""agents-dash — painel ao vivo do orquestrador e dos executores (claude, codex, agy).

Mostra: semáforo, tarefa atual, contexto e última ação de cada agente; cota das contas (com idade do dado
e reset); fila de tarefas e linha do tempo de mensagens do .orq/; PRs/CI; cards do Project; subagentes.
Lê só arquivos locais e o gh (cache). Nunca lê credenciais.

Teclas: 0 painel · 1 claude · 2 codex · 3 agy · 4 logs · q sair
Uso: agents-dash [sessão]   (padrão: sessão tmux atual, senão crm-dev)
"""
from __future__ import annotations

import json
import os
import re
import select
import shutil
import subprocess
import sys
import termios
import threading
import time
import tty
from pathlib import Path

from rich.console import Group
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

HOME = Path.home()
COR = {"orquestrador": "dark_orange", "claude": "orange1", "codex": "green3", "agy": "steel_blue1", "logs": "grey70"}
INTERVALO = 2.0
FOCUS = shutil.which("tmux-focus") or str(HOME / ".local/bin/tmux-focus")
SNAPS = HOME / ".cache/agents-dash/claude"
ESPERA_RE = re.compile(r"Do you want|Allow (this|command)|Approve|approval|\(y/n\)|❯ 1\.|Yes, allow|Esc to cancel|permission", re.I)


# ---------------------------------------------------------------- utilidades
def sh(*args: str, timeout: float = 4, cwd: str | None = None) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, cwd=cwd).stdout
    except Exception:
        return ""


def tail_json(path: Path, max_bytes: int = 1_200_000) -> list[dict]:
    try:
        with path.open("rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            linhas = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    if size > max_bytes and linhas:
        linhas = linhas[1:]
    out = []
    for ln in linhas:
        try:
            out.append(json.loads(ln))
        except Exception:
            pass
    return out


def idade(ts: float | None) -> str:
    if not ts:
        return "—"
    s = max(0, int(time.time() - ts))
    return f"{s}s" if s < 60 else f"{s // 60}min" if s < 3600 else f"{s // 3600}h{(s % 3600) // 60:02d}"


def ate(ts: float | None) -> str:
    if not ts:
        return ""
    s = int(ts - time.time())
    if s <= 0:
        return "reiniciou"
    h, m = divmod(s // 60, 60)
    return f"reinicia em {h}h{m:02d}" if h < 48 else f"reinicia em {h // 24}d{h % 24}h"


def barra(pct: float | None, largura: int = 14, alerta: tuple[int, int] = (60, 85)) -> Text:
    if pct is None:
        return Text("·" * largura + "  n/d", style="grey50")
    pct = max(0.0, min(100.0, float(pct)))
    n = round(pct / 100 * largura)
    cor = "green3" if pct < alerta[0] else "yellow3" if pct < alerta[1] else "red3"
    t = Text("█" * n, style=cor)
    t.append("░" * (largura - n), style="grey30")
    t.append(f" {pct:3.0f}%", style=f"bold {cor}")
    return t


def corta(s: object, n: int) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


# ---------------------------------------------------------------- cache em segundo plano (gh é lento)
class Cache:
    def __init__(self, ttl: float, fn):
        self.ttl, self.fn, self.valor, self.ts, self.rodando, self.erro = ttl, fn, None, 0.0, False, None

    def get(self):
        if not self.rodando and time.time() - self.ts > self.ttl:
            self.rodando = True

            def run():
                try:
                    self.valor, self.erro = self.fn(), None
                except Exception as e:  # mantém o último valor bom e marca como desatualizado
                    self.erro = str(e)[:80]
                finally:
                    self.ts, self.rodando = time.time(), False

            threading.Thread(target=run, daemon=True).start()
        return self.valor


# ---------------------------------------------------------------- tmux
def sessao_alvo() -> str:
    if len(sys.argv) > 1:
        return sys.argv[1]
    if os.environ.get("TMUX"):
        s = sh("tmux", "display-message", "-p", "#S").strip()
        if s:
            return s
    return os.environ.get("ORQ_SESSION", "crm-dev")


def paineis(*sessoes: str) -> dict[str, dict]:
    fmt = "#{@role}\t#{pane_id}\t#{pane_current_command}\t#{pane_current_path}\t#{pane_active}"
    out = {}
    for s in sessoes:
        for ln in sh("tmux", "list-panes", "-s", "-t", s, "-F", fmt).splitlines():
            p = ln.split("\t")
            if len(p) == 5 and p[0]:
                out[p[0]] = {"id": p[1], "cmd": p[2], "cwd": p[3], "active": p[4] == "1", "sessao": s}
    return out


def tela(pane: dict | None) -> str:
    return sh("tmux", "capture-pane", "-p", "-t", pane["id"], "-S", "-15") if pane else ""


# ---------------------------------------------------------------- claude (via snapshots da statusline)
def snapshots() -> list[dict]:
    out = []
    for f in SNAPS.glob("*.json") if SNAPS.is_dir() else []:
        try:
            d = json.loads(f.read_text())
            d["_mtime"] = f.stat().st_mtime
            out.append(d)
        except Exception:
            pass
    return sorted(out, key=lambda d: d.get("_written_at") or d["_mtime"], reverse=True)


def cotas_claude(snaps: list[dict]) -> dict[str, dict]:
    """Por conta (CLAUDE_CONFIG_DIR) e por janela (5h/7d): o MAIOR uso visto nos 2 min mais recentes
    daquela janela (sessões diferentes podem responder com números ligeiramente diferentes)."""
    por_conta: dict[str, dict] = {}
    for d in snaps:  # do mais novo para o mais antigo
        conta = d.get("_account_dir") or str(HOME / ".claude")
        ts = d.get("_written_at") or d["_mtime"]
        c = por_conta.setdefault(conta, {})
        for janela in ("five_hour", "seven_day"):
            w = (d.get("rate_limits") or {}).get(janela)
            if not w or w.get("used_percentage") is None:
                continue
            atual = c.get(janela)
            if atual is None:
                c[janela] = {"pct": w["used_percentage"], "reset": w.get("resets_at"), "ts": ts}
            elif atual["ts"] - ts <= 120:
                atual["pct"] = max(atual["pct"], w["used_percentage"])
    return por_conta


def ferramenta(c: dict) -> str:
    inp = c.get("input") or {}
    alvo = inp.get("description") or inp.get("command") or inp.get("file_path") or inp.get("pattern") or inp.get("skill") or ""
    return f"{c.get('name', '?')}: {alvo}" if alvo else c.get("name", "?")


def dados_claude(snap: dict | None) -> dict:
    r: dict = {"snap": snap}
    if not snap:
        return r
    tp = Path(snap.get("transcript_path") or "")
    if tp.is_file():
        r["mtime"] = tp.stat().st_mtime
        pend, ult = {}, []
        for e in tail_json(tp):
            m = e.get("message") or {}
            for c in m.get("content") or [] if isinstance(m.get("content"), list) else []:
                if not isinstance(c, dict):
                    continue
                if c.get("type") == "tool_use":
                    pend[c.get("id")] = ferramenta(c)
                    ult.append(ferramenta(c))
                elif c.get("type") == "tool_result":
                    pend.pop(c.get("tool_use_id"), None)
        r["rodando"] = list(pend.values())[-1] if pend else None
        r["ultimas"] = ult[-3:]
        subs = []
        sd = tp.with_suffix("") / "subagents"
        for meta in sorted(sd.glob("*.meta.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:4] if sd.is_dir() else []:
            try:
                m = json.loads(meta.read_text())
                subs.append({"tipo": m.get("agentType"), "desc": m.get("description"), "fim": m.get("finished")})
            except Exception:
                pass
        r["subagentes"] = subs
    return r


# ---------------------------------------------------------------- codex
def _ts(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        from datetime import datetime
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


CMD_RE = re.compile(r"""cmd:\s*[`"']([^`"']{3,200})""")


def dados_codex(raiz: Path) -> dict:
    base = HOME / ".codex/sessions"
    arqs = sorted((p for p in base.rglob("rollout-*.jsonl") if time.time() - p.stat().st_mtime < 12 * 3600), key=lambda p: p.stat().st_mtime, reverse=True) if base.is_dir() else []
    r: dict = {}
    for f in arqs[:8]:
        s: dict = {"mtime": f.stat().st_mtime, "cmds": [], "ocupado": False}
        try:  # session_meta é a 1ª linha: lida à parte (o tail pode não alcançá-la em sessões longas)
            with f.open(encoding="utf-8", errors="replace") as fh:
                m = json.loads(fh.readline())
            if m.get("type") == "session_meta":
                s["cwd"], s["origem"] = (m.get("payload") or {}).get("cwd") or "", (m.get("payload") or {}).get("originator")
        except Exception:
            pass
        for e in tail_json(f, 600_000):
            p = e.get("payload") or {}
            t, pt = e.get("type"), p.get("type")
            if t == "session_meta":
                s["cwd"], s["origem"] = p.get("cwd") or "", p.get("originator")
            elif t == "turn_context":
                s["modelo"] = p.get("model")
            elif pt == "token_count":
                if p.get("rate_limits"):
                    s["rl"], s["rl_ts"] = p["rate_limits"], _ts(e.get("timestamp")) or s["mtime"]
                info = p.get("info") or {}
                if info.get("model_context_window") and (info.get("last_token_usage") or {}).get("input_tokens"):
                    s["ctx"] = 100 * info["last_token_usage"]["input_tokens"] / info["model_context_window"]
            elif pt == "task_started":
                s["ocupado"] = True
            elif pt == "task_complete":
                s["ocupado"] = False
            elif pt in ("custom_tool_call", "function_call"):
                achados = CMD_RE.findall(str(p.get("input") or p.get("arguments") or ""))
                s["cmds"].append(achados[0] if achados else p.get("name", "?"))
        if "rl" in s and s["rl_ts"] > r.get("rl_ts", 0):
            r["rl"], r["rl_ts"] = s["rl"], s["rl_ts"]
        # sessão do painel = interativa (não veio do plugin) neste repositório ou num worktree dele
        if "painel" not in r and s.get("origem") != "Claude Code" and str(s.get("cwd", "")).startswith(str(raiz)):
            r["painel"] = s
    return r


# ---------------------------------------------------------------- .orq
def dados_orq(raiz: Path) -> dict:
    d = raiz / ".orq"
    tarefas = []
    for t in sorted((d / "tarefas").glob("*.md"), key=lambda p: p.stat().st_mtime) if (d / "tarefas").is_dir() else []:
        if t.name.endswith(".resultado.md"):
            continue
        try:
            tarefas.append(_tarefa(d, t))
        except (OSError, ValueError):
            continue  # arquivo sendo escrito ou movido agora: aparece na próxima atualização
    eventos = tail_json(d / "eventos.jsonl", 200_000)[-40:]
    return {"tarefas": tarefas, "eventos": eventos}


def _tarefa(d: Path, t: Path) -> dict:
    if True:
        ide = t.stem
        ag = (d / "tarefas" / f"{ide}.agente")
        res = (d / "tarefas" / f"{ide}.resultado.md")
        ini = (d / "tarefas" / f"{ide}.inicio")
        titulo = next((ln[2:].strip() for ln in t.read_text(errors="replace").splitlines() if ln.startswith("# ")), ide)
        st = "pronta" if res.exists() and res.stat().st_size else "cancelada" if (d / "tarefas" / f"{ide}.cancelada").exists() else "andamento" if ag.exists() else "fila"
        txt_ini = ini.read_text().strip() if ini.exists() else ""
        return {"id": ide, "agente": ag.read_text().strip() if ag.exists() else "-", "status": st, "titulo": titulo,
                "inicio": float(txt_ini) if txt_ini else None,
                "fim": res.stat().st_mtime if st == "pronta" else None}


def tarefa_atual(orq: dict, agente: str) -> dict | None:
    for t in reversed(orq["tarefas"]):
        if t["agente"] == agente and t["status"] == "andamento":
            return t
    return None


# ---------------------------------------------------------------- GitHub (cache)
def gh_prs(raiz: str):
    try:
        r = subprocess.run(["gh", "pr", "list", "--state", "open", "--limit", "6", "--json", "number,title,headRefName,statusCheckRollup,isDraft"],
                           capture_output=True, text=True, timeout=15, cwd=raiz)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip()[:80] or "gh falhou")
        return json.loads(r.stdout or "[]")
    except Exception as e:
        raise RuntimeError(str(e)) from e


def gh_project(raiz: str):
    num = sh("gh", "variable", "get", "PROJECT_NUMBER", cwd=raiz, timeout=10).strip()
    dono = sh("gh", "repo", "view", "--json", "owner", "-q", ".owner.login", cwd=raiz, timeout=10).strip()
    if not num or not dono:
        return {"erro": "sem PROJECT_NUMBER"}
    out = sh("gh", "project", "item-list", num, "--owner", dono, "--format", "json", "--limit", "60", timeout=20)
    try:
        itens = json.loads(out or "{}").get("items", [])
    except Exception:
        itens = []
    return {"num": num, "itens": [i for i in itens if (i.get("content") or {}).get("type") == "Issue"]}


# ---------------------------------------------------------------- sistema
def dados_sistema() -> dict:
    mem = {}
    try:
        for ln in Path("/proc/meminfo").read_text().splitlines():
            k, v = ln.split(":", 1)
            mem[k] = int(v.split()[0])
    except Exception:
        pass
    try:
        livre = shutil.disk_usage("/mnt/c").free / 1e9
    except OSError:
        livre = None
    return {"ram": (mem.get("MemTotal", 1) - mem.get("MemAvailable", 0)) / 1048576, "ram_t": mem.get("MemTotal", 1) / 1048576,
            "livre": livre, "pg": (HOME / ".local/run/postgresql/.s.PGSQL.5432").exists()}


# ---------------------------------------------------------------- render
SEMAFORO = {"trabalhando": ("●", "bold green3"), "esperando você": ("●", "bold yellow1 blink"), "ocioso": ("○", "grey58"),
            "erro": ("●", "bold red3"), "ausente": ("✕", "red3")}


def semaforo(pane: dict | None, ocupado: bool, mtime: float | None, erro: bool = False) -> str:
    if not pane:
        return "ausente"
    if ESPERA_RE.search(tela(pane)[-1200:]):
        return "esperando você"
    if erro:
        return "erro"
    if ocupado or (mtime and time.time() - mtime < 15):
        return "trabalhando"
    return "ocioso"


def card(nome: str, papel: str, estado: str, linhas: list, pane: dict | None, tecla: str) -> Panel:
    ic, st = SEMAFORO[estado]
    titulo = Text()
    titulo.append(f" {nome} ", style=f"bold black on {COR[papel]}")
    titulo.append(f" {ic} {estado} ", style=st)
    sub = f"[grey58]{tecla}[/]" + ("  [bold yellow]● em foco[/]" if pane and pane["active"] else "")
    return Panel(Group(*linhas), title=titulo, title_align="left", subtitle=sub, subtitle_align="right", border_style=COR[papel], padding=(0, 1))


def linha_tarefa(t: dict | None) -> Text:
    if not t:
        return Text("sem tarefa", style="grey50")
    return Text(f"{t['id']} · {corta(t['titulo'], 34)} · {idade(t['inicio'])}", style="bold")


def render(sessao: str, caches: dict) -> Layout:
    pn = paineis(sessao, "orq")
    cwd = (pn.get("claude") or pn.get("painel") or {}).get("cwd") or os.getcwd()
    raiz = Path(sh("git", "-C", cwd, "rev-parse", "--path-format=absolute", "--git-common-dir").strip().removesuffix("/.git") or cwd)
    snaps = snapshots()
    por_nome = {}
    for s in snaps:
        por_nome.setdefault(s.get("session_name") or "", s)
    orq = dados_orq(raiz)
    cx = dados_codex(raiz)
    si = dados_sistema()
    c_prs = caches.setdefault("prs", Cache(60, lambda: gh_prs(str(raiz))))
    prs = c_prs.get()
    proj = caches.setdefault("proj", Cache(120, lambda: gh_project(str(raiz)))).get()

    cards = []
    # orquestrador e executor (Claude)
    for nome, papel, tecla, chave in (("ORQUESTRADOR", "orquestrador", "janela à esquerda", "orquestrador"), ("CLAUDE executor", "claude", "tecla 1", "executor")):
        c = dados_claude(por_nome.get(chave))
        snap = c.get("snap") or {}
        ctx = (snap.get("context_window") or {}).get("used_percentage")
        pane = pn.get(papel)
        est = semaforo(pane, bool(c.get("rodando")), c.get("mtime"))
        ls = [Text.assemble(("tarefa  ", "grey58"), linha_tarefa(tarefa_atual(orq, "claude")) if papel == "claude" else Text(f"{len([t for t in orq['tarefas'] if t['status'] == 'andamento'])} em andamento · {len([t for t in orq['tarefas'] if t['status'] == 'fila'])} na fila", style="bold")),
              Text.assemble(("contexto ", "grey58"), barra(ctx, 12, (70, 85)))]
        ls.append(Text("› " + corta(c["rodando"], 44), style="green3") if c.get("rodando") else Text("› " + corta((c.get("ultimas") or ["—"])[-1], 44), style="grey62"))
        if not snap:
            ls.append(Text("sessão ainda sem resposta", style="grey50"))
        cards.append(card(nome, papel, est, ls, pane, tecla))
    # codex
    s = cx.get("painel") or {}
    pane = pn.get("codex")
    cards.append(card("CODEX", "codex", semaforo(pane, s.get("ocupado", False), s.get("mtime")), [
        Text.assemble(("tarefa  ", "grey58"), linha_tarefa(tarefa_atual(orq, "codex"))),
        Text.assemble(("contexto ", "grey58"), barra(s.get("ctx"), 12, (70, 85))),
        Text("› " + corta((s.get("cmds") or ["—"])[-1], 44), style="grey62"),
    ], pane, "tecla 2"))
    # agy
    pane = pn.get("agy")
    hist = [e for e in tail_json(HOME / ".gemini/antigravity-cli/history.jsonl", 200_000) if str(e.get("workspace", "")).startswith(str(raiz))]
    ult_agy = hist[-1].get("timestamp", 0) / 1000 if hist else None
    cards.append(card("AGY", "agy", semaforo(pane, tarefa_atual(orq, "agy") is not None, ult_agy), [
        Text.assemble(("tarefa  ", "grey58"), linha_tarefa(tarefa_atual(orq, "agy"))),
        Text.assemble(("contexto ", "grey58"), Text("n/d (agy não expõe) · /clear a cada tarefa", style="grey50")),
        Text("› " + corta(hist[-1].get("display") if hist else "—", 44), style="grey62"),
    ], pane, "tecla 3"))

    # cotas (faixa no topo: um plano por linha)
    cota = Table.grid(padding=(0, 1), expand=True)
    for col, w in (("plano", 22), ("5h", 30), ("semana", 30), ("idade", 14)):
        cota.add_column(col, width=w, no_wrap=True)

    def cel(rotulo: str, pct, reset, renova: str | None = None) -> Text:
        if reset and reset < time.time():
            pct = 0.0
        t2 = Text(f"{rotulo} ", style="grey58")
        t2.append_text(barra(pct, 10))
        quando = renova or (ate(reset) if reset else "")
        if quando:
            t2.append(f" ↻{quando.replace('reinicia em ', '')}", style="grey50")
        return t2

    for conta, c in sorted(cotas_claude(snaps).items()):
        nome = "conta2" if conta.rstrip("/").endswith(".claude-conta2") else "conta1"
        f5, f7 = c.get("five_hour") or {}, c.get("seven_day") or {}
        ts = max(f5.get("ts", 0), f7.get("ts", 0)) or None
        cota.add_row(Text(f"Claude {nome}", style="bold dark_orange"), cel("5h", f5.get("pct"), f5.get("reset")),
                     cel("7d", f7.get("pct"), f7.get("reset")), Text(f"dado de {idade(ts)}", style="grey50"))
    if not any(c for c in cotas_claude(snaps).values()):
        cota.add_row(Text("Claude", style="bold dark_orange"), Text("sem dado ainda", style="grey50"), Text(""), Text(""))
    cxrl = cx.get("rl") or {}
    cota.add_row(Text(f"ChatGPT {cxrl.get('plan_type') or ''} (codex)", style="bold green3"),
                 cel("5h", (cxrl.get("primary") or {}).get("used_percent"), (cxrl.get("primary") or {}).get("resets_at")),
                 cel("7d", (cxrl.get("secondary") or {}).get("used_percent"), (cxrl.get("secondary") or {}).get("resets_at")),
                 Text(f"dado de {idade(cx.get('rl_ts'))}" if cx.get("rl_ts") else "sem dado", style="grey50"))
    try:
        ag_c = json.loads((HOME / ".cache/agents-dash/agy-cota.json").read_text())
    except Exception:
        ag_c = {}
    for chave, rot in (("gemini", "Google agy · Gemini"), ("claude_gpt", "Google agy · Claude/GPT")):
        g = (ag_c.get("grupos") or {}).get(chave) or {}
        u5 = 100 - g["5h"]["restante"] if "5h" in g else None
        u7 = 100 - g["semana"]["restante"] if "semana" in g else None
        cota.add_row(Text(rot, style="bold steel_blue1"), cel("5h", u5, None, (g.get("5h") or {}).get("renova")),
                     cel("7d", u7, None, (g.get("semana") or {}).get("renova")),
                     Text(f"dado de {idade(ag_c.get('ts'))}" if ag_c else "sem dado", style="grey50"))

    # fila
    fila = Table(expand=True, box=None, header_style="bold grey70", pad_edge=False)
    for col in ("id", "agente", "status", "tarefa", "tempo"):
        fila.add_column(col)
    for t in orq["tarefas"][-8:]:
        cor_st = {"pronta": "green3", "andamento": "yellow3", "fila": "grey58", "cancelada": "red3"}[t["status"]]
        dur = idade(t["inicio"]) if t["status"] == "andamento" else (f"{int((t['fim'] - t['inicio']) // 60)}min" if t["fim"] and t["inicio"] else "")
        fila.add_row(t["id"], Text(t["agente"], style=COR.get(t["agente"], "grey70")), Text(t["status"], style=cor_st), corta(t["titulo"], 38), dur)
    if not orq["tarefas"]:
        fila.add_row("—", "", "", Text("nenhuma tarefa no .orq/", style="grey50"), "")

    # linha do tempo
    tl = Table.grid(padding=(0, 1))
    for e in orq["eventos"][-9:][::-1]:
        de, para = e.get("de", "?"), e.get("para", "?")
        tl.add_row(Text(time.strftime("%H:%M", time.localtime(e.get("ts", 0))), style="grey50"),
                   Text.assemble((de[:5], COR.get(de, "grey70")), (" → ", "grey50"), (para[:5], COR.get(para, "grey70"))),
                   Text(f"[{e.get('tarefa', '-')}] {e.get('tipo', '')}", style="bold" if e.get("tipo") in ("resultado", "aviso", "timeout") else "grey70"),
                   Text(corta(e.get("resumo", ""), 48), style="grey74"))
    if not orq["eventos"]:
        tl.add_row(Text("sem mensagens ainda", style="grey50"))

    # PRs / CI
    pr_t = Table.grid(padding=(0, 1))
    for pr in (prs or [])[:5]:
        checks = pr.get("statusCheckRollup") or []
        conc = [c.get("conclusion") or c.get("status") for c in checks]
        if any(x in ("FAILURE", "ERROR", "CANCELLED") for x in conc):
            ci = Text("✗ ci", style="red3")
        elif conc and all(x in ("SUCCESS", "SKIPPED", "NEUTRAL") for x in conc):
            ci = Text("✓ ci", style="green3")
        else:
            ci = Text("… ci", style="yellow3")
        pr_t.add_row(Text(f"#{pr['number']}", style="bold"), ci, Text(corta(pr["title"], 40), style="grey74"))
    if c_prs.erro:
        pr_t.add_row(Text(f"⚠ gh: {c_prs.erro}" + (" (lista abaixo desatualizada)" if prs else ""), style="yellow3"))
    if prs is None:
        pr_t.add_row(Text("carregando…" if not c_prs.erro else "sem dados ainda", style="grey50"))
    elif not prs:
        pr_t.add_row(Text("nenhum PR aberto", style="grey50"))

    # Project
    pj = Table.grid(padding=(0, 1))
    if proj and proj.get("itens") is not None:
        ordem = ["Em desenvolvimento", "Em análise", "Em staging", "Não começou"]
        itens = sorted((i for i in proj["itens"] if i.get("status") in ordem), key=lambda i: (ordem.index(i["status"]), i["content"]["number"]))
        for i in itens[:6]:
            cor = {"Em desenvolvimento": "yellow3", "Em análise": "steel_blue1", "Em staging": "magenta", "Não começou": "grey58"}[i["status"]]
            pj.add_row(Text(f"#{i['content']['number']}", style="bold"), Text(i["status"], style=cor), Text(corta(i["content"].get("title"), 34), style="grey74"))
    else:
        pj.add_row(Text((proj or {}).get("erro", "carregando…"), style="grey50"))

    # cabeçalho e rodapé
    cab = Text()
    cab.append(f" {sessao} ", style="bold black on yellow1")
    cab.append(f"  {raiz.name}  ", style="bold")
    cab.append(f"RAM {si['ram']:.1f}/{si['ram_t']:.1f} GiB  ", style="red3" if si["ram"] > 7 else "green3")
    if si["livre"] is not None:
        cab.append(f"C: {si['livre']:.0f} GB  ", style="grey70")
    cab.append("PG ● ligado" if si["pg"] else "PG ○ parado", style="green3" if si["pg"] else "grey58")
    cab.append(f"   {time.strftime('%H:%M:%S')}", style="grey50")
    rod = Text(" 1 claude · 2 codex · 3 agy · 4 logs (foca/amplia) · q sai   — controle tudo pelo ORQUESTRADOR", style="grey58")

    lay = Layout()
    n_cotas = len(cota.rows) + 2
    lay.split_column(Layout(cab, size=1), Layout(Panel(cota, title="[bold]cota de todos os planos (% usado)[/]", border_style="yellow3", padding=(0, 1)), size=n_cotas),
                     Layout(name="cards", size=7), Layout(name="meio", ratio=1), Layout(name="baixo", size=7), Layout(rod, size=1))
    lay["cards"].split_row(*[Layout(c) for c in cards])
    lay["meio"].split_row(Layout(Panel(fila, title="[bold]fila de tarefas[/]", border_style="grey42"), ratio=5),
                          Layout(Panel(tl, title="[bold]mensagens (orquestrador ⇄ agentes)[/]", border_style="grey42"), ratio=6))
    lay["baixo"].split_row(Layout(Panel(pr_t, title="[bold]PRs / CI[/]", border_style="grey42"), ratio=4),
                           Layout(Panel(pj, title=f"[bold]Project #{(proj or {}).get('num', '?')}[/]", border_style="grey42"), ratio=4))
    return lay


def main() -> None:
    sessao = sessao_alvo()
    caches: dict = {}
    fd = sys.stdin.fileno()
    antigo = termios.tcgetattr(fd) if sys.stdin.isatty() else None
    try:
        if antigo:
            tty.setcbreak(fd)
        with Live(render(sessao, caches), screen=True, auto_refresh=False) as live:
            prox = 0.0
            while True:
                if time.time() >= prox:
                    try:
                        live.update(render(sessao, caches), refresh=True)
                    except Exception as e:  # nunca derruba o painel por um dado estranho
                        live.update(Panel(Text(f"erro ao desenhar: {e}", style="red3")), refresh=True)
                    prox = time.time() + INTERVALO
                if antigo and select.select([sys.stdin], [], [], 0.2)[0]:
                    k = sys.stdin.read(1)
                    if k in ("q", "Q"):
                        break
                    papel = {"0": "painel", "1": "claude", "2": "codex", "3": "agy", "4": "logs"}.get(k)
                    if papel and os.environ.get("TMUX"):
                        subprocess.run([FOCUS, papel])
                        prox = 0.0
                elif not antigo:
                    time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        if antigo:
            termios.tcsetattr(fd, termios.TCSADRAIN, antigo)


if __name__ == "__main__":
    main()
