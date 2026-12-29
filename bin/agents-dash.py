#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["rich>=13", "textual>=8.2,<9"]
# ///
"""agents-dash — painel ao vivo do orquestrador e dos executores (claude, claude2, codex, agy, agy2).

Mostra: semáforo, tarefa atual, contexto e última ação de cada agente; cota das contas (com idade do dado
e reset); fila de tarefas e linha do tempo de mensagens do .orq/; PRs/CI; cards do Project; subagentes.
Lê só arquivos locais e o gh (cache). Nunca lê credenciais.

Teclas: 1-6 abas · Tab/Shift+Tab · j/k PgUp/PgDn rolam · q sai (Alt+1..4 agentes · Alt+7 claude2 · Alt+5 logs · Alt+6 dia)
      (modo --dia: r refaz o resumo)
Uso: agents-dash [sessão] [--dia]   (padrão: sessão tmux atual, senão crm-dev)
"""
from __future__ import annotations

import json
from datetime import datetime
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from textual.app import App, ComposeResult
from textual import work
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.widgets import Static, TabbedContent, TabPane

INTERVALO = 2.0
# Pedido de permissão real (menu de aprovação). Sem "esc to cancel": é o rodapé do agy trabalhando.
ESPERA_RE = re.compile(r"Do you want to|Would you like to|Allow (this|command)|Approve (this|command)|\(y/n\)|[❯›>] ?1\. (Yes|Allow)|Yes, allow", re.I)

from cockpit_lib import (  # noqa: E402
    AGY2_MODELO, COR, DIA_JSON, HOME, RESUMO_JSON, Cache, ate, barra, cotas_claude, dados_claude, dados_codex, dados_orq, dados_sistema,
    ctx_pct, gh_project, gh_prs_painel, idade, paineis, sessao_alvo, sh, snapshots, tail_json, tarefa_atual, tela,
)
import orq_limite  # noqa: E402

# ---------------------------------------------------------------- render
SEMAFORO = {"trabalhando": ("●", "bold green3"), "esperando você": ("●", "bold yellow1 blink"), "ocioso": ("○", "grey58"),
            "erro": ("●", "bold red3"), "ausente": ("✕", "red3"), "sem cota": ("◐", "bold red3")}


TRABALHANDO_RE = re.compile(r"esc to (interr|canc)", re.I)


def semaforo(pane: dict | None, ocupado: bool, mtime: float | None, erro: bool = False) -> str:
    if not pane:
        return "ausente"
    # só o rodapé: o texto da tarefa/saída mais acima pode citar "permission", "approve" etc.
    rodape = "\n".join([ln for ln in tela(pane).splitlines() if ln.strip()][-12:])
    if ESPERA_RE.search(rodape):
        return "esperando você"
    if erro:
        return "erro"
    # rodapé "esc to interrupt/cancel" = trabalhando, mesmo pensando sem ferramenta pendente; painel estreito corta o texto
    if ocupado or (mtime and time.time() - mtime < 15) or TRABALHANDO_RE.search(rodape):
        return "trabalhando"
    return "ocioso"


def sem_cota(papel: str, orq: dict, limites: dict, agora: datetime | None = None) -> tuple[str, Text] | None:
    """Agente com cota bloqueada (.orq/limites.json): rótulo da volta da cota e a situação da tarefa dele."""
    e = limites.get(papel) or {}
    volta = orq_limite._dt(e.get("volta"))
    agora = agora or datetime.now().astimezone()
    if not (volta and volta > agora):
        return None
    rotulo = f"sem cota até {orq_limite.formata_volta(volta, agora)}"
    t = tarefa_atual(orq, papel)
    if t:
        return rotulo, Text(f"{t['id']} · {t['titulo']} · aguardando cota", style="bold yellow3")
    desde = orq_limite._dt(e.get("desde"))
    for ev in reversed(orq["eventos"]):  # repasse feito depois do bloqueio (orq-wait ou agentes-vigia)
        m = re.fullmatch(rf"(\S+): {re.escape(papel)} → (\S+)", ev.get("resumo", ""))
        if ev.get("tipo") == "fallback" and m and (not desde or ev.get("ts", 0) >= desde.timestamp()):
            return rotulo, Text(f"{m[1]} · repassada → {m[2]}", style="grey62")
    return rotulo, linha_tarefa(None)


