"""Servidor local do painel dos agentes (só stdlib, só 127.0.0.1).

  GET /api/health -> {"ok": true}
  GET /api/notes  -> [{"path", "name", "type"}] lendo SÓ o `type` do frontmatter (nunca o corpo das notas)
  GET /api/events -> SSE juntando <vault>/.tools/events.jsonl e <orq>/eventos.jsonl (sanitizados)
  /               -> arquivos estáticos de painel/web/

Uso: serve.py --vault DIR [--events ARQ] [--orq DIR_ORQ] [--port 8788]
"""
import argparse
import json
import math
import os
import re
import time
from datetime import UTC, datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SKIP = {".obsidian", ".git", ".tools", "raw", ".trash", "node_modules", ".superpowers"}
ALLOWED = ("ts", "agent", "provider", "action", "path", "query", "text", "score", "task")
ACTIONS = {"read", "write", "create", "search", "answer", "publish"}
PROVIDERS = {"claude": "anthropic", "claude2": "anthropic", "codex": "openai", "agy": "google"}
# Padrões copiados de claude-config/templates/vaults/tools/lgpd_guard.py (repositório separado; manter iguais).
# Sem o dígito verificador: qualquer número no formato de CPF é mascarado (mais conservador).
DOMINIOS_PESSOAIS = "gmail|hotmail|outlook|live|yahoo|icloud|bol|uol|terra|ig"
CPF = re.compile(r"\b\d{3}[.\s]?\d{3}[.\s]?\d{3}[-\s]?\d{2}\b")
APOLICE = re.compile(r"ap[óo]lice[^\n]*?\bn[º°o.]*\s*\d{6,}", re.IGNORECASE)
EMAIL = re.compile(rf"[\w.+-]+@(?:{DOMINIOS_PESSOAIS})\.[\w.]+", re.IGNORECASE)
PROVIDER_SET = {"anthropic", "openai", "google", "outro"}
WEB = Path(__file__).resolve().parent / "web"


def read_type(p: Path) -> str:
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            if f.readline().strip() != "---":
                return ""
            for i, line in enumerate(f):
                if line.strip() == "---" or i > 40:
                    break
                m = re.match(r"type:\s*([^\s#]+)", line)
                if m:
                    return m.group(1).strip("\"'")
    except OSError:
        pass
    return ""


def list_notes(vault: Path) -> list[dict]:
    out = []
    for root, dirs, files in os.walk(vault):
        dirs[:] = [d for d in dirs if d not in SKIP and not d.startswith(".")]
        for fn in files:
            if fn.endswith(".md"):
                p = Path(root) / fn
                out.append({"path": p.relative_to(vault).as_posix(), "name": fn[:-3], "type": read_type(p)})
    return out


def mask(t) -> str:
    t = CPF.sub("[CPF]", str(t))
    t = APOLICE.sub(lambda m: re.sub(r"\d{6,}", "[APOLICE]", m.group()), t)
    return EMAIL.sub("[EMAIL]", t)


def sanitize(line: str) -> dict | None:
    """Mantém só campos permitidos e mascara CPF/e-mail em texto livre (guarda LGPD do painel)."""
    try:
        e = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(e, dict) or e.get("action") not in ACTIONS:
        return None
    # só escalares finitos; query/text viram str antes de mascarar
    e = {k: e[k] for k in ALLOWED if k in e and isinstance(e[k], str | int | float | bool) and (not isinstance(e[k], float) or math.isfinite(e[k]))}
    for k in ("query", "text", "path"):
        if k in e:
            e[k] = mask(e[k])[:240]
    if "provider" in e and e["provider"] not in PROVIDER_SET:
        e["provider"] = "outro"
    return e


def orq_to_event(d: dict) -> dict | None:
    """Linha de .orq/eventos.jsonl ({ts,de,para,tarefa,tipo,resumo}) -> evento do painel."""
    de = d.get("de")
    if not isinstance(de, str) or not de:
        return None
    ts = d.get("ts")
    if isinstance(ts, int | float):
        try:
            ts = datetime.fromtimestamp(ts, UTC).isoformat()
        except (ValueError, OverflowError, OSError, TypeError):
            return None
    return {"ts": ts, "agent": de, "provider": PROVIDERS.get(de, "outro"), "action": "answer", "text": d.get("resumo", ""), "task": d.get("tarefa", "")}


class Tail:
    """Lê linhas novas de um arquivo; espera ele existir. Se já existia ao conectar, começa do fim."""

    def __init__(self, path: Path, orq: bool):
        self.path, self.orq, self.fh = path, orq, None
        # posição fixada na conexão: o que for escrito depois não se perde, mesmo abrindo mais tarde
        try:
            self.start = path.stat().st_size
        except OSError:  # ainda não existe (ou sumiu): lê do início quando aparecer
            self.start = 0

    def lines(self):
        if self.fh is None:
            if not self.path.exists():
                return
            self.fh = open(self.path, encoding="utf-8", errors="replace")  # noqa: SIM115
            if self.start > os.fstat(self.fh.fileno()).st_size:  # truncado/rotacionado: arquivo novo
                self.start = 0
            self.fh.seek(self.start)
        while True:
            pos = self.fh.tell()
            line = self.fh.readline()
            if not line:
                return
            if not line.endswith("\n"):  # linha parcial: volta e espera o resto
                self.fh.seek(pos)
                return
            try:  # uma linha ruim nunca derruba o stream
                if self.orq:
                    d = json.loads(line)
                    ev = orq_to_event(d) if isinstance(d, dict) else None
                    line = json.dumps(ev) if ev else ""
                e = sanitize(line)
            except Exception:  # noqa: BLE001
                continue
            if e:
                yield e

    def close(self):
        if self.fh:
            self.fh.close()


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):  # anti DNS rebinding
            return self._json({"erro": "host"}, 403)
        path = self.path.split("?")[0]
        if path == "/api/health":
            return self._json({"ok": True})
        if path == "/api/notes":
            return self._json(list_notes(self.server.vault))
        if path == "/api/events":
            return self._sse()
        return super().do_GET()

    def _sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        tails = [Tail(self.server.events, False)]
        if self.server.orq:
            tails.append(Tail(self.server.orq / "eventos.jsonl", True))
        try:
            self.wfile.write(b": conectado\n\n")
            self.wfile.flush()
            beat = time.time()
            while True:
                for t in tails:
                    for e in t.lines():
                        self.wfile.write(f"data: {json.dumps(e, ensure_ascii=False)}\n\n".encode())
                        self.wfile.flush()
                        beat = time.time()
                if time.time() - beat > 15:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    beat = time.time()
                time.sleep(0.25)
        except OSError:  # cliente fechou (BrokenPipe/ConnectionReset são OSError)
            return
        finally:
            for t in tails:
                t.close()


def serve(vault: Path, events: Path, orq: Path | None, port: int) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(WEB)))
    srv.daemon_threads = True
    srv.vault, srv.events, srv.orq = vault, events, orq
    return srv


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault", required=True)
    ap.add_argument("--events")
    ap.add_argument("--orq")
    ap.add_argument("--port", type=int, default=8788)
    a = ap.parse_args(argv)
    vault = Path(a.vault)
    events = Path(a.events) if a.events else vault / ".tools" / "events.jsonl"
    srv = serve(vault, events, Path(a.orq) if a.orq else None, a.port)
    print(f"painel: http://127.0.0.1:{srv.server_address[1]}/  (ao vivo: /?src=live)  eventos: {events}  orq: {a.orq or '-'}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
