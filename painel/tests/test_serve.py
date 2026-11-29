import json
import sys
import threading
import time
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


def _start(tmp_path, with_orq=False):
    events = tmp_path / "events.jsonl"
    orq = tmp_path / "orq" if with_orq else None
    srv = serve.serve(tmp_path, events, orq, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, events


def _read_data(srv, trigger, timeout=3):
    url = f"http://127.0.0.1:{srv.server_address[1]}/api/events"
    resp = urllib.request.urlopen(url, timeout=timeout)
    threading.Timer(0.5, trigger).start()
    deadline = time.time() + timeout
    while time.time() < deadline:
        line = resp.readline().decode()
        if line.startswith("data:"):
            return json.loads(line[5:])
    raise AssertionError("sem data: em 3 s")


def test_sse_delivers_appended_line(tmp_path):
    srv, events = _start(tmp_path)
    events.write_text("", encoding="utf-8")
    try:
        e = _read_data(srv, lambda: events.open("a").write(json.dumps({"agent": "claude", "action": "read", "path": "a.md"}) + "\n"))
        assert e["path"] == "a.md"
    finally:
        srv.shutdown()


def test_sse_waits_for_file(tmp_path):
    srv, events = _start(tmp_path)
    assert not events.exists()
    try:
        e = _read_data(srv, lambda: events.write_text(json.dumps({"agent": "codex", "action": "write", "path": "b.md"}) + "\n", encoding="utf-8"))
        assert e["path"] == "b.md"
    finally:
        srv.shutdown()


def test_sse_merges_orq(tmp_path):
    srv, _ = _start(tmp_path, with_orq=True)
    orq = tmp_path / "orq"
    orq.mkdir()
    try:
        line = json.dumps({"ts": 1.0, "de": "agy", "para": "o", "tarefa": "t", "tipo": "m", "resumo": "oi joao@x.com"})
        e = _read_data(srv, lambda: (orq / "eventos.jsonl").write_text(line + "\n", encoding="utf-8"))
        assert (e["agent"], e["provider"], e["text"]) == ("agy", "google", "oi [EMAIL]")
    finally:
        srv.shutdown()
