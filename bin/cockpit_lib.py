"""cockpit_lib — coleta de dados dos agentes (tmux, claude, codex, .orq, gh, sistema) e log de erros.

Importado por agents-dash.py e pelo cockpit. Lê só arquivos locais e o gh (cache). Nunca lê credenciais."""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import sys
import shutil
import time
from datetime import datetime
from pathlib import Path

from rich.text import Text

from orq_limite import formata_volta, resultado_publicado

sys.path.append(str(Path(__file__).resolve().parent.parent / "painel"))
from serve import mask  # noqa: E402  (guarda LGPD: CPF/e-mail)

HOME = Path.home()
COR = {"orquestrador": "dark_orange", "claude": "orange1", "claude2": "dark_turquoise", "codex": "green3", "agy": "steel_blue1", "agy2": "medium_purple1", "logs": "grey70"}
SNAPS = HOME / ".cache/agents-dash/claude"
AGY2_MODELO = os.environ.get("AGY2_MODELO", "claude-opus-5-5-high")  # tmux-dev sobe o agy2 com este modelo
JANELA = int(os.environ.get("AGENTS_CTX_JANELA", 300_000))  # limite em que os agentes compactam

# ---------------------------------------------------------------- utilidades
def ctx_pct(tokens: float | None) -> float | None:
    """% do contexto sobre JANELA (onde compacta), não sobre a janela do modelo."""
    return 100 * tokens / JANELA if tokens else None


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


def ate(ts: float, agora: datetime) -> str:
    if ts <= agora.timestamp():
        return "reiniciou"
    return formata_volta(datetime.fromtimestamp(ts, agora.tzinfo), agora)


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
            # só mensagens da conversa: "api-request-blob" repete o tool_use depois do resultado
            if e.get("type") not in ("assistant", "user"):
                continue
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
                if (info.get("last_token_usage") or {}).get("input_tokens"):
                    s["ctx"] = ctx_pct(info["last_token_usage"]["input_tokens"])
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
    eventos = tail_json(d / "eventos.jsonl", 400_000)[-300:]
    return {"tarefas": tarefas, "eventos": eventos}


def _tarefa(d: Path, t: Path) -> dict:
    if True:
        ide = t.stem
        ag = (d / "tarefas" / f"{ide}.agente")
        res = (d / "tarefas" / f"{ide}.resultado.md")
        ini = (d / "tarefas" / f"{ide}.inicio")
        titulo = next((ln[2:].strip() for ln in t.read_text(errors="replace").splitlines() if ln.startswith("# ")), ide)
        st = "pronta" if resultado_publicado(d / "tarefas", ide) else "cancelada" if (d / "tarefas" / f"{ide}.cancelada").exists() else "andamento" if ag.exists() else "fila"
        txt_ini = ini.read_text().strip() if ini.exists() else ""
        return {"id": ide, "agente": ag.read_text().strip() if ag.exists() else "-", "status": st, "titulo": titulo,
                "inicio": float(txt_ini) if txt_ini else None, "criada": t.stat().st_mtime,
                "fim": res.stat().st_mtime if st == "pronta" else None}


def tarefa_atual(orq: dict, agente: str) -> dict | None:
    for t in reversed(orq["tarefas"]):
        if t["agente"] == agente and t["status"] == "andamento":
            return t
    return None


# ---------------------------------------------------------------- GitHub (cache)
class VariavelAusente(RuntimeError):
    """gh variable get: a variável não existe no repositório (situação normal, não falha)."""


