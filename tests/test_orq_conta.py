"""Testes da conta do orquestrador (1 e 2): escolha persistida, trava do vigia, dev, vigia e reserva de 80%."""
from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import orq_fila
import orq_limite
from conftest import RAIZ, agents_dash, render_texto

AGORA = datetime(2026, 12, 29, 11, 0).astimezone()


def _bash_lib(home: Path, cmd: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "HOME": str(home), "PATH": "/usr/bin:/bin"}
    for k in ("CLAUDE_CONFIG_DIR", "TMUX", "TMUX_PANE", "ORQ_SESSION"):
        env.pop(k, None)
    return subprocess.run(
        ["bash", "-euo", "pipefail", "-c", f'. "{RAIZ}/bin/orq-lib.sh"; {cmd}'],
        env=env,
        capture_output=True,
        text=True,
    )


def test_conta_padrao_ausente_invalida_e_gravacao_atomica(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    # ausente -> 1
    assert _bash_lib(home, "orq_conta_atual").stdout.strip() == "1"
    assert orq_limite.conta_orquestrador(home) == 1

    # grava 2 de forma atômica
    assert _bash_lib(home, "orq_conta_gravar 2").returncode == 0
    arq = home / ".config/agentes-hub/conta-orquestrador"
    assert arq.read_text().strip() == "2"
    assert _bash_lib(home, "orq_conta_atual").stdout.strip() == "2"
    assert orq_limite.conta_orquestrador(home) == 2
    assert _bash_lib(home, "orq_conta_config_dir").stdout.strip() == str(home / ".claude-conta2")

    # grava 1
    assert _bash_lib(home, "orq_conta_gravar 1").returncode == 0
    assert _bash_lib(home, "orq_conta_atual").stdout.strip() == "1"
    assert orq_limite.conta_orquestrador(home) == 1
    assert _bash_lib(home, "orq_conta_config_dir").stdout.strip() == str(home / ".claude")

    # valor inválido ao gravar -> erro 2 e não corrompe
    _bash_lib(home, "orq_conta_gravar 2")
    r = _bash_lib(home, "orq_conta_gravar 3")
    assert r.returncode == 2
    assert _bash_lib(home, "orq_conta_atual").stdout.strip() == "2"

    # arquivo corrompido / vazio / várias linhas -> cai para 1
    for invalido in ("", "3\n", "lixo\n", "2\nextra\n"):
        arq.write_text(invalido)
        assert _bash_lib(home, "orq_conta_atual").stdout.strip() == "1"
        assert orq_limite.conta_orquestrador(home) == 1


def test_trava_troca_com_dono_e_validade(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    assert _bash_lib(home, "orq_troca_conta_ativa").returncode == 1

    # trava de um processo vivo e dentro da validade -> ativa
    proc = subprocess.Popen(["sleep", "30"])
    try:
        r = _bash_lib(home, f"orq_troca_conta_travar 60 {proc.pid}")
        assert r.returncode == 0
        assert _bash_lib(home, "orq_troca_conta_ativa").returncode == 0

        # outro processo diferente tentando travar enquanto ativa -> recusa
        outro = subprocess.Popen(["sleep", "30"])
        try:
            assert _bash_lib(home, f"orq_troca_conta_travar 60 {outro.pid}").returncode != 0
        finally:
            outro.kill()
            outro.wait()

        # trava velha (validade expirada, mesmo com o PID vivo!) -> não trava mais
        trava = home / ".config/agentes-hub/troca-conta.lock"
        partes = trava.read_text().split()
        trava.write_text(f"{partes[0]} {int(time.time()) - 5} {partes[2] if len(partes) > 2 else ''}\n")
        assert _bash_lib(home, "orq_troca_conta_ativa").returncode == 1
    finally:
        proc.kill()
        proc.wait()

    # processo morto (mesmo com validade no futuro!) -> não trava tudo
    morto = subprocess.Popen(["true"])
    morto.wait()
    trava = home / ".config/agentes-hub/troca-conta.lock"
    trava.write_text(f"{morto.pid} {int(time.time()) + 600}\n")
    assert _bash_lib(home, "orq_troca_conta_ativa").returncode == 1


def _tmux_isolado(tmp_path: Path):
    """Cria servidor tmux próprio (`tmux -L <nome>`) com TMUX_TMPDIR isolado e claude falso."""
    home = tmp_path / "home"
    proj = tmp_path / "proj"
    bin_ = tmp_path / "bin"
    tmux_dir = tmp_path / "tmux-tmp"
    for d in (home / ".config/agentes-hub", home / ".cache/agents-dash/claude", proj / ".orq/tarefas", bin_, tmux_dir):
        d.mkdir(parents=True, exist_ok=True)
    sock = f"orq-t145-{os.getpid()}"
    (bin_ / "tmux").write_text(f'#!/usr/bin/env bash\nexec /usr/bin/tmux -L "{sock}" -f /dev/null "$@"\n')
    (bin_ / "tmux").chmod(0o755)
    # claude falso: grava cada chamada com conta e argumentos e fica vivo até receber sinal
    (bin_ / "claude").write_text(
        f"""#!/usr/bin/env bash
printf '%s\\t%s\\n' "${{CLAUDE_CONFIG_DIR:-<padrao>}}" "$*" >> "{tmp_path}/claude-chamadas.log"
trap 'exit 0' TERM INT HUP
while true; do sleep 0.2; done
"""
    )
    (bin_ / "claude").chmod(0o755)
    for stub in ("codex", "agy", "powershell.exe", "wt.exe"):
        (bin_ / stub).write_text("#!/usr/bin/env bash\nexit 0\n")
        (bin_ / stub).chmod(0o755)
    # agents-dash em loop no tmux-dev: evita subir textual pesado nos testes de sessão
    env = {
        "HOME": str(home),
        "PATH": f"{bin_}:/usr/bin:/bin",
        "TMUX_TMPDIR": str(tmux_dir),
        "ORQ_VAULTS": str(tmp_path),
        "ORQ_DEVVAULT": "",
        "ORQ_REVEZAR": "0",
        "DEV_SEM_JANELAS": "1",
        "DEV_SEM_PULL": "1",
        "TMUX_DEV_NOSTART": "1",
    }
    return home, proj, bin_, env


def _fecha_tmux(bin_: Path, env: dict[str, str]) -> None:
    subprocess.run([str(bin_ / "tmux"), "kill-server"], env=env, capture_output=True)


def test_reinicio_com_conta2_guardada_no_dev_e_no_vigia(tmp_path):
    home, proj, bin_, env = _tmux_isolado(tmp_path)
    try:
        _bash_lib(home, "orq_conta_gravar 2")
        # conversa anterior da conta 1 (mais recente!) NÃO pode ser retomada quando a conta escolhida é 2
        sid1 = "11111111-0000-4000-8000-000000000001"
        sid2 = "22222222-0000-4000-8000-000000000002"
        for sid, conta_dir, ts in ((sid1, home / ".claude", 900), (sid2, home / ".claude-conta2", 500)):
            tr = tmp_path / f"{sid}.jsonl"
            tr.write_text("{}\n")
            (home / ".cache/agents-dash/claude" / f"{sid}.json").write_text(
                json.dumps({
                    "session_id": sid,
                    "session_name": "orquestrador",
                    "cwd": str(proj),
                    "_account_dir": str(conta_dir),
                    "_written_at": ts,
                    "transcript_path": str(tr),
                })
            )

        r = subprocess.run([str(RAIZ / "bin/dev"), str(proj)], env=env, capture_output=True, text=True, check=True)
        assert "prontas" in r.stdout

        # espera o shell da sessão orq executar o claude falso
        log = tmp_path / "claude-chamadas.log"
        for _ in range(30):
            if log.exists() and log.read_text().strip():
                break
            time.sleep(0.1)
        linhas = log.read_text().splitlines()
        assert len(linhas) == 1
        assert linhas[0].startswith(f"{home}/.claude-conta2\t")
        assert f"--resume {sid2}" in linhas[0] and sid1 not in linhas[0]

        # painel mantém @role orquestrador e barra mostra conta 2
        papeis = subprocess.run(
            [str(bin_ / "tmux"), "list-panes", "-s", "-t", "orq", "-F", "#{@role}"],
            env=env, capture_output=True, text=True, check=True,
        ).stdout.strip()
        assert papeis == "orquestrador"
        barra = subprocess.run(
            [str(bin_ / "tmux"), "show-option", "-qv", "-t", "orq", "status-left"],
            env=env, capture_output=True, text=True, check=True,
        ).stdout
        assert "conta 2" in barra

        # mata o claude do orquestrador: o agentes-vigia após 2 rodadas relança na CONTA 2 (nunca na 1)
        pane_pid = subprocess.run(
            [str(bin_ / "tmux"), "display-message", "-p", "-t", "orq", "#{pane_pid}"],
            env=env, capture_output=True, text=True, check=True,
        ).stdout.strip()
        subprocess.run(["pkill", "-TERM", "-P", pane_pid], check=False)
        for _ in range(20):
            if subprocess.run(["pgrep", "-P", pane_pid, "-x", "claude"], capture_output=True).returncode != 0:
                break
            time.sleep(0.1)
        log.unlink()

        for _ in range(2):
            subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env, check=True, capture_output=True)
        for _ in range(30):
            if log.exists() and any("-n orquestrador" in ln for ln in log.read_text().splitlines()):
                break
            time.sleep(0.1)
        relancado = [ln for ln in log.read_text().splitlines() if "-n orquestrador" in ln]
        assert len(relancado) == 1
        assert relancado[0].startswith(f"{home}/.claude-conta2\t")
        assert f"--resume {sid2}" in relancado[0] and sid1 not in relancado[0]
    finally:
        _fecha_tmux(bin_, env)


def test_vigia_nao_recria_orquestrador_durante_troca_mas_recria_com_trava_velha(tmp_path):
    home, proj, bin_, env = _tmux_isolado(tmp_path)
    try:
        (home / ".config/agentes-hub/ultimo-dev").write_text(str(proj))
        _bash_lib(home, "orq_conta_gravar 2")
        # cria só crm-dev; orq está fechada no meio da troca
        subprocess.run([str(RAIZ / "bin/tmux-dev"), "crm-dev", str(proj)], env={**env, "TMUX_DEV_NOATTACH": "1"}, check=True)

        proc = subprocess.Popen(["sleep", "30"])
        try:
            assert _bash_lib(home, f"orq_troca_conta_travar 120 {proc.pid}").returncode == 0
            # vigia roda durante a troca: NÃO pode criar a sessão orq nem lançar claude
            subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env, check=True, capture_output=True)
            tem_orq = subprocess.run([str(bin_ / "tmux"), "has-session", "-t", "orq"], env=env, capture_output=True)
            assert tem_orq.returncode != 0
            assert not (tmp_path / "claude-chamadas.log").exists()

            # trava vence (trava velha): agora o vigia recria a sessão orq na conta 2
            trava = home / ".config/agentes-hub/troca-conta.lock"
            trava.write_text(f"{proc.pid} {int(time.time()) - 10}\n")
            subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env, check=True, capture_output=True)
            tem_orq = subprocess.run([str(bin_ / "tmux"), "has-session", "-t", "orq"], env=env, capture_output=True)
            assert tem_orq.returncode == 0
        finally:
            proc.kill()
            proc.wait()
    finally:
        _fecha_tmux(bin_, env)


