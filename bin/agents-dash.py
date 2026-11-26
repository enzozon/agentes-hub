#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["rich>=13"]
# ///
"""agents-dash — painel ao vivo da sessão tmux de agentes (claude | codex | agy | logs).

Lê só arquivos locais que os agentes já gravam (transcripts, rollouts, history) e o
snapshot da statusline do Claude. Nunca lê credenciais (.credentials.json, auth.json, tokens).

Teclas: 1 claude · 2 codex · 3 agy · 4 logs (foca e amplia o painel) · q sair
Uso: agents-dash [sessão]   (padrão: sessão tmux atual, senão crm-dev)
"""
from __future__ import annotations

import json
import os
import re
import select
import shutil
import sqlite3
import subprocess
import sys
import termios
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
CORES = {"claude": "dark_orange", "codex": "green3", "agy": "steel_blue1", "logs": "grey70"}
INTERVALO = 2.0
FOCUS = shutil.which("tmux-focus") or str(HOME / ".local/bin/tmux-focus")


# ---------------------------------------------------------------- utilidades
def sh(*args: str, timeout: float = 3) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""


def tail_lines(path: Path, max_bytes: int = 1_500_000) -> list[dict]:
    try:
        with path.open("rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    linhas = data.splitlines()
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
    s = int(time.time() - ts)
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}min"
    return f"{s // 3600}h{(s % 3600) // 60:02d}"