def linha_distribuicao(orq_dir: Path, agora: float) -> Text:
    """O vigia regrava .orq/distribuicao.json a cada rodada; arquivo velho = distribuição desligada."""
    d = le_json(orq_dir / "distribuicao.json") or {}
    if agora - (d.get("ts") or 0) > 300:
        return Text("distribuição automática: desligada", style="grey50")
    linha = Text("distribuição automática: ligada", style="green3")
    if u := d.get("ultimo"):
        linha.append(f" · {time.strftime('%H:%M', time.localtime(u['ts']))} {u['resumo']}", style="bold")
    for p in d.get("prontas") or []:
        linha.append(f"\n  na fila {p['id']}: {p['espera']}", style="yellow3")
    return linha


def card(nome: str, papel: str, estado: str, linhas: list, pane: dict | None, tecla: str, rotulo: str | None = None) -> Panel:
    ic, st = SEMAFORO[estado]
    titulo = Text()
    titulo.append(f" {nome} ", style=f"bold black on {COR[papel]}")
    titulo.append(f" {ic} {rotulo or estado} ", style=st)
    sub = f"[grey58]{tecla}[/]" + ("  [bold yellow]● em foco[/]" if pane and pane["active"] else "")
    return Panel(Group(*linhas), title=titulo, title_align="left", subtitle=sub, subtitle_align="right", border_style=COR[papel], padding=(0, 1))


def linha_tarefa(t: dict | None) -> Text:
    if not t:
        return Text("sem tarefa", style="grey50")
    return Text(f"{t['id']} · {t['titulo']} · {idade(t['inicio'])}", style="bold")


def cabecalho(sessao: str, raiz: Path, si: dict) -> Text:
    cab = Text()
    cab.append(f" {sessao} ", style="bold black on yellow1")
    cab.append(f"  {raiz.name}  ", style="bold")
    cab.append(f"RAM {si['ram']:.1f}/{si['ram_t']:.1f} GiB  ", style="red3" if si["ram"] > 7 else "green3")
    if si["livre"] is not None:
        cab.append(f"C: {si['livre']:.0f} GB  ", style="grey70")
    cab.append("PG ● ligado" if si["pg"] else "PG ○ parado", style="green3" if si["pg"] else "grey58")
    cab.append(f"   {time.strftime('%H:%M:%S')}", style="grey50")
    return cab