@pytest.mark.parametrize(
    ("reserva_orq", "uso_c1", "uso_c2", "dono", "esperado"),
    [
        # Orquestrador na conta 1: claude para em 80%, claude2 vai até 99%
        ("claude", 80, 10, "claude", "claude2"),
        ("claude", 79, 10, "claude", "claude"),
        ("claude", 50, 95, "claude2", "claude2"),
        # Orquestrador na conta 2: claude2 para em 80%, claude vai até 99%
        ("claude2", 10, 80, "claude2", "claude"),
        ("claude2", 10, 79, "claude2", "claude2"),
        ("claude2", 95, 50, "claude", "claude"),
    ],
)
def test_reserva_80_por_cento_na_fila_protege_a_conta_do_orquestrador(reserva_orq, uso_c1, uso_c2, dono, esperado):
    volta = AGORA + timedelta(hours=2)
    pedido = orq_limite.ler_pedido(
        "t1",
        f"# t\npronta: sim\nagentes: {dono}\ncritica: nao\ncommit: sim\nfrente: f\n\nCorpo.\n",
    )
    est = orq_fila.Estado(
        AGORA,
        uso={"claude": (uso_c1, volta), "claude2": (uso_c2, volta)},
        reserva_orq=reserva_orq,
    )
    envio = orq_fila.escolher([pedido], est)
    assert envio is not None and envio.agente == esperado