def _gh(*args: str, cwd: str, timeout: float) -> str:
    shim = HOME / ".local/share/mise/shims/gh"
    gh = shutil.which("gh") or (str(shim) if os.access(shim, os.X_OK) else "gh")
    operacao = " ".join(args[:2])
    try:
        r = subprocess.run([gh, *args], capture_output=True, text=True, timeout=timeout, cwd=cwd)
    except FileNotFoundError as e:
        causa = "diretório do repositório não encontrado" if e.filename == cwd else "gh não encontrado"
        raise RuntimeError(f"{operacao}: {causa}") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{operacao}: tempo limite de {timeout:g} s excedido") from None
    except OSError as e:
        raise RuntimeError(f"{operacao}: falha ao executar gh (errno {e.errno})") from None
    if r.returncode == 0:
        return r.stdout.strip()

    # Classifica o stderr sem exibi-lo. Ele pode incluir URLs, credenciais e dados do repositório.
    stderr = r.stderr.lower()
    http = re.search(r"\bhttp ([1-5][0-9]{2})\b", stderr)
    if r.returncode == 4 or "gh auth login" in stderr or "not logged in" in stderr or "requires authentication" in stderr:
        causa = "sem login no GitHub CLI"
    elif "rate limit" in stderr:
        causa = "limite de consultas do GitHub atingido"
    elif any(s in stderr for s in ("dial tcp", "i/o timeout", "server misbehaving")):
        causa = "rede ou DNS indisponível para o GitHub"
    elif "could not resolve to a repository" in stderr:
        causa = "repositório não encontrado no GitHub"
    elif "was not found" in stderr:
        raise VariavelAusente(f"{operacao}: variável ausente no repositório")
    elif http and http[1] == "401":
        causa = "HTTP 401 (credencial recusada)"
    elif http:
        causa = f"HTTP {http[1]}"
    elif any(s in stderr for s in ("error connecting", "no such host", "network is unreachable",
                                   "connection refused", "tls handshake", "connection reset")):
        causa = "falha de rede ao conectar ao GitHub"
    elif "no git remotes" in stderr or "none of the git remotes" in stderr or "not a git repository" in stderr:
        causa = "repositório sem remoto GitHub reconhecido"
    elif "required scopes" in stderr or "missing scope" in stderr:
        causa = "credencial sem a permissão exigida"
    else:
        causa = f"gh encerrou com código {r.returncode}"
    raise RuntimeError(f"{operacao}: {causa}")


def gh_prs(raiz: str, limite: int = 6):
    return json.loads(_gh("pr", "list", "--state", "open", "--limit", str(limite), "--json",
                          "number,title,headRefName,statusCheckRollup,isDraft,updatedAt", cwd=raiz, timeout=15) or "[]")


def gh_prs_painel(raiz: str) -> dict:
    """PRs abertos de todos os repos do dono (com checks) e os mesclados mais recentes."""
    dono = _gh("repo", "view", "--json", "owner", "-q", ".owner.login", cwd=raiz, timeout=10)
    if not dono:
        raise RuntimeError("repo view: resposta sem dono")

    def gh_json(*args: str):
        return json.loads(_gh(*args, cwd=raiz, timeout=20) or "[]")

    # repos fora do painel: um por linha (nome ou dono/nome) em ~/.config/agents-dash/prs-ignorar
    try:
        ign = {ln.strip() for ln in (HOME / ".config/agents-dash/prs-ignorar").read_text().splitlines() if ln.strip() and not ln.startswith("#")}
    except OSError:
        ign = set()

    def fora(nwo: str) -> bool:
        return nwo in ign or nwo.split("/", 1)[1] in ign

    repos = sorted({p["repository"]["nameWithOwner"] for p in gh_json(
        "search", "prs", "--owner", dono, "--state", "open", "--limit", "50", "--json", "repository")})
    repos = [r for r in repos if not fora(r)]
    abertos = []
    for repo in repos:
        for p in gh_json("pr", "list", "-R", repo, "--state", "open", "--limit", "20",
                         "--json", "number,title,author,statusCheckRollup,isDraft,updatedAt"):
            abertos.append({**p, "repo": repo.split("/", 1)[1]})
    mesclados = [{**p, "repo": p["repository"]["name"]} for p in gh_json(
        "search", "prs", "--owner", dono, "--merged", "--sort", "updated", "--limit", "10",
        "--json", "number,title,author,repository,closedAt") if not fora(p["repository"]["nameWithOwner"])]
    abertos.sort(key=lambda p: p.get("updatedAt") or "", reverse=True)
    mesclados.sort(key=lambda p: p.get("closedAt") or "", reverse=True)
    return {"abertos": abertos, "mesclados": mesclados}


def gh_project(raiz: str):
    """Itens do Project. Falha do gh vira exceção: o Cache mantém a última lista boa e mostra o erro."""
    def gh(*args: str, timeout: float = 30) -> str:
        return _gh(*args, cwd=raiz, timeout=timeout)

    try:
        num = gh("variable", "get", "PROJECT_NUMBER")
    except VariavelAusente:  # repo sem Project: normal, não é erro
        return {"num": None, "itens": []}
    dono = gh("repo", "view", "--json", "owner", "-q", ".owner.login")
    if not num or not dono:
        return {"erro": "repo sem dono ou variável PROJECT_NUMBER vazia"}
    itens = json.loads(gh("project", "item-list", num, "--owner", dono, "--format", "json", "--limit", "60", timeout=40) or "{}").get("items", [])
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




