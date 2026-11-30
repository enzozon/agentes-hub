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
import time
import tty
from pathlib import Path

from rich.console import Group
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

INTERVALO = 2.0
FOCUS = shutil.which("tmux-focus") or str(Path.home() / ".local/bin/tmux-focus")
ESPERA_RE = re.compile(r"Do you want|Allow (this|command)|Approve|approval|\(y/n\)|❯ 1\.|Yes, allow|Esc to cancel|permission", re.I)

from cockpit_lib import (  # noqa: E402
    COR, HOME, Cache, ate, barra, corta, cotas_claude, dados_claude, dados_codex, dados_orq, dados_sistema,
    gh_project, gh_prs, idade, paineis, sessao_alvo, sh, snapshots, tail_json, tarefa_atual, tela,
)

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
