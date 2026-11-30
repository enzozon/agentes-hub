import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path

import cockpit_lib
from cockpit_lib import atualiza_secao, cota_bloqueia, entrada_prompt, trava_ok

RAIZ = Path(__file__).resolve().parent.parent


def test_entrada_prompt_so_campos_permitidos():
    dia = {"ts": 1, "segredo": "x", "repos": [{"repo": "crm", "erro": None, "extra": 1,
           "prs_quebrados": [{"numero": 2, "titulo": "fix 123.456.789-09", "checks": ["ci"], "desde": 5, "url": "u"}],
           "paradas": []}], "erros": []}
    e = entrada_prompt(dia)
    assert "segredo" not in e and "extra" not in e["repos"][0] and "url" not in e["repos"][0]["prs_quebrados"][0]
    assert "[CPF]" in e["repos"][0]["prs_quebrados"][0]["titulo"]


def test_cota_bloqueia():
    s = [{"_written_at": 1000, "_mtime": 1000, "rate_limits": {"seven_day": {"used_percentage": 89}}}]
    assert cota_bloqueia(s, 1500) == "cota alta (7d 89%)"
    assert cota_bloqueia(s, 1000 + 3601) is None          # snapshot velho: não bloqueia
    s5 = [{"_written_at": 1, "_mtime": 1, "rate_limits": {"five_hour": {"used_percentage": 91}}}]
    assert cota_bloqueia(s5, 2) == "cota alta (5h 91%)"


def test_trava(tmp_path):
    t = tmp_path / "trava"
    assert trava_ok(t, 60, 0)
    t.touch()
    os.utime(t, (100, 100))
    assert not trava_ok(t, 60, 120) and trava_ok(t, 60, 161)


def test_atualiza_secao():
    nova = atualiza_secao("", "1. x", "2026-11-29")
    assert nova.startswith("---\n") and "## Cockpit do dia\n\n1. x" in nova
    com_outra = nova + "\n## Notas\n\nfica\n"
    troca = atualiza_secao(com_outra, "1. y", "2026-11-29")
    assert troca.count("## Cockpit do dia") == 1 and "1. y" in troca and "1. x" not in troca and "fica" in troca
    assert "## Cockpit do dia" in atualiza_secao("# Dia\n\ntexto\n", "1. z", "2026-11-29")


def test_resumo_claude_falha_mantem_texto(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", "/nonexistent")  # sem `claude`
    monkeypatch.setenv("DEVVAULT_DIR", str(tmp_path))
    arq = tmp_path / ".cache/agents-dash/dia-resumo.json"
    arq.parent.mkdir(parents=True)
    arq.write_text(json.dumps({"ts": 1, "estado": "ok", "motivo": "", "texto": "antigo", "gatilho": "ci"}))
    monkeypatch.setattr(cockpit_lib, "HOME", tmp_path)
    monkeypatch.setattr(cockpit_lib, "RESUMO_JSON", arq)
    monkeypatch.setattr(cockpit_lib, "SNAPS", tmp_path / "snaps")
    monkeypatch.setattr(cockpit_lib, "DIA_JSON", tmp_path / "dia.json")
    spec = importlib.util.spec_from_loader("dia_resumo", importlib.machinery.SourceFileLoader("dia_resumo", str(RAIZ / "bin/dia-resumo")))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.main(["--motivo", "manual"]) == 0
    r = json.loads(arq.read_text())
    assert r["estado"] == "falhou" and r["texto"] == "antigo" and r["motivo"]