# ---------------------------------------------------------------- log de erros
ERROS = HOME / ".local/state/agentes-hub/erros.jsonl"


def registra_erro(origem: str, nivel: str, texto: str, ts: float | None = None, arq: Path = ERROS) -> None:
    """Acrescenta uma linha {ts, origem, nivel, texto} (texto mascarado). nivel: erro|aviso."""
    arq.parent.mkdir(parents=True, exist_ok=True)
    linha = {"ts": time.time() if ts is None else ts, "origem": origem, "nivel": nivel, "texto": mask(texto)}
    with arq.open("a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")


def _le_erros(arq: Path) -> list[dict]:
    try:
        linhas = arq.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out = []
    for ln in linhas:
        try:
            e = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if isinstance(e, dict) and isinstance(e.get("ts"), (int, float)):
            out.append(e)
    return out


def erros_desde(segundos: float, agora: float | None = None, arq: Path = ERROS) -> list[dict]:
    """Erros dos últimos `segundos`, o mais novo primeiro. Mascara o texto (o bash grava cru)."""
    agora = time.time() if agora is None else agora
    novos = [e for e in _le_erros(arq) if e["ts"] >= agora - segundos]
    for e in novos:
        e["texto"] = mask(e.get("texto", ""))
    return sorted(novos, key=lambda e: e["ts"], reverse=True)


def poda_erros(dias: int = 7, agora: float | None = None, arq: Path = ERROS) -> int:
    """Remove linhas mais velhas que `dias` (reescrita atômica). Devolve quantas removeu."""
    agora = time.time() if agora is None else agora
    try:
        total = len(arq.read_text(encoding="utf-8", errors="replace").splitlines())
    except OSError:
        return 0
    corte = agora - dias * 86400
    manter = [e for e in _le_erros(arq) if e["ts"] >= corte]
    if len(manter) == total:
        return 0
    tmp = arq.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in manter), encoding="utf-8")
    os.replace(tmp, arq)
    return total - len(manter)


# ---------------------------------------------------------------- Dia (coleta sem IA)
DIA_JSON = HOME / ".cache/agents-dash/dia.json"
_RUIM = {"FAILURE", "ERROR", "CANCELLED"}


def ci_quebrado(pr: dict) -> list[str]:
    return [c.get("name") or c.get("context") or "?" for c in pr.get("statusCheckRollup") or []
            if (c.get("conclusion") or c.get("state")) in _RUIM]


def ultimo_movimento(issue: dict, prs: list[dict], refs: dict[str, float]) -> float:
    n = issue["number"]
    vals = [_ts(issue.get("updatedAt")) or 0.0]
    vals += [_ts(p.get("updatedAt")) or 0.0 for p in prs if (p.get("headRefName") or "").startswith(f"feat/{n}-")]
    vals += [v for k, v in refs.items() if k.startswith(f"origin/feat/{n}-")]
    return max(vals)


def paradas(itens: list[dict], issues: list[dict], prs: list[dict], refs: dict[str, float],
            agora: float, dias: float = 2) -> list[dict]:
    por_num = {i["number"]: i for i in issues}
    out = []
    for it in itens:
        c = it.get("content") or {}
        issue = por_num.get(c.get("number"))
        if issue is None or it.get("status") == "Concluída":  # sem issue aberta = fechada
            continue
        d = (agora - ultimo_movimento(issue, prs, refs)) / 86400
        if d > dias:
            out.append({"numero": issue["number"], "titulo": mask(c.get("title") or issue.get("title", "")),
                        "status": it.get("status"), "dias": int(d)})
    return sorted(out, key=lambda x: -x["dias"])


def gh_issues(raiz: str) -> list[dict]:
    return json.loads(_gh("issue", "list", "--state", "open", "--json", "number,title,updatedAt",
                          "--limit", "100", cwd=raiz, timeout=15) or "[]")


