import contextlib
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import serve  # noqa: E402


def test_sanitize_allowlist():
    e = serve.sanitize(json.dumps({"ts": "t", "agent": "claude", "action": "read", "path": "a.md", "content": "CORPO", "secret": "x"}))
    assert e == {"ts": "t", "agent": "claude", "action": "read", "path": "a.md"}
    assert serve.sanitize(json.dumps({"agent": "x", "action": "delete"})) is None
    assert serve.sanitize("não é json") is None


def test_sanitize_masks_cpf_email():
    e = serve.sanitize(json.dumps({"action": "search", "query": "cliente 529.982.247-25 joao@gmail.com", "text": "529.982.247-25"}))
    assert e["query"] == "cliente [CPF] [EMAIL]"
    assert e["text"] == "[CPF]"


def test_list_notes_frontmatter_only(tmp_path):
    (tmp_path / "Clientes").mkdir()
    (tmp_path / "Clientes" / "joao.md").write_text("---\ntype: cliente\n---\nCPF 529.982.247-25 apólice 123\n", encoding="utf-8")
    notes = serve.list_notes(tmp_path)
    assert notes == [{"path": "Clientes/joao.md", "name": "joao", "type": "cliente"}]
    assert "529.982" not in json.dumps(notes)


def test_list_notes_skips_raw_and_hidden(tmp_path):
    for d in ("raw", ".obsidian", ".tools", "ok"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "n.md").write_text("---\ntype: x\n---\n", encoding="utf-8")
    assert [n["path"] for n in serve.list_notes(tmp_path)] == ["ok/n.md"]


def test_orq_to_event_maps_provider():
    base = {"ts": 1700000000.5, "para": "x", "tarefa": "t1", "tipo": "msg", "resumo": "feito"}
    e = serve.orq_to_event({**base, "de": "codex"})
    assert (e["agent"], e["provider"], e["action"], e["text"], e["task"]) == ("codex", "openai", "answer", "feito", "t1")
    assert e["ts"].startswith("2023-11-14T22:13:20")
    assert serve.orq_to_event({**base, "de": "claude"})["provider"] == "anthropic"
    assert serve.orq_to_event({**base, "de": "agy"})["provider"] == "google"
    assert serve.orq_to_event({**base, "de": "orquestrador"})["provider"] == "outro"
    assert serve.orq_to_event({"de": ""}) is None


@contextlib.contextmanager
def _running(tmp_path, with_orq=False):
    events = tmp_path / "events.jsonl"
    srv = serve.serve(tmp_path, events, tmp_path / "orq" if with_orq else None, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield srv, events
    finally:
        srv.shutdown()
        srv.server_close()


def _sse(srv):
    resp = urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/api/events", timeout=3)
    assert resp.readline().startswith(b": conectado")  # pronto: estado inicial dos arquivos já decidido
    return resp


def _next_data(resp):
    for _ in range(50):
        line = resp.readline().decode()
        if line.startswith("data:"):
            return json.loads(line[5:])
    raise AssertionError("sem data:")


def test_sse_delivers_appended_line(tmp_path):
    with _running(tmp_path) as (srv, events):
        events.write_text("", encoding="utf-8")
        with contextlib.closing(_sse(srv)) as r:
            with events.open("a") as f:
                f.write(json.dumps({"agent": "claude", "action": "read", "path": "a.md"}) + "\n")
            assert _next_data(r)["path"] == "a.md"


def test_tail_keeps_line_written_before_first_read(tmp_path):
    events = tmp_path / "events.jsonl"
    events.write_text(json.dumps({"agent": "claude", "action": "read", "path": "velho.md"}) + "\n", encoding="utf-8")
    with contextlib.closing(serve.Tail(events, False)) as tail:
        with events.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"agent": "claude", "action": "read", "path": "novo.md"}) + "\n")
        assert [e["path"] for e in tail.lines()] == ["novo.md"]


def test_tail_reads_from_start_if_truncated_before_open(tmp_path):
    events = tmp_path / "events.jsonl"
    events.write_text(json.dumps({"agent": "claude", "action": "read", "path": "velho-e-longo.md"}) + "\n", encoding="utf-8")
    with contextlib.closing(serve.Tail(events, False)) as tail:
        events.write_text(json.dumps({"agent": "codex", "action": "write", "path": "c.md"}) + "\n", encoding="utf-8")
        assert [e["path"] for e in tail.lines()] == ["c.md"]