def bloco_agentes(pn: dict, por_nome: dict, orq: dict, cx: dict, raiz: Path) -> Group:
    """Cards um embaixo do outro; o texto quebra linha (sem truncar)."""
    cards = [linha_distribuicao(raiz / ".orq", time.time())]
    try:
        limites = orq_limite._ler(raiz / ".orq")
    except orq_limite.LimitesInvalidos:
        limites = {}
        cards.append(Text("cota ilegível (.orq/limites.json)", style="bold red3"))
    snap_orq = por_nome.get("orquestrador") or {}
    acc_orq = str(snap_orq.get("_account_dir") or "").rstrip("/")
    if pn.get("orquestrador"):
        n_conta_orq = orq_limite.conta_orquestrador(HOME)
    else:
        n_conta_orq = 2 if acc_orq.endswith(".claude-conta2") else (1 if acc_orq else orq_limite.conta_orquestrador(HOME))
    for nome, papel, tecla, chave in ((f"ORQUESTRADOR (conta {n_conta_orq})", "orquestrador", "janela à esquerda", "orquestrador"),
                                      ("CLAUDE executor", "claude", "Alt+1", "executor"),
                                      ("CLAUDE2 executor (conta 2)", "claude2", "Alt+7", "executor2")):
        c = dados_claude(por_nome.get(chave))
        snap = c.get("snap") or {}
        ctx = ctx_pct((snap.get("context_window") or {}).get("total_input_tokens"))
        pane = pn.get(papel)
        est = semaforo(pane, bool(c.get("rodando")), c.get("mtime"))
        n_and = len([t for t in orq["tarefas"] if t["status"] == "andamento"])
        n_fila = len([t for t in orq["tarefas"] if t["status"] == "fila"])
        ls = [Text.assemble(("tarefa  ", "grey58"), linha_tarefa(tarefa_atual(orq, papel)) if papel != "orquestrador" else Text(f"{n_and} em andamento · {n_fila} na fila", style="bold")),
              Text.assemble(("contexto ", "grey58"), barra(ctx, 12, (70, 85)))]
        ls.append(Text("› " + c["rodando"], style="green3") if c.get("rodando") else Text("› " + (c.get("ultimas") or ["—"])[-1], style="grey62"))
        if not snap:
            ls.append(Text("sessão ainda sem resposta", style="grey50"))
        subs = c.get("subagentes") or []
        if subs:
            ls.append(Text("subagentes", style="grey58"))
            for sa in subs:
                ls.append(Text(f"  {'✓' if sa.get('fim') else '…'} {sa.get('tipo', '?')} · {sa.get('desc', '')}" + (" (terminou)" if sa.get("fim") else ""), style="grey74"))
        elif papel != "orquestrador":
            ls.append(Text("subagentes: nenhum", style="grey50"))
        sc = sem_cota(papel, orq, limites)
        if sc:
            ls[0] = Text.assemble(("tarefa  ", "grey58"), sc[1])
        cards.append(card(nome, papel, "sem cota" if sc else est, ls, pane, tecla, sc and sc[0]))
    s = cx.get("painel") or {}
    pane = pn.get("codex")
    sc = sem_cota("codex", orq, limites)
    cards.append(card("CODEX", "codex", "sem cota" if sc else semaforo(pane, s.get("ocupado", False), s.get("mtime")), [
        Text.assemble(("tarefa  ", "grey58"), sc[1] if sc else linha_tarefa(tarefa_atual(orq, "codex"))),
        Text.assemble(("contexto ", "grey58"), barra(s.get("ctx"), 12, (70, 85))),
        Text("› " + (s.get("cmds") or ["—"])[-1], style="grey62"),
        Text("subagentes n/d (provedor não expõe)", style="grey50"),
    ], pane, "Alt+2", sc and sc[0]))
    hist = [e for e in tail_json(HOME / ".gemini/antigravity-cli/history.jsonl", 200_000) if str(e.get("workspace", "")).startswith(str(raiz))]
    ult_agy = hist[-1].get("timestamp", 0) / 1000 if hist else None  # histórico único das duas instâncias do agy
    for nome, papel, tecla, extra in (("AGY", "agy", "Alt+3", None), ("AGY2", "agy2", "Alt+4", f"modelo {AGY2_MODELO} · cota Claude/GPT da conta Google do agy")):
        pane, t = pn.get(papel), tarefa_atual(orq, papel)
        sc = sem_cota(papel, orq, limites)
        ls = [Text.assemble(("tarefa  ", "grey58"), sc[1] if sc else linha_tarefa(t)),
              Text.assemble(("contexto ", "grey58"), Text("n/d (agy não expõe) · /clear a cada tarefa", style="grey50"))]
        if extra:
            ls.append(Text(extra, style="grey70"))
        ls += [Text("› " + (hist[-1].get("display") if hist else "—"), style="grey62"), Text("subagentes n/d (provedor não expõe)", style="grey50")]
        est = "sem cota" if sc else semaforo(pane, t is not None, ult_agy if papel == "agy" or t else None)
        cards.append(card(nome, papel, est, ls, pane, tecla, sc and sc[0]))
    return Group(*cards)


