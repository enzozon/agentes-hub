"""claude-ultima-sessao: escolhe a conversa mais recente do papel, no diretório e na conta certos."""
import json
import subprocess

from conftest import RAIZ


def _snap(cache, sid, nome, dir_, conta, quando, transcrito=True):
    t = cache.parent / f"{sid}.jsonl"
    if transcrito:
        t.write_text("{}\n")
    d = {"session_id": sid, "session_name": nome, "workspace": {"project_dir": str(dir_)},
         "_account_dir": str(conta), "_written_at": quando, "transcript_path": str(t)}
    (cache / f"{sid}.json").write_text(json.dumps(d))


def _roda(home, nome, dir_):
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
    r = subprocess.run([str(RAIZ / "bin/claude-ultima-sessao"), nome, str(dir_)],
                       env=env, capture_output=True, text=True, check=True)
    return r.stdout.strip()


def test_escolhe_mais_recente_do_papel(tmp_path):
    home, proj, outro = tmp_path / "home", tmp_path / "proj", tmp_path / "outro"
    cache = home / ".cache/agents-dash/claude"
    cache.mkdir(parents=True)
    proj.mkdir()
    outro.mkdir()
    conta = home / ".claude"
    _snap(cache, "velha", "orquestrador", proj, conta, 100)
    _snap(cache, "nova", "orquestrador", proj, conta, 200)
    _snap(cache, "exec", "executor", proj, conta, 300)
    _snap(cache, "outro-dir", "orquestrador", outro, conta, 400)
    _snap(cache, "outra-conta", "orquestrador", proj, home / ".claude-conta2", 500)
    _snap(cache, "sem-transcrito", "orquestrador", proj, conta, 600, transcrito=False)
    assert _roda(home, "orquestrador", proj) == "nova"
    assert _roda(home, "executor", proj) == "exec"
    assert _roda(home, "executor", outro) == ""


def test_sem_cache_nao_imprime(tmp_path):
    assert _roda(tmp_path, "orquestrador", tmp_path) == ""