def ate(ts: float | None) -> str:
    if not ts:
        return ""
    s = int(ts - time.time())
    if s <= 0:
        return ""
    h, m = divmod(s // 60, 60)
    return f"reinicia em {h}h{m:02d}" if h < 48 else f"reinicia em {h // 24}d{h % 24}h"


def barra(pct: float | None, largura: int = 18) -> Text:
    if pct is None:
        return Text("·" * largura + "  n/d", style="grey50")
    pct = max(0.0, min(100.0, float(pct)))
    n = round(pct / 100 * largura)
    cor = "green3" if pct < 60 else "yellow3" if pct < 85 else "red3"
    t = Text("█" * n, style=cor)
    t.append("░" * (largura - n), style="grey30")
    t.append(f" {pct:4.0f}%", style=f"bold {cor}")
    return t


def corta(s: str, n: int) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def estado(ts: float | None, ocupado: bool) -> Text:
    if ocupado:
        return Text("● trabalhando", style="bold green3")
    if ts and time.time() - ts < 20:
        return Text("● ativo", style="green3")
    return Text("○ aguardando", style="grey58")


# ---------------------------------------------------------------- tmux
def sessao_alvo() -> str:
    if len(sys.argv) > 1:
        return sys.argv[1]
    if os.environ.get("TMUX"):
        s = sh("tmux", "display-message", "-p", "#S").strip()
        if s:
            return s
    return "crm-dev"


def paineis(sessao: str) -> dict[str, dict]:
    fmt = "#{@role}\t#{pane_id}\t#{pane_current_command}\t#{pane_current_path}\t#{pane_active}\t#{window_name}"
    out = {}
    for ln in sh("tmux", "list-panes", "-s", "-t", sessao, "-F", fmt).splitlines():
        p = ln.split("\t")
        if len(p) == 6 and p[0]:
            out[p[0]] = {"id": p[1], "cmd": p[2], "cwd": p[3], "active": p[4] == "1", "win": p[5]}
    return out


# ---------------------------------------------------------------- claude
def conta_claude() -> str:
    try:
        d = json.loads((HOME / ".claude.json").read_text())
        return (d.get("oauthAccount") or {}).get("emailAddress") or "?"
    except Exception:
        return "?"


def ferramenta(c: dict) -> str:
    inp = c.get("input") or {}
    alvo = inp.get("description") or inp.get("command") or inp.get("file_path") or inp.get("pattern") or inp.get("skill") or inp.get("prompt") or ""
    return f"{c.get('name', '?')}: {alvo}" if alvo else c.get("name", "?")


def dados_claude(cwd: str) -> dict:
    proj = HOME / ".claude/projects" / re.sub(r"[^A-Za-z0-9]", "-", cwd)
    arqs = sorted(proj.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True) if proj.is_dir() else []
    r: dict = {"email": conta_claude(), "arquivo": None}
    if not arqs:
        return r
    f = arqs[0]
    r["arquivo"] = f
    r["mtime"] = f.stat().st_mtime
    eventos = tail_lines(f)
    ferramentas, pendentes = [], {}
    for e in eventos:
        t = e.get("type")
        if t == "ai-title":
            r["titulo"] = e.get("aiTitle")
        elif t == "permission-mode":
            r["modo"] = e.get("permissionMode")
        elif t == "assistant":
            m = e.get("message") or {}
            r["modelo"] = m.get("model") or r.get("modelo")
            u = m.get("usage") or {}
            if u:
                r["ctx_tokens"] = (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0)
                r["out_total"] = r.get("out_total", 0) + (u.get("output_tokens") or 0)
            for c in m.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_use":
                    ferramentas.append((e.get("timestamp"), ferramenta(c)))
                    pendentes[c.get("id")] = ferramenta(c)
        elif t == "user":
            for c in (e.get("message") or {}).get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_result":
                    pendentes.pop(c.get("tool_use_id"), None)
    r["ferramentas"] = ferramentas[-6:]
    r["rodando"] = list(pendentes.values())[-1] if pendentes else None
    # snapshot da statusline (limites do plano)
    snap = HOME / ".cache/agents-dash/claude" / f"{f.stem}.json"
    try:
        r["status"] = json.loads(snap.read_text())
    except Exception:
        r["status"] = None
    # subagentes
    subs = []
    sd = f.with_suffix("") / "subagents"
    for meta in sorted(sd.glob("*.meta.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:6] if sd.is_dir() else []:
        try:
            m = json.loads(meta.read_text())
        except Exception:
            continue
        log = meta.with_name(meta.name.replace(".meta.json", ".jsonl"))
        ult = None
        for e in tail_lines(log, 200_000)[::-1]:
            for c in (e.get("message") or {}).get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_use":
                    ult = ferramenta(c)
                    break
            if ult:
                break
        subs.append({"tipo": m.get("agentType"), "desc": m.get("description"), "fim": m.get("finished"),
                     "modelo": m.get("model"), "ult": ult, "mtime": log.stat().st_mtime if log.exists() else meta.stat().st_mtime})
    r["subagentes"] = subs
    return r


# ---------------------------------------------------------------- codex
CMD_RE = re.compile(r"""cmd:\s*[`"']([^`"']{3,200})""")


def dados_codex(desde: float) -> list[dict]:
    base = HOME / ".codex/sessions"
    arqs = [p for p in base.rglob("rollout-*.jsonl") if p.stat().st_mtime >= desde] if base.is_dir() else []
    sessoes = []
    for f in sorted(arqs, key=lambda p: p.stat().st_mtime, reverse=True)[:6]:
        s: dict = {"arquivo": f, "mtime": f.stat().st_mtime, "cmds": [], "ocupado": False}
        for e in tail_lines(f):
            p = e.get("payload") or {}
            t, pt = e.get("type"), p.get("type")
            if t == "session_meta":
                s["cwd"], s["origem"] = p.get("cwd"), p.get("originator")
            elif t == "turn_context":
                s["modelo"] = p.get("model")
            elif pt == "token_count":
                s["rl"] = p.get("rate_limits") or s.get("rl")
                info = p.get("info") or {}
                s["total"] = (info.get("total_token_usage") or {}).get("total_tokens")
                s["ctx"] = (info.get("last_token_usage") or {}).get("input_tokens")
                s["janela"] = info.get("model_context_window")
            elif pt == "task_started":
                s["ocupado"] = True
            elif pt == "task_complete":
                s["ocupado"] = False
            elif pt in ("custom_tool_call", "function_call"):
                txt = p.get("input") or p.get("arguments") or ""
                achados = CMD_RE.findall(str(txt))
                s["cmds"].append(achados[0] if achados else p.get("name", "?"))
            elif pt == "message" and p.get("role") == "user":
                for c in p.get("content") or []:
                    if isinstance(c, dict) and c.get("type") == "input_text" and not str(c.get("text", "")).lstrip().startswith(("<", "# AGENTS.md")):
                        s["pedido"] = c.get("text")
        sessoes.append(s)
    return sessoes


# ---------------------------------------------------------------- agy
def dados_agy(cwd: str, raiz: Path) -> dict:
    base = HOME / ".gemini/antigravity-cli"
    r: dict = {"pedidos": [], "tarefas": []}
    for e in tail_lines(base / "history.jsonl", 300_000):
        if e.get("workspace") == cwd:
            r["pedidos"].append((e.get("timestamp", 0) / 1000, e.get("display", "")))
    r["pedidos"] = r["pedidos"][-4:]
    convs = sorted((base / "conversations").glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True) if (base / "conversations").is_dir() else []
    if convs:
        r["mtime"] = convs[0].stat().st_mtime
        try:
            con = sqlite3.connect(f"file:{convs[0]}?mode=ro", uri=True, timeout=0.5)
            r["passos"] = con.execute("select count(*) from steps").fetchone()[0]
            con.close()
        except Exception:
            pass
    td = raiz / ".tasks"
    for md in sorted(td.glob("*.md")) if td.is_dir() else []:
        done = md.with_suffix(".done")
        r["tarefas"].append({"id": md.stem, "feita": done.exists() and done.stat().st_size > 0,
                             "mtime": (done if done.exists() else md).stat().st_mtime})
    return r


# ---------------------------------------------------------------- sistema
def dados_sistema(raiz: Path) -> dict:
    mem = {}
    try:
        for ln in Path("/proc/meminfo").read_text().splitlines():
            k, v = ln.split(":", 1)
            mem[k] = int(v.split()[0])
    except Exception:
        pass
    total, disp = mem.get("MemTotal", 1), mem.get("MemAvailable", 0)
    try:
        du = shutil.disk_usage("/mnt/c")
        livre_c = du.free / 1e9
    except OSError:
        livre_c = None
    pg = (HOME / ".local/run/postgresql/.s.PGSQL.5432").exists()
    wts = []
    for bloco in sh("git", "-C", str(raiz), "worktree", "list", "--porcelain").split("\n\n"):
        cam = re.search(r"^worktree (.+)$", bloco, re.M)
        br = re.search(r"^branch refs/heads/(.+)$", bloco, re.M)
        if cam:
            wts.append((cam.group(1), br.group(1) if br else "(detached)"))
    bancos = sh(shutil.which("wt-db") or str(HOME / "claude-config/bin/wt-db"), "list").split() if pg else []
    return {"ram_usada": (total - disp) / 1048576, "ram_total": total / 1048576, "livre_c": livre_c,
            "pg": pg, "worktrees": wts, "bancos": bancos}


# ---------------------------------------------------------------- render
def card(titulo: str, cor: str, corpo, pane: dict | None, tecla: str) -> Panel:
    sub = f"[{cor}]tecla {tecla}[/]  " + (f"[grey58]{pane['cmd']}[/]" if pane else "[red3]painel ausente[/]")
    if pane and pane["active"]:
        sub += "  [bold yellow]● em foco[/]"
    return Panel(corpo, title=f"[bold black on {cor}] {titulo} [/]", subtitle=sub, border_style=cor, padding=(0, 1))


def render(sessao: str) -> Layout:
    pn = paineis(sessao)
    cwd = (pn.get("claude") or pn.get("logs") or {}).get("cwd") or os.getcwd()
    raiz = Path(sh("git", "-C", cwd, "rev-parse", "--show-toplevel").strip() or cwd)
    c = dados_claude((pn.get("claude") or {}).get("cwd") or cwd)
    cx = dados_codex(time.time() - 6 * 3600)
    ag = dados_agy((pn.get("agy") or {}).get("cwd") or cwd, raiz)
    si = dados_sistema(raiz)

    # ---- claude
    st = c.get("status") or {}
    rl = st.get("rate_limits") or {}
    t = Table.grid(padding=(0, 1))
    t.add_column(style="grey70", width=9)
    t.add_column()
    t.add_row("conta", Text(f"{c['email']}", style="bold"))
    t.add_row("estado", estado(c.get("mtime"), bool(c.get("rodando"))))
    t.add_row("modelo", Text(f"{c.get('modelo') or '?'}  modo={c.get('modo') or '?'}"))
    if c.get("titulo"):
        t.add_row("sessão", Text(corta(c["titulo"], 60), style="italic"))
    t.add_row("5 h", Group(barra((rl.get("five_hour") or {}).get("used_percentage")), Text(ate((rl.get("five_hour") or {}).get("resets_at")), style="grey50")))
    t.add_row("semana", Group(barra((rl.get("seven_day") or {}).get("used_percentage")), Text(ate((rl.get("seven_day") or {}).get("resets_at")), style="grey50")))
    t.add_row("contexto", barra((st.get("context_window") or {}).get("used_percentage")) if st else Text(f"{(c.get('ctx_tokens') or 0):,} tokens".replace(",", "."), style="grey70"))
    if st.get("cost"):
        t.add_row("custo est.", Text(f"US$ {st['cost'].get('total_cost_usd', 0):.2f} (equivalente API)", style="grey58"))
    if not st:
        t.add_row("", Text("limites aparecem após a 1ª resposta com a statusline ativa", style="grey50"))
    if c.get("rodando"):
        t.add_row("agora", Text(corta(c["rodando"], 60), style="bold green3"))
    for _ts, f in c.get("ferramentas", [])[::-1][:5]:
        t.add_row("", Text("› " + corta(f, 62), style="grey74"))
    claude_card = card("CLAUDE", CORES["claude"], t, pn.get("claude"), "1")

    # ---- codex
    rows = []
    rl_cx = next((s.get("rl") for s in cx if s.get("rl")), None) or {}
    g = Table.grid(padding=(0, 1))
    g.add_column(style="grey70", width=9)
    g.add_column()
    g.add_row("plano", Text(f"ChatGPT {rl_cx.get('plan_type') or '?'}", style="bold"))
    g.add_row("5 h", Group(barra((rl_cx.get("primary") or {}).get("used_percent")), Text(ate((rl_cx.get("primary") or {}).get("resets_at")), style="grey50")))
    g.add_row("semana", Group(barra((rl_cx.get("secondary") or {}).get("used_percent")), Text(ate((rl_cx.get("secondary") or {}).get("resets_at")), style="grey50")))
    rows.append(g)
    for s in cx[:4]:
        via = "via plugin (Claude)" if s.get("origem") == "Claude Code" else "painel/CLI"
        cab = Text()
        cab.append_text(estado(s.get("mtime"), s.get("ocupado")))
        cab.append(f"  {Path(s.get('cwd') or '?').name}", style="bold")
        cab.append(f"  {via} · {s.get('modelo') or '?'} · {idade(s.get('mtime'))}", style="grey58")
        rows.append(cab)
        if s.get("janela") and s.get("ctx"):
            rows.append(Group(Text("   contexto ", style="grey58"), barra(100 * s["ctx"] / s["janela"], 12)))
        if s.get("pedido"):
            rows.append(Text("   pedido: " + corta(s["pedido"], 58), style="grey74"))
        for cmd in s["cmds"][-2:]:
            rows.append(Text("   › " + corta(cmd, 60), style="grey70"))
    if not cx:
        rows.append(Text("nenhuma sessão nas últimas 6 h", style="grey50"))
    codex_card = card("CODEX", CORES["codex"], Group(*rows), pn.get("codex"), "2")

    # ---- agy
    a = Table.grid(padding=(0, 1))
    a.add_column(style="grey70", width=9)
    a.add_column()
    a.add_row("estado", estado(ag.get("mtime"), False))
    a.add_row("uso", Text("n/d em arquivo — rode /usage no painel agy (tecla 3)", style="grey50"))
    if ag.get("passos") is not None:
        a.add_row("conversa", Text(f"{ag['passos']} passos · atualizada há {idade(ag.get('mtime'))}"))
    for ts, p in ag["pedidos"][::-1]:
        a.add_row(idade(ts), Text(corta(p, 60), style="grey74"))
    for tk in ag["tarefas"]:
        a.add_row(tk["id"], Text("✔ .done entregue" if tk["feita"] else "… aguardando .done", style="green3" if tk["feita"] else "yellow3"))
    agy_card = card("AGY", CORES["agy"], a, pn.get("agy"), "3")

    # ---- subagentes + worktrees
    sub = Table(expand=True, box=None, header_style="bold grey70", pad_edge=False)
    sub.add_column("subagente (Claude)")
    sub.add_column("tarefa")
    sub.add_column("estado", width=12)
    sub.add_column("última ação")
    for s in c.get("subagentes", []):
        sub.add_row(Text(s["tipo"] or "?", style="dark_orange"), corta(s["desc"] or "", 34),
                    Text("✔ fim" if s["fim"] else "● rodando", style="grey58" if s["fim"] else "bold green3"),
                    Text(corta(s["ult"] or "—", 44), style="grey70"))
    if not c.get("subagentes"):
        sub.add_row(Text("nenhum nesta sessão", style="grey50"), "", "", "")
    wt = Table(expand=True, box=None, header_style="bold grey70", pad_edge=False)
    wt.add_column("worktree")
    wt.add_column("branch")
    for cam, br in si["worktrees"]:
        wt.add_row(Path(cam).name, Text(br, style="steel_blue1"))
    baixo = Layout()
    baixo.split_row(
        Layout(Panel(sub, title="[bold]subagentes e jobs[/]", border_style="grey42"), ratio=3),
        Layout(Panel(Group(wt, Text(""), Text("bancos wt-db: " + (", ".join(si["bancos"]) or "—"), style="grey70")),
                     title="[bold]worktrees[/]", border_style="grey42"), ratio=2),
    )

    # ---- cabeçalho
    cab = Text()
    cab.append(f" {sessao} ", style="bold black on yellow")
    cab.append(f"  {raiz}  ", style="grey70")
    cab.append(f"RAM WSL {si['ram_usada']:.1f}/{si['ram_total']:.1f} GiB  ", style="red3" if si["ram_usada"] > 7 else "green3")
    if si["livre_c"] is not None:
        cab.append(f"C: {si['livre_c']:.0f} GB livres  ", style="grey70")
    cab.append("Postgres ● ligado" if si["pg"] else "Postgres ○ parado", style="green3" if si["pg"] else "grey58")
    cab.append(f"   {time.strftime('%H:%M:%S')}", style="grey50")
    rod = Text(" 1 claude · 2 codex · 3 agy · 4 logs  (foca/amplia; de novo volta à grade)   ·   Alt+0 volta aqui   ·   q sai", style="grey58")

    lay = Layout()
    lay.split_column(Layout(cab, size=1), Layout(name="cards", ratio=3), Layout(baixo, ratio=1, minimum_size=7), Layout(rod, size=1))
    lay["cards"].split_row(Layout(claude_card), Layout(codex_card), Layout(agy_card))
    return lay


def main() -> None:
    sessao = sessao_alvo()
    fd = sys.stdin.fileno()
    antigo = termios.tcgetattr(fd) if sys.stdin.isatty() else None
    try:
        if antigo:
            tty.setcbreak(fd)
        with Live(render(sessao), screen=True, auto_refresh=False) as live:
            prox = 0.0
            while True:
                if time.time() >= prox:
                    live.update(render(sessao), refresh=True)
                    prox = time.time() + INTERVALO
                if antigo and select.select([sys.stdin], [], [], 0.2)[0]:
                    k = sys.stdin.read(1)
                    if k in ("q", "Q"):
                        break
                    papel = {"1": "claude", "2": "codex", "3": "agy", "4": "logs"}.get(k)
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