def test_medir_e_repasse_protegem_claude_ou_claude2_conforme_conta_escolhida(tmp_path, monkeypatch):
    home = tmp_path / "home"
    orq = tmp_path / "proj/.orq"
    (orq / "tarefas").mkdir(parents=True)
    snaps = home / ".cache/agents-dash/claude"
    snaps.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: home)

    volta = int((AGORA + timedelta(hours=2)).timestamp())
    for nome, conta_dir, pct in (("s1", home / ".claude", 85), ("s2", home / ".claude-conta2", 85)):
        (snaps / f"{nome}.json").write_text(
            json.dumps({
                "_account_dir": str(conta_dir),
                "_written_at": AGORA.timestamp(),
                "rate_limits": {"five_hour": {"used_percentage": pct, "resets_at": volta}},
            })
        )

    # Conta 1 ativa: medir() protege claude; repassar com guardar_executor_orquestrador protege claude e libera claude2
    _bash_lib(home, "orq_conta_gravar 1")
    est1 = orq_fila.medir(orq, AGORA)
    assert est1.reserva_orq == "claude"
    assert orq_limite.guardar_executor_orquestrador(AGORA) == "claude"

    # Conta 2 ativa: medir() protege claude2; repassar com guardar_executor_orquestrador protege claude2 e libera claude
    _bash_lib(home, "orq_conta_gravar 2")
    est2 = orq_fila.medir(orq, AGORA)
    assert est2.reserva_orq == "claude2"
    assert orq_limite.guardar_executor_orquestrador(AGORA) == "claude2"

    # Prova no repassar(): codex sem cota, ambos claude e claude2 a 85% -> na conta 2, claude2 é guardado e tarefa vai para claude
    (orq / "limites.json").write_text(json.dumps({"codex": {"volta": (AGORA + timedelta(hours=2)).isoformat()}}))
    (orq / "tarefas/t9.md").write_text("# t9\nagentes: codex, claude2, claude\ncritica: sim\ncommit: sim\nfrente: x\n")
    (orq / "tarefas/t9.agente").write_text("codex")
    envios = []

    def enviar(ag, ide, manter):
        envios.append(ag)
        (orq / "tarefas" / f"{ide}.agente").write_text(ag)
        return True

    cod, novo = orq_limite.repassar(
        orq, "t9", "codex", "", AGORA, enviar, lambda _: "parado", lambda _: None, lambda _: None,
        guardar_claude=orq_limite.guardar_executor_orquestrador(AGORA),
    )
    assert (cod, novo) == (0, "claude") and envios == ["claude"]


def test_painel_agents_dash_mostra_conta_do_orquestrador_e_mantem_role(monkeypatch, tmp_path):
    monkeypatch.setattr(agents_dash, "HOME", tmp_path)
    _bash_lib(tmp_path, "orq_conta_gravar 2")
    snap = {"_account_dir": str(tmp_path / ".claude-conta2"), "context_window": {"total_input_tokens": 30_000}}
    txt = render_texto(agents_dash.bloco_agentes({}, {"orquestrador": snap}, {"tarefas": [], "eventos": []}, {}, tmp_path), 100)
    assert "ORQUESTRADOR (conta 2)" in txt