def coleta_repo(raiz: Path, agora: float) -> dict:
    r: dict = {"repo": raiz.name, "prs_quebrados": [], "paradas": [], "fila": [], "erro": None}
    try:  # fila é local (.orq/): não depende do gh
        r["fila"] = [{"id": t["id"], "agente": t["agente"], "status": t["status"], "titulo": mask(t["titulo"])}
                     for t in dados_orq(raiz)["tarefas"] if t["status"] in ("fila", "andamento")]
    except Exception as e:
        r["erro"] = mask(str(e))[:200]
    try:
        prs = gh_prs(str(raiz), 30)
        for p in prs:
            ch = ci_quebrado(p)
            if ch:
                falhas = [_ts(c.get("completedAt")) or 0.0 for c in p.get("statusCheckRollup") or []
                          if (c.get("conclusion") or c.get("state")) in _RUIM]
                r["prs_quebrados"].append({"numero": p["number"], "titulo": mask(p["title"]), "checks": [mask(x) for x in ch],
                                           "desde": max(falhas) or _ts(p.get("updatedAt")) or agora})
        issues = gh_issues(str(raiz))
        refs = {}  # falha do git = sem refs, tolerada
        for ln in sh("git", "for-each-ref", "refs/remotes/origin/feat/",
                     "--format=%(refname:short) %(committerdate:unix)", cwd=str(raiz)).splitlines():
            nome, _, t = ln.rpartition(" ")
            if t.isdigit():
                refs[nome] = float(t)
        itens = (gh_project(str(raiz)).get("itens") or [])
        r["paradas"] = paradas(itens, issues, prs, refs, agora)
    except Exception as e:
        r["erro"] = mask(str(e))[:200]
    return r


def herda_quebrados(antes: dict | None, agora: dict) -> None:
    """Repo que falhou na coleta mantém os PRs quebrados da rodada anterior (evita "novos" falsos)."""
    ant = {r["repo"]: r for r in (antes or {}).get("repos", [])}
    for r in agora["repos"]:
        if r.get("erro") and r["repo"] in ant:
            r["prs_quebrados"] = ant[r["repo"]].get("prs_quebrados", [])


def novos_quebrados(antes: dict | None, agora: dict) -> list[str]:
    def chaves(d):
        return {f"{r['repo']}#{p['numero']}" for r in (d or {}).get("repos", []) for p in r.get("prs_quebrados", [])}
    ant = chaves(antes)
    return sorted(k for k in chaves(agora) if k not in ant)


# ---------------------------------------------------------------- Dia (resumo da IA)
RESUMO_JSON = HOME / ".cache/agents-dash/dia-resumo.json"
SECAO = "## Cockpit do dia"


def entrada_prompt(dia: dict) -> dict:
    """Só campos da lista permitida vão para a IA; todo texto passa por mask."""
    def m(v):
        return mask(str(v)) if isinstance(v, str) else v
    pick = lambda d, ks: {k: m(d.get(k)) for k in ks}  # noqa: E731
    return {
        "repos": [{**pick(r, ("repo", "erro")),
                   "prs_quebrados": [{**pick(p, ("numero", "titulo", "desde")), "checks": [m(c) for c in p.get("checks") or []]}
                                     for p in r.get("prs_quebrados") or []],
                   "paradas": [pick(p, ("numero", "titulo", "status", "dias")) for p in r.get("paradas") or []]}
                  for r in dia.get("repos") or []],
        "erros": [pick(e, ("ts", "origem", "nivel", "texto")) for e in dia.get("erros") or []],
    }


def cota_bloqueia(snaps: list[dict], agora: float) -> str | None:
    """Só a conta em uso (a mesma do `claude -p` do dia-resumo): a outra conta sem cota não pausa o resumo."""
    conta = os.environ.get("CLAUDE_CONFIG_DIR") or str(HOME / ".claude")
    frescos = [s for s in snaps if agora - (s.get("_written_at") or s["_mtime"]) <= 3600]
    c = cotas_claude(frescos).get(conta, {})
    for jan, rot, lim in (("seven_day", "7d", 85), ("five_hour", "5h", 90)):
        if jan in c and c[jan]["pct"] > lim:
            return f"cota alta ({rot} {c[jan]['pct']:.0f}%)"
    return None


def trava_ok(arq: Path, segundos: float, agora: float) -> bool:
    try:
        return agora - arq.stat().st_mtime > segundos
    except OSError:
        return True


def atualiza_secao(nota: str, corpo: str, hoje: str) -> str:
    corpo = re.sub(r"(?m)^#{1,2} ", "### ", corpo)  # título da IA não pode abrir outra seção ##
    bloco = f"{SECAO}\n\n{corpo.strip()}\n"
    if not nota.strip():
        return f"---\ntype: daily\ndate: {hoje}\ntags: [daily]\nai-first: true\n---\n\n{bloco}"
    m = re.search(rf"^{re.escape(SECAO)}[ \t]*$", nota, re.M)
    if not m:
        return nota.rstrip("\n") + "\n\n" + bloco
    prox = re.search(r"^## ", nota[m.end():], re.M)
    fim = m.end() + prox.start() if prox else len(nota)
    return nota[:m.start()] + bloco + ("\n" + nota[fim:] if prox else "")