def test_sse_waits_for_file(tmp_path):
    with _running(tmp_path) as (srv, events):
        with contextlib.closing(_sse(srv)) as r:
            assert not events.exists()
            events.write_text(json.dumps({"agent": "codex", "action": "write", "path": "b.md"}) + "\n", encoding="utf-8")
            assert _next_data(r)["path"] == "b.md"


def test_sse_merges_orq(tmp_path):
    with _running(tmp_path, with_orq=True) as (srv, _):
        orq = tmp_path / "orq"
        orq.mkdir()
        with contextlib.closing(_sse(srv)) as r:
            line = json.dumps({"ts": 1.0, "de": "agy", "para": "o", "tarefa": "t", "tipo": "m", "resumo": "oi joao@gmail.com"})
            (orq / "eventos.jsonl").write_text(line + "\n", encoding="utf-8")
            e = _next_data(r)
            assert (e["agent"], e["provider"], e["text"]) == ("agy", "google", "oi [EMAIL]")


def test_sse_survives_poison_orq_line(tmp_path):
    with _running(tmp_path, with_orq=True) as (srv, _):
        orq = tmp_path / "orq"
        orq.mkdir()
        with contextlib.closing(_sse(srv)) as r:
            bad = ['{"ts": 1e30, "de": "agy"}', '{"ts": NaN, "de": "agy"}', '{"ts": Infinity, "de": "agy"}', "[1]"]
            good = json.dumps({"ts": 1.0, "de": "codex", "resumo": "ok"})
            (orq / "eventos.jsonl").write_text("\n".join([*bad, good]) + "\n", encoding="utf-8")
            assert _next_data(r)["text"] == "ok"


def test_sanitize_non_scalar_dropped_or_masked():
    ev = serve.orq_to_event({"ts": 1.0, "de": "claude", "resumo": {"x": "529.982.247-25"}})
    out = json.dumps(serve.sanitize(json.dumps(ev)))
    assert "529" not in out
    e = serve.sanitize(json.dumps({"action": "read", "path": ["a"], "agent": {"k": 1}, "score": float("nan"), "query": ["529.982.247-25"]}))
    assert "path" not in e and "agent" not in e and "score" not in e
    assert "query" not in e


def test_sanitize_provider_enum():
    assert serve.sanitize(json.dumps({"action": "read", "provider": "evil"}))["provider"] == "outro"
    assert serve.sanitize(json.dumps({"action": "read", "provider": "google"}))["provider"] == "google"


def _get(srv, path, host=None):
    req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{path}", headers={"Host": host} if host else {})
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_rejects_foreign_host(tmp_path):
    with _running(tmp_path) as (srv, _):
        assert _get(srv, "/api/health") == 200
        assert _get(srv, "/api/health", "evil.com") == 403
        assert _get(srv, "/api/notes", f"evil.com:{srv.server_address[1]}") == 403


def test_static_confined_to_web(tmp_path):
    with _running(tmp_path) as (srv, _):
        (tmp_path / "orq").mkdir()
        (tmp_path / "orq" / "eventos.jsonl").write_text("x\n")
        assert _get(srv, "/../serve.py") == 404
        assert _get(srv, "/.orq/eventos.jsonl") == 404


MASK_PROBE = "cpf 529 982 247 25 · 529.982.247-25 · apólice nº 1234567890 · joao@gmail.com"


def test_sanitize_probe_all_fields_and_orq():
    e = serve.sanitize(json.dumps({"action": "search", "query": MASK_PROBE, "text": MASK_PROBE, "path": "Cliente 529.982.247-25.md"}))
    out = json.dumps(e, ensure_ascii=False)
    assert "529" not in out and "1234567890" not in out and "@gmail" not in out
    o = serve.orq_to_event({"ts": "t", "de": "codex", "resumo": MASK_PROBE, "tarefa": "t1"})
    assert "1234567890" not in json.dumps(serve.sanitize(json.dumps(o)))