def quando(ts: float | None) -> str:
    return time.strftime("%d/%m %H:%M", time.localtime(ts)) if ts else ""


def bloco_fila(orq: dict) -> Table:
    fila = Table(expand=True, box=None, header_style="bold grey70", pad_edge=False)
    for col in ("quando", "id", "agente", "status", "tarefa", "tempo"):
        fila.add_column(col, overflow="fold", no_wrap=col == "quando")
    # mais recente em cima: início do envio ou, sem ele, quando o pedido foi escrito
    for t in sorted(orq["tarefas"], key=lambda t: t.get("inicio") or t.get("criada") or 0, reverse=True):
        cor_st = {"pronta": "green3", "andamento": "yellow3", "fila": "grey58", "cancelada": "red3"}.get(t["status"], "grey58")
        dur = idade(t["inicio"]) if t["status"] == "andamento" else (f"{int((t['fim'] - t['inicio']) // 60)}min" if t["fim"] and t["inicio"] else "")
        fila.add_row(Text(quando(t.get("inicio") or t.get("criada")), style="grey50"), t["id"], Text(t["agente"], style=COR.get(t["agente"], "grey70")), Text(t["status"], style=cor_st), t["titulo"], dur)
    if not orq["tarefas"]:
        fila.add_row("", "—", "", "", Text("nenhuma tarefa no .orq/", style="grey50"), "")
    return fila


def bloco_mensagens(orq: dict) -> Table:
    tl = Table.grid(padding=(0, 1))
    for e in sorted(orq["eventos"], key=lambda e: e.get("ts", 0), reverse=True)[:300]:
        de, para = e.get("de", "?"), e.get("para", "?")
        tl.add_row(Text(quando(e.get("ts")), style="grey50"),
                   Text.assemble((de, COR.get(de, "grey70")), (" → ", "grey50"), (para, COR.get(para, "grey70"))),
                   Text(f"[{e.get('tarefa', '-')}] {e.get('tipo', '')}", style="bold" if e.get("tipo") in ("resultado", "aviso", "timeout") else "grey70"),
                   Text(e.get("resumo", ""), style="grey74"))
    if not orq["eventos"]:
        tl.add_row(Text("sem mensagens ainda", style="grey50"))
    return tl


def ci_pr(pr: dict) -> Text:
    conc = [c.get("conclusion") or c.get("status") or c.get("state") for c in pr.get("statusCheckRollup") or []]
    if any(x in ("FAILURE", "ERROR", "CANCELLED", "TIMED_OUT") for x in conc):
        return Text("✗ ci", style="red3")
    if conc and all(x in ("SUCCESS", "SKIPPED", "NEUTRAL") for x in conc):
        return Text("✓ ci", style="green3")
    return Text("… ci" if conc else "– ci", style="yellow3" if conc else "grey50")


def _iso(ts: str | None) -> float | None:
    try:
        return datetime.fromisoformat((ts or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def bloco_prs(prs: dict | None, erro: str | None) -> Table:
    def autor(pr: dict) -> str:
        login = (pr.get("author") or {}).get("login")
        return f"  @{login}" if login else ""

    pr_t = Table.grid(padding=(0, 1))
    if prs is None:
        pr_t.add_row(Text(f"⚠ gh: {erro}" if erro else "carregando…", style="yellow3" if erro else "grey50"))
        return pr_t
    abertos, mesclados = prs.get("abertos") or [], prs.get("mesclados") or []
    cis = [ci_pr(p).plain[0] for p in abertos]
    hoje = time.strftime("%d/%m")
    m_hoje = sum(1 for p in mesclados if quando(_iso(p.get("closedAt"))).startswith(hoje))
    pr_t.add_row(Text.assemble((f"{len(abertos)} aberto(s)", "bold"), (f"  ✓{cis.count('✓')} ✗{cis.count('✗')} …{cis.count('…')}", "grey70"),
                               (f"  ·  {m_hoje} mesclado(s) hoje", "grey70")))
    if erro:
        pr_t.add_row(Text(f"⚠ gh: {erro} (lista abaixo desatualizada)", style="yellow3"))
    pr_t.add_row(Text(""))
    pr_t.add_row(Text("Abertos", style="bold grey70"))
    for p in abertos:
        pr_t.add_row(Text.assemble((f"{p['repo']} ", "grey58"), (f"#{p['number']}", "bold"), "  ", ci_pr(p),
                                   (" rascunho" if p.get("isDraft") else "", "grey50"), (autor(p), "grey58"),
                                   (f"  {p['title']}", "grey74"),
                                   (f"  {quando(_iso(p.get('updatedAt')))}", "grey50")))
    if not abertos:
        pr_t.add_row(Text("nenhum PR aberto", style="grey50"))
    pr_t.add_row(Text(""))
    pr_t.add_row(Text("Mesclados recentes", style="bold grey70"))
    for p in mesclados:
        pr_t.add_row(Text.assemble((f"{quando(_iso(p.get('closedAt')))}  ", "grey50"), (f"{p['repo']} ", "grey58"),
                                   (f"#{p['number']}", "bold"), (autor(p), "grey58"), (f"  {p['title']}", "grey74")))
    if not mesclados:
        pr_t.add_row(Text("nenhum", style="grey50"))
    return pr_t


def bloco_project(proj: dict | None, erro: str | None = None) -> Table:
    pj = Table.grid(padding=(0, 1))
    if erro:
        pj.add_row(Text(f"⚠ gh: {erro}" + (" (lista abaixo desatualizada)" if proj else ""), style="yellow3"))
    if proj and proj.get("itens") is not None:
        ordem = ["Em desenvolvimento", "Em análise", "Em staging", "Não começou"]
        cores = {"Em desenvolvimento": "yellow3", "Em análise": "steel_blue1", "Em staging": "magenta", "Não começou": "grey58"}
        itens = sorted((i for i in proj["itens"] if i.get("status") in ordem), key=lambda i: (ordem.index(i["status"]), i["content"]["number"]))
        for i in itens:
            pj.add_row(Text(f"#{i['content']['number']}", style="bold"), Text(i["status"], style=cores[i["status"]]), Text(i["content"].get("title") or "", style="grey74"))
        if not itens:
            pj.add_row(Text("nenhum item aberto", style="grey50"))
    else:
        pj.add_row(Text((proj or {}).get("erro", "carregando…"), style="grey50"))
    return pj


def bloco_cotas(snaps: list, cx: dict, agy: dict) -> Table:
    cota = Table.grid(padding=(0, 1), expand=True)
    for col in ("plano", "5h", "semana", "idade"):
        cota.add_column(col, no_wrap=False)

    agora = datetime.fromtimestamp(time.time()).astimezone()

    def cel(rotulo: str, pct, reset, renova: str | None = None) -> Text:
        if reset and reset <= agora.timestamp():
            pct = 0.0
        t2 = Text(f"{rotulo} ", style="grey58")
        t2.append_text(barra(pct, 10))
        quando = renova or (ate(reset, agora) if reset else "")
        if quando:
            t2.append(f" ↻{quando.replace('reinicia em ', '')}", style="grey50")
        return t2

    cc = cotas_claude(snaps)
    for conta, c in sorted(cc.items()):
        nome = "conta2" if conta.rstrip("/").endswith(".claude-conta2") else "conta1"
        f5, f7 = c.get("five_hour") or {}, c.get("seven_day") or {}
        ts = max(f5.get("ts", 0), f7.get("ts", 0)) or None
        cota.add_row(Text(f"Claude {nome}", style="bold dark_orange"), cel("5h", f5.get("pct"), f5.get("reset")),
                     cel("7d", f7.get("pct"), f7.get("reset")), Text(f"dado de {idade(ts)}", style="grey50"))
    if not any(cc.values()):
        cota.add_row(Text("Claude", style="bold dark_orange"), Text("sem dado ainda", style="grey50"), Text(""), Text(""))
    cxrl = cx.get("rl") or {}
    cota.add_row(Text(f"ChatGPT {cxrl.get('plan_type') or ''} (codex)", style="bold green3"),
                 cel("5h", (cxrl.get("primary") or {}).get("used_percent"), (cxrl.get("primary") or {}).get("resets_at")),
                 cel("7d", (cxrl.get("secondary") or {}).get("used_percent"), (cxrl.get("secondary") or {}).get("resets_at")),
                 Text(f"dado de {idade(cx.get('rl_ts'))}" if cx.get("rl_ts") else "sem dado", style="grey50"))
    for chave, rot in (("gemini", "Google agy · Gemini"), ("claude_gpt", "Google agy · Claude/GPT (agy2)")):
        g = (agy.get("grupos") or {}).get(chave) or {}
        u5 = 100 - g["5h"]["restante"] if "5h" in g else None
        u7 = 100 - g["semana"]["restante"] if "semana" in g else None
        g5, g7 = g.get("5h") or {}, g.get("semana") or {}
        cota.add_row(Text(rot, style="bold steel_blue1"), cel("5h", u5, g5.get("reset"), None if g5.get("reset") else g5.get("renova")),
                     cel("7d", u7, g7.get("reset"), None if g7.get("reset") else g7.get("renova")),
                     Text(f"dado de {idade(agy.get('ts'))}" if agy else "sem dado", style="grey50"))
    return cota


# ---------------------------------------------------------------- dia
DIAS_SEMANA = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")  # fixo: não depende do locale do sistema


def le_json(caminho: Path) -> dict | None:
    try:
        d = json.loads(caminho.read_text())
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def bloco_dia(dia: dict | None, resumo: dict | None, agora: float) -> Group | Text:
    try:  # JSON de tipo errado nunca derruba o app
        return _bloco_dia(dia, resumo, agora)
    except Exception as e:
        return Text(f"erro ao desenhar: {e}", style="red3")


def _bloco_dia(dia: dict | None, resumo: dict | None, agora: float) -> Group:
    if not dia:
        return Group(Text("coletando… (dia-coleta ainda não rodou)", style="grey50"))
    lt = time.localtime(agora)
    cab = Text(f"DIA · {DIAS_SEMANA[lt.tm_wday]} {time.strftime('%d/%m', lt)}", style="bold")
    r = resumo or {}
    hora = time.strftime("%H:%M", time.localtime(r.get("ts_texto") or r.get("ts", 0)))
    est = r.get("estado")
    if est == "pausado":
        cab.append(f"   resumo pausado: {r.get('motivo', '')}", style="yellow3")
    elif est == "falhou":
        cab.append(f"   resumo de {hora} (falhou: {r.get('motivo', '')})", style="red3")
    elif est == "ok":
        cab.append(f"   resumo da IA: {hora}", style="grey58")
        if r.get("motivo"):
            cab.append(f" ({r['motivo']})", style="yellow3")
    repos = [x for x in dia.get("repos") or [] if isinstance(x, dict)]

    def secao(titulo: str, chave: str, linha) -> list:
        out = [Text(""), Text(titulo, style="bold yellow1")]
        for rp in repos:
            out.append(Text(f"  {rp.get('repo', '?')}", style="bold steel_blue1"))
            if rp.get("erro"):
                out.append(Text(f"    gh: {str(rp['erro']).removeprefix('gh: ')}", style="yellow3"))
                continue
            itens = rp.get(chave) or []
            out += [linha(i) for i in itens] or [Text("    nada", style="grey50")]
        return out

    def pr(i: dict) -> Text:
        h = max(0, int((agora - (i.get("desde") or agora)) // 3600))
        return Text(f"    #{i.get('numero')} {i.get('titulo', '')} · {', '.join(i.get('checks') or [])} · há {h // 24}d" if h >= 24 else
                    f"    #{i.get('numero')} {i.get('titulo', '')} · {', '.join(i.get('checks') or [])} · há {h}h", style="red3")

    def parada(i: dict) -> Text:
        return Text(f"    #{i.get('numero')} {i.get('titulo', '')} · {i.get('status', '')} · {i.get('dias')}d", style="grey74")

    erros = [Text(f"  {time.strftime('%H:%M', time.localtime(e.get('ts', 0)))} {e.get('origem', '?')} [{e.get('nivel', '')}] {e.get('texto', '')}",
                  style="red3" if e.get("nivel") == "erro" else "yellow3") for e in dia.get("erros") or [] if isinstance(e, dict)]
    return Group(cab, Text(""), Text("O QUE FAZER PRIMEIRO", style="bold yellow1"), Text(r.get("texto") or "sem resumo ainda", style="" if r.get("texto") else "grey50"),
                 *secao("PRs QUEBRADOS", "prs_quebrados", pr), *secao("ISSUES PARADAS (sem movimento > 2 dias)", "paradas", parada),
                 Text(""), Text("ERROS 24h", style="bold yellow1"), *(erros or [Text("  nenhum", style="grey50")]))


# ---------------------------------------------------------------- app
ABAS = (("agentes", "1 Agentes"), ("fila", "2 Fila"), ("mensagens", "3 Mensagens"), ("prs", "4 PRs"), ("project", "5 Project"), ("cotas", "6 Cotas"))


def coleta(sessao: str, caches: dict) -> dict:
    """Lê tudo o que as abas precisam; cada bloco vira um renderable."""
    pn = paineis(sessao, "orq")
    cwd = (pn.get("claude") or pn.get("painel") or {}).get("cwd") or os.getcwd()
    raiz = Path(sh("git", "-C", cwd, "rev-parse", "--path-format=absolute", "--git-common-dir").strip().removesuffix("/.git") or cwd)
    snaps = snapshots()
    por_nome: dict = {}
    pane_orq = (pn.get("orquestrador") or {}).get("id")
    for s in snaps:
        nome = s.get("session_name") or ""
        if nome == "orquestrador" and pane_orq and s.get("tmux_pane") != pane_orq:
            continue
        por_nome.setdefault(nome, s)
    orq, cx, si = dados_orq(raiz), dados_codex(raiz), dados_sistema()
    c_prs = caches.setdefault("prs", Cache(60, lambda: gh_prs_painel(str(raiz))))
    prs = c_prs.get()
    c_proj = caches.setdefault("proj", Cache(120, lambda: gh_project(str(raiz))))
    proj = c_proj.get()
    try:
        agy = json.loads((HOME / ".cache/agents-dash/agy-cota.json").read_text())
    except Exception:
        agy = {}
    return {"cabecalho": cabecalho(sessao, raiz, si), "agentes": bloco_agentes(pn, por_nome, orq, cx, raiz), "fila": bloco_fila(orq),
            "mensagens": bloco_mensagens(orq), "prs": bloco_prs(prs, c_prs.erro), "project": bloco_project(proj, c_proj.erro), "cotas": bloco_cotas(snaps, cx, agy)}


class Cockpit(App):
    CSS = "#cab { height: 1; } TabbedContent { height: 1fr; } TabPane { padding: 0; }"
    BINDINGS = [
        *[Binding(str(n), f"aba('{a}')", f"{n}", show=False) for n, (a, _) in enumerate(ABAS, 1)],
        Binding("tab", "prox(1)", "próxima aba", show=False, priority=True),
        Binding("shift+tab", "prox(-1)", "aba anterior", show=False, priority=True),
        Binding("j", "rola(1)", "desce", show=False),
        Binding("k", "rola(-1)", "sobe", show=False),
        Binding("pageup", "pagina(-1)", "pág. acima", show=False),
        Binding("pagedown", "pagina(1)", "pág. abaixo", show=False),
        Binding("q", "quit", "sai", show=False),
        Binding("r", "refaz", "refaz resumo", show=False),
    ]

    def __init__(self, sessao: str, modo: str = "painel") -> None:
        super().__init__()
        self.sessao, self.modo, self.caches = sessao, modo, {}

    def compose(self) -> ComposeResult:
        if self.modo == "dia":
            with VerticalScroll(id="dia-scroll"):
                yield Static(id="dia")
        else:
            yield Static(id="cab")
            with TabbedContent(initial="agentes"):
                for aba, titulo in ABAS:
                    with TabPane(titulo, id=aba), VerticalScroll():
                        yield Static(id=f"s-{aba}")
        yield Static(" j/k PgUp/PgDn rola · r refaz resumo · Alt+0 painel · q sai" if self.modo == "dia" else
                     " 1-6 abas · Tab · j/k PgUp/PgDn rola · Alt+1..4 agentes · Alt+7 claude2 · Alt+5 logs · Alt+6 dia · q sai", id="rod")

    def on_mount(self) -> None:
        self.atualiza()
        self.set_interval(INTERVALO, self.atualiza)

    def atualiza(self) -> None:
        if self.modo == "painel":
            self._coleta_bg()
        else:  # leitura de 2 JSON pequenos: barato, direto na thread da UI
            self.query_one("#dia", Static).update(bloco_dia(le_json(DIA_JSON), le_json(RESUMO_JSON), time.time()))

    def action_refaz(self) -> None:
        if self.modo != "dia":
            return
        alvo = Path(os.path.realpath(__file__)).parent / "dia-resumo"
        if not os.access(alvo, os.X_OK):
            self.notify(f"dia-resumo não executável: {alvo}", severity="error")
            return
        try:
            subprocess.Popen([str(alvo), "--motivo", "manual"], start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.notify("refazendo resumo…")
        except OSError as e:
            self.notify(f"falha ao rodar dia-resumo: {e}", severity="error")

    @work(thread=True, exclusive=True)
    def _coleta_bg(self) -> None:
        # coleta fora da thread da UI: sh/gh lentos não travam a rolagem
        try:
            d = coleta(self.sessao, self.caches)
        except Exception as e:  # nunca derruba o painel por um dado estranho
            d = {"cabecalho": Text(f" {self.sessao}"), **{a: Text(f"erro ao desenhar: {e}", style="red3") for a, _ in ABAS}}
        self.call_from_thread(self._aplica, d)

    def _aplica(self, d: dict) -> None:
        self.query_one("#cab", Static).update(d["cabecalho"])
        for aba, _ in ABAS:
            self.query_one(f"#s-{aba}", Static).update(d[aba])

    def _scroll(self) -> VerticalScroll | None:
        try:
            if self.modo == "dia":
                return self.query_one("#dia-scroll", VerticalScroll)
            pane = self.query_one(TabbedContent).active_pane
            return pane.query_one(VerticalScroll) if pane else None
        except Exception:
            return None

    def action_aba(self, aba: str) -> None:
        if self.modo == "painel":
            self.query_one(TabbedContent).active = aba

    def action_prox(self, d: int) -> None:
        if self.modo != "painel":
            return
        ids = [a for a, _ in ABAS]
        tc = self.query_one(TabbedContent)
        tc.active = ids[(ids.index(tc.active) + d) % len(ids)]

    def action_rola(self, d: int) -> None:
        if (v := self._scroll()) is not None:
            v.scroll_down(animate=False) if d > 0 else v.scroll_up(animate=False)

    def action_pagina(self, d: int) -> None:
        if (v := self._scroll()) is not None:
            v.scroll_page_down(animate=False) if d > 0 else v.scroll_page_up(animate=False)


def main() -> None:
    args = sys.argv[1:]
    dia = "--dia" in args
    resto = [a for a in args if not a.startswith("--")]
    sys.argv[1:] = resto  # sessao_alvo lê argv
    Cockpit(sessao_alvo(), "dia" if dia else "painel").run()


if __name__ == "__main__":
    main()
