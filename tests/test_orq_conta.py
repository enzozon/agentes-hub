"""Testes da conta do orquestrador (1 e 2): escolha persistida, trava do vigia, dev, vigia e reserva de 80%."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import runpy
import signal
import subprocess
import time
from datetime import datetime, timedelta
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

import orq_fila
import orq_limite
from conftest import RAIZ, agents_dash, render_texto

AGORA = datetime(2026, 12, 29, 11, 0).astimezone()


@pytest.fixture(autouse=True)
def _encerra_claudes_falsos(tmp_path):
    """No CI, o `claude` falso que sobra vira filho do PID 1 e engana os testes do orq-revezar."""
    yield
    subprocess.run(["pkill", "-KILL", "-f", f"{tmp_path}/"], check=False)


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
    sock = "s"
    (bin_ / "tmux").write_text(f'#!/usr/bin/env bash\nexec /usr/bin/tmux -L "{sock}" -f /dev/null "$@"\n')
    (bin_ / "tmux").chmod(0o755)
    # claude falso: grava cada chamada com conta e argumentos e fica vivo até receber sinal
    (bin_ / "claude").write_text(
        f"""#!/bin/bash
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
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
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


# ---------------------------------------------------------------- orq-conta (troca completa, travas, emergência e rollback)

FAKE_CLAUDE_COMPLETO = """#!/bin/bash
set -uo pipefail
CONTA_ATUAL="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
NOME_CONTA="conta1"
[[ "$CONTA_ATUAL" == *".claude-conta2" ]] && NOME_CONTA="conta2"

# Detector de dois orquestradores ao mesmo tempo
ATIVO_ARQ="$TESTE_DIR/orq-ativo-pid"
if [[ " $* " == *" -n orquestrador "* ]]; then
  if [ -f "$ATIVO_ARQ" ]; then
    antigo_pid="$(cat "$ATIVO_ARQ" 2>/dev/null || true)"
    if [ -n "$antigo_pid" ] && [ "$antigo_pid" != "$$" ] && kill -0 "$antigo_pid" 2>/dev/null; then
      echo "SOBREPOSICAO:$antigo_pid:$$" >> "$TESTE_DIR/sobreposicao.log"
    fi
  fi
  # No intervalo de abertura da troca, dispara opcionalmente o vigia e o revezar para provar que a trava segura ambos
  if [ "${TESTE_VIGIA_NA_ABERTURA:-0}" = 1 ]; then
    "$RAIZ_HUB/bin/agentes-vigia" >/dev/null 2>&1 || true
    "$RAIZ_HUB/bin/orq-revezar" >/dev/null 2>&1 || true
  fi
fi

printf '%s\\t%s\\n' "$CONTA_ATUAL" "$*" >> "$TESTE_DIR/claude-chamadas.log"

# Simula falha ao abrir na conta pedida
if [ "${FAKE_FALHAR_CONTA:-}" = "$NOME_CONTA" ]; then
  rm -f "$ATIVO_ARQ"
  exit 1
fi

limpa() {
  if [ -f "$ATIVO_ARQ" ] && [ "$(cat "$ATIVO_ARQ" 2>/dev/null)" = "$$" ]; then
    rm -f "$ATIVO_ARQ"
  fi
  exit 0
}
trap limpa TERM INT HUP

# Descobre --resume <sid> ou gera novo UUID
SID=""
ARGS=("$@")
for ((i=0; i<${#ARGS[@]}; i++)); do
  if [ "${ARGS[$i]}" = "--resume" ] && [ $((i+1)) -lt ${#ARGS[@]} ]; then
    SID="${ARGS[$((i+1))]}"
  fi
done
if [ -z "$SID" ]; then
  N=$(( $(cat "$TESTE_DIR/seq" 2>/dev/null || echo 10) + 1 ))
  echo "$N" > "$TESTE_DIR/seq"
  SID=$(printf '%08d-0000-4000-8000-000000000000' "$N")
fi

TRANS="$CONTA_ATUAL/projects/trans-$SID.jsonl"
mkdir -p "$(dirname "$TRANS")"
touch "$TRANS"

# Grava snapshot real usando bin/claude-statusline
USO5="${FAKE_USO_5H:-12}"
USO7="${FAKE_USO_7D:-35}"
RESET=$(( $(date +%s) + 7200 ))
SNAP_IN=$(printf '{"session_id":"%s","session_name":"orquestrador","cwd":"%s","workspace":{"project_dir":"%s","current_dir":"%s"},"transcript_path":"%s","model":{"display_name":"Opus"},"context_window":{"used_percentage":25,"total_input_tokens":75000},"rate_limits":{"five_hour":{"used_percentage":%s,"resets_at":%s},"seven_day":{"used_percentage":%s,"resets_at":%s}}}' \\
  "$SID" "$PWD" "$PWD" "$PWD" "$TRANS" "$USO5" "$RESET" "$USO7" "$RESET")
CLAUDE_CONFIG_DIR="$CONTA_ATUAL" "$RAIZ_HUB/bin/claude-statusline" <<<"$SNAP_IN" >/dev/null

printf '\n%.0s' {1..45}
if [ "${FAKE_TELA_LIMITE:-0}" = 1 ]; then
  printf "You've hit your weekly limit · resets 10am (America/Sao_Paulo)\\n❯ \\n"
else
  printf "Pronto (%s %s)\\n❯ " "$NOME_CONTA" "$SID"
fi
if [[ " $* " == *" -n orquestrador "* ]]; then
  echo "$$" > "$ATIVO_ARQ"
fi

while IFS= read -r linha; do
  printf '%s\\n' "$linha" >> "$TESTE_DIR/stdin-$NOME_CONTA.log"
  if [[ "$linha" == *"[revezamento]"*"Código "* ]]; then
    if [ "${FAKE_NAO_RESPONDER:-0}" = 1 ] || [ -f "$TESTE_DIR/nao-responder" ]; then
      printf "\\n(esc to interrupt)\\n❯ "
      continue
    fi
    cod="${linha##*Código }"
    cod="${cod%% *}"
    python3 -I -c 'import json,sys,datetime
p,txt,cod=sys.argv[1],sys.argv[2],sys.argv[3]
now=datetime.datetime.now(datetime.UTC).isoformat()
with open(p,"a") as f:
    f.write(json.dumps({"type":"user","timestamp":now,"origin":{"kind":"human"},"message":{"content":txt}})+"\\n")
    f.write(json.dumps({"type":"assistant","timestamp":now,"message":{"content":[{"type":"text","text":"Salvo.\\n\\n"+cod}]}})+"\\n")
' "$TRANS" "$linha" "$cod"
    printf "\\n● %s\\n❯ " "$cod"
  else
    printf "\\n● ok\\n❯ "
  fi
done
"""


def _ambiente_troca(tmp_path: Path):
    """Ambiente isolado com tmux -L próprio, HOME temporário, claude falso interativo e projeto git com .orq/."""
    home = tmp_path / "home"
    proj = tmp_path / "proj"
    bin_ = tmp_path / "bin"
    tmux_dir = tmp_path / "tmux-tmp"
    teste_dir = tmp_path / "estado-teste"
    proc_falso = tmp_path / "proc-falso"
    for d in (
        home / ".claude",
        home / ".claude-conta2",
        home / ".config/agentes-hub",
        home / ".cache/agents-dash/claude",
        home / ".local/state/crm",
        proj / ".orq/tarefas",
        proj / ".orq/fila-copias",
        bin_,
        tmux_dir,
        teste_dir,
        proc_falso / "1",
    ):
        d.mkdir(parents=True, exist_ok=True)

    # /proc falso limpo para isolar dos processos reais da máquina do desenvolvedor
    (proc_falso / "locks").write_text("")
    (proc_falso / "1/cmdline").write_bytes(b"/sbin/init\x00")

    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    (proj / ".gitignore").write_text(".orq/\n.worktrees/\n")
    (proj / ".orq/FILA.md").write_text("| 145 | Troca de conta |\n")
    (proj / ".orq/FILA-historico.md").write_text("| 28/12 | 140 | Anterior | no ar |\n")
    (proj / ".orq/estado.md").write_text("# Estado\nPonto atual.\n")
    (proj / ".orq/crons.md").write_text("# Lembretes\n| 17,47 * * * * | repete | Ronda |\n")
    (proj / ".orq/mensagens.jsonl").write_text("")
    # Cópia inicial válida em fila-copias
    data = "20261228-150000-000001"
    (proj / f".orq/fila-copias/FILA-{data}.md").write_text("| 145 | Troca de conta |\n")
    (proj / f".orq/fila-copias/estado-{data}.md").write_text("# Estado\nPonto atual.\n")
    (proj / f".orq/fila-copias/crons-{data}.md").write_text("# Lembretes\n| 17,47 * * * * | repete | Ronda |\n")
    (proj / f".orq/fila-copias/mensagens-{data}.jsonl").write_text("")

    # Login fictício (com sentinela que NUNCA pode aparecer em saída nenhuma)
    for cdir in (home / ".claude", home / ".claude-conta2"):
        (cdir / ".credentials.json").write_text('{"sentinela":"SEGREDO-CANARIO-NAO-IMPRIMIR"}\n')

    # Snapshot recente de cota nas duas contas
    agora_ts = time.time()
    reset_ts = int(agora_ts + 7200)
    for idx, cdir in ((1, home / ".claude"), (2, home / ".claude-conta2")):
        (home / ".cache/agents-dash/claude" / f"cota-{idx}.json").write_text(
            json.dumps({
                "session_id": f"0000000{idx}-0000-4000-8000-000000000000",
                "session_name": f"executor{'' if idx == 1 else '2'}",
                "_account_dir": str(cdir),
                "_written_at": agora_ts,
                "rate_limits": {
                    "five_hour": {"used_percentage": 15.0, "resets_at": reset_ts},
                    "seven_day": {"used_percentage": 40.0, "resets_at": reset_ts + 86400},
                },
            })
        )

    sock = "s"
    (bin_ / "tmux").write_text(f'#!/usr/bin/env bash\nexec /usr/bin/tmux -u -L "{sock}" -f /dev/null "$@"\n')
    (bin_ / "tmux").chmod(0o755)
    (bin_ / "claude").write_text(FAKE_CLAUDE_COMPLETO)
    (bin_ / "claude").chmod(0o755)
    (bin_ / "systemctl").write_text(
        f"""#!/usr/bin/env bash
if [ -f "{teste_dir}/systemctl-falha" ]; then exit 1; fi
if [ "$1" = "--user" ] && [ "$2" = "list-units" ]; then
  cat "{teste_dir}/units.txt" 2>/dev/null || true
  exit 0
fi
exit 0
"""
    )
    (bin_ / "systemctl").chmod(0o755)
    for stub in ("codex", "agy", "powershell.exe", "wt.exe"):
        (bin_ / stub).write_text("#!/usr/bin/env bash\nexit 0\n")
        (bin_ / stub).chmod(0o755)

    (home / ".config/agentes-hub/ultimo-dev").write_text(str(proj))
    env = {
        "HOME": str(home),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PATH": f"{bin_}:/usr/bin:/bin",
        "TMUX_TMPDIR": str(tmux_dir),
        "TESTE_DIR": str(teste_dir),
        "RAIZ_HUB": str(RAIZ),
        "ORQ_PROC_DIR": str(proc_falso),
        "CRM_RAIZ": str(home / ".local/state/crm"),
        "ORQ_VAULTS": str(tmp_path),
        "ORQ_DEVVAULT": "",
        "ORQ_REVEZAR_INTERVALO": "0.05",
        "ORQ_CONTA_POLL": "0.1",
        "ORQ_CONTA_TIMEOUT_SALVAR": "8",
        "ORQ_CONTA_TIMEOUT_ABRIR": "8",
        "DEV_SEM_JANELAS": "1",
        "DEV_SEM_PULL": "1",
        "TMUX_DEV_NOSTART": "1",
    }
    return home, proj, bin_, teste_dir, proc_falso, env


def _abre_dev_inicial(proj: Path, teste_dir: Path, env: dict[str, str]) -> None:
    subprocess.run([str(RAIZ / "bin/dev"), str(proj)], env=env, check=True, capture_output=True, text=True)
    for _ in range(50):
        if (teste_dir / "orq-ativo-pid").exists():
            break
        time.sleep(0.1)
    time.sleep(0.3)


def _roda_orq_conta(env: dict[str, str], *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(RAIZ / "bin/orq-conta"), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=25,
    )


def test_orq_conta_ida_e_volta_vivo_sem_resume_e_sem_dois_orquestradores(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _abre_dev_inicial(proj, teste_dir, env)
        env["TESTE_VIGIA_NA_ABERTURA"] = "1"
        atual = _roda_orq_conta(env, cwd=proj)
        assert atual.returncode == 0 and "conta 1" in atual.stdout

        # Ida: conta 1 -> conta 2
        ida = _roda_orq_conta(env, "2", cwd=proj)
        assert ida.returncode == 0, ida.stderr
        assert "SEGREDO-CANARIO-NAO-IMPRIMIR" not in (ida.stdout + ida.stderr)
        assert not (teste_dir / "sobreposicao.log").exists()
        assert (home / ".config/agentes-hub/conta-orquestrador").read_text().strip() == "2"
        assert "conta 2" in _roda_orq_conta(env, cwd=proj).stdout

        chamadas = (teste_dir / "claude-chamadas.log").read_text().splitlines()
        ultima_ida = chamadas[-1]
        assert ultima_ida.startswith(f"{home}/.claude-conta2\t")
        assert "--resume" not in ultima_ida

        # Texto de abertura exige ler .orq/, crons.md, recriar lembretes e ler MEMORY.md da conta 1
        retomada = (proj / ".orq/revezamento-retomada.md").read_text()
        slug = re.sub(r"[^A-Za-z0-9-]", "-", str(proj.resolve()))
        assert ".orq/FILA.md" in retomada and ".orq/crons.md" in retomada
        assert "CronCreate" in retomada
        assert f"{home}/.claude/projects/{slug}/memory/MEMORY.md" in retomada

        # Painel mantém @role orquestrador e barra mostra conta 2
        papel = subprocess.run(
            [str(bin_ / "tmux"), "list-panes", "-s", "-t", "orq", "-F", "#{@role}"],
            env=env, capture_output=True, text=True, check=True,
        ).stdout.strip()
        assert papel == "orquestrador"
        barra = subprocess.run(
            [str(bin_ / "tmux"), "show-option", "-qv", "-t", "orq", "status-left"],
            env=env, capture_output=True, text=True, check=True,
        ).stdout
        assert "conta 2" in barra

        # Volta: conta 2 -> conta 1
        time.sleep(0.3)
        volta = _roda_orq_conta(env, "1", cwd=proj)
        assert volta.returncode == 0, volta.stderr
        assert not (teste_dir / "sobreposicao.log").exists()
        assert (home / ".config/agentes-hub/conta-orquestrador").read_text().strip() == "1"
        assert "conta 1" in _roda_orq_conta(env, cwd=proj).stdout
        ultima_volta = (teste_dir / "claude-chamadas.log").read_text().splitlines()[-1]
        assert ultima_volta.startswith(f"{home}/.claude\t")
        assert "--resume" not in ultima_volta
    finally:
        _fecha_tmux(bin_, env)


def test_orq_conta_recusa_destino_sem_login(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        (home / ".claude-conta2/.credentials.json").unlink()
        _abre_dev_inicial(proj, teste_dir, env)
        pid_antes = (teste_dir / "orq-ativo-pid").read_text().strip()

        r = _roda_orq_conta(env, "2", cwd=proj)
        assert r.returncode != 0 and "sem login" in r.stderr.lower()
        assert (teste_dir / "orq-ativo-pid").read_text().strip() == pid_antes
        assert orq_limite.conta_orquestrador(home) == 1
    finally:
        _fecha_tmux(bin_, env)


@pytest.mark.parametrize("motivo_cota", ["5h", "semana", "limites_json"])
def test_orq_conta_recusa_destino_sem_cota(tmp_path, motivo_cota):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        agora_ts = time.time()
        snap_c2 = home / ".cache/agents-dash/claude/cota-2.json"
        dados = json.loads(snap_c2.read_text())
        if motivo_cota == "5h":
            dados["rate_limits"]["five_hour"]["used_percentage"] = 100.0
        elif motivo_cota == "semana":
            dados["rate_limits"]["seven_day"]["used_percentage"] = 100.0
        else:
            (proj / ".orq/limites.json").write_text(
                json.dumps({"claude2": {"volta": datetime.fromtimestamp(agora_ts + 3600).astimezone().isoformat()}})
            )
        snap_c2.write_text(json.dumps(dados))
        _abre_dev_inicial(proj, teste_dir, env)
        pid_antes = (teste_dir / "orq-ativo-pid").read_text().strip()

        # Mesmo passando --aceitar-cota-velha, destino sem cota é sempre recusado
        r = _roda_orq_conta(env, "2", "--aceitar-cota-velha", cwd=proj)
        assert r.returncode != 0 and "sem cota" in r.stderr.lower()
        assert (teste_dir / "orq-ativo-pid").read_text().strip() == pid_antes
        assert orq_limite.conta_orquestrador(home) == 1
    finally:
        _fecha_tmux(bin_, env)


def test_orq_conta_leitura_velha_recusa_por_padrao_e_segue_com_opcao_explicita(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        snap_c2 = home / ".cache/agents-dash/claude/cota-2.json"
        dados = json.loads(snap_c2.read_text())
        dados["_written_at"] = time.time() - 3600  # 1 h atrás (> limite de frescor)
        snap_c2.write_text(json.dumps(dados))
        _abre_dev_inicial(proj, teste_dir, env)
        pid_antes = (teste_dir / "orq-ativo-pid").read_text().strip()

        recusa = _roda_orq_conta(env, "2", cwd=proj)
        assert recusa.returncode != 0 and "--aceitar-cota-velha" in recusa.stderr
        assert (teste_dir / "orq-ativo-pid").read_text().strip() == pid_antes

        aceita = _roda_orq_conta(env, "2", "--aceitar-cota-velha", cwd=proj)
        assert aceita.returncode == 0, aceita.stderr
        assert "aviso" in aceita.stderr.lower()
        assert orq_limite.conta_orquestrador(home) == 2
    finally:
        _fecha_tmux(bin_, env)


def test_orq_conta_trava_ativa_bloqueia_segunda_troca_mas_trava_velha_passa(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    outro = subprocess.Popen(["sleep", "30"])
    try:
        _abre_dev_inicial(proj, teste_dir, env)
        assert _bash_lib(home, f"orq_troca_conta_travar 120 {outro.pid}").returncode == 0
        bloq = _roda_orq_conta(env, "2", cwd=proj)
        assert bloq.returncode != 0 and "em andamento" in bloq.stderr

        # Expira a validade (trava velha): orq-conta limpa e executa a troca normalmente
        trava = home / ".config/agentes-hub/troca-conta.lock"
        trava.write_text(f"{outro.pid} {int(time.time()) - 10}\n")
        ok = _roda_orq_conta(env, "2", cwd=proj)
        assert ok.returncode == 0, ok.stderr
        assert orq_limite.conta_orquestrador(home) == 2
    finally:
        outro.kill()
        outro.wait()
        _fecha_tmux(bin_, env)


def test_orq_conta_vivo_sem_resposta_ou_com_trava_do_revezar_recusa(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _abre_dev_inicial(proj, teste_dir, env)
        # 1) Vivo, mas sem responder ao pedido de salvamento dentro do prazo -> recusa e sugere --emergencia
        (teste_dir / "nao-responder").touch()
        sem_resp = _roda_orq_conta({**env, "ORQ_CONTA_TIMEOUT_SALVAR": "1.2"}, "2", cwd=proj)
        assert sem_resp.returncode != 0 and "--emergencia" in sem_resp.stderr
        assert orq_limite.conta_orquestrador(home) == 1
        (teste_dir / "nao-responder").unlink()

        # 2) Vivo e responde com código, mas há mensagem do Enzo aberta em mensagens.jsonl -> trava do revezar barra!
        (proj / ".orq/mensagens.jsonl").write_text(
            json.dumps({"id": "mpen01", "ts": 1, "hora": "10:00", "sid": "s", "texto": "pergunta", "situacao": "sem resposta"}) + "\n"
        )
        # Limpa o "(esc to interrupt)" deixado pelo teste anterior reabrindo limpo na conta 1
        subprocess.run([str(bin_ / "tmux"), "kill-session", "-t", "orq"], env=env, check=True)
        (teste_dir / "orq-ativo-pid").unlink(missing_ok=True)
        _abre_dev_inicial(proj, teste_dir, env)
        barrado = _roda_orq_conta(env, "2", cwd=proj)
        assert barrado.returncode != 0 and "mpen01" in barrado.stderr
        assert orq_limite.conta_orquestrador(home) == 1
    finally:
        _fecha_tmux(bin_, env)


def test_orq_conta_sessao_nova_nao_abre_volta_para_conta_e_escolha_anteriores(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    env["FAKE_FALHAR_CONTA"] = "conta2"
    env["ORQ_CONTA_TIMEOUT_ABRIR"] = "2"
    try:
        _abre_dev_inicial(proj, teste_dir, env)
        assert not (home / ".config/agentes-hub/conta-orquestrador").exists()

        r = _roda_orq_conta(env, "2", cwd=proj)
        assert r.returncode != 0
        assert "conta 1" in r.stderr.lower() or "volt" in r.stderr.lower()
        # Escolha anterior preservada (conta 1; arquivo ausente continua ausente)
        assert not (home / ".config/agentes-hub/conta-orquestrador").exists()
        assert orq_limite.conta_orquestrador(home) == 1

        # Orquestrador voltou a rodar na conta 1!
        for _ in range(30):
            if (teste_dir / "orq-ativo-pid").exists():
                break
            time.sleep(0.1)
        assert (teste_dir / "orq-ativo-pid").exists()
        ultima = (teste_dir / "claude-chamadas.log").read_text().splitlines()[-1]
        assert ultima.startswith(f"{home}/.claude\t")
        barra = subprocess.run(
            [str(bin_ / "tmux"), "show-option", "-qv", "-t", "orq", "status-left"],
            env=env, capture_output=True, text=True, check=True,
        ).stdout
        assert "conta 1" in barra
    finally:
        _fecha_tmux(bin_, env)


def test_orq_conta_emergencia_usa_ultima_copia_e_lista_o_que_pode_faltar(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    env["FAKE_TELA_LIMITE"] = "1"
    env["FAKE_NAO_RESPONDER"] = "1"
    try:
        _abre_dev_inicial(proj, teste_dir, env)
        # Evento novo e mensagem aberta depois da cópia de fila-copias
        (proj / ".orq/eventos.jsonl").write_text(
            json.dumps({"ts": time.time() + 10, "de": "orquestrador", "para": "codex", "tarefa": "t999", "tipo": "envio", "resumo": "x"}) + "\n"
        )
        (proj / ".orq/mensagens.jsonl").write_text(
            json.dumps({"id": "mabc123", "ts": time.time(), "hora": "10:00", "sid": "s", "texto": "oi", "situacao": "sem resposta"}) + "\n"
        )

        # Sem --emergencia: recusa e indica --emergencia
        sem = _roda_orq_conta(env, "2", cwd=proj)
        assert sem.returncode != 0 and "--emergencia" in sem.stderr
        assert orq_limite.conta_orquestrador(home) == 1

        # Com --emergencia (limpa FAKE_TELA_LIMITE para a sessão nova abrir saudável na conta 2)
        ok = _roda_orq_conta({**env, "FAKE_TELA_LIMITE": "0"}, "2", "--emergencia", cwd=proj)
        assert ok.returncode == 0, ok.stderr
        saida = ok.stdout + ok.stderr
        assert "FILA-20261228-150000-000001.md" in saida
        assert "mabc123" in saida and "t999" in saida
        retomada = (proj / ".orq/revezamento-retomada.md").read_text()
        assert "FILA-20261228-150000-000001.md" in retomada and "mabc123" in retomada
        assert orq_limite.conta_orquestrador(home) == 2
    finally:
        _fecha_tmux(bin_, env)


@pytest.mark.parametrize(
    "cenario",
    [
        "trava_atualizar",
        "trava_backup",
        "trava_bradesco",
        "robos_parados",
        "unit_ezze_gravar",
        "unit_api_reloading",
        "proc_atualizar",
        "proc_carregar_dados",
        "proc_alembic",
        "sem_sinal_systemd",
        "sem_sinal_proc",
    ],
)
def test_orq_conta_recusa_publicacao_migracao_gravacao_ou_falta_de_sinal(tmp_path, cenario):
    import fcntl

    home, proj, bin_, teste_dir, proc_falso, env = _ambiente_troca(tmp_path)
    crm = home / ".local/state/crm"
    lk_file = None
    try:
        # Daemons permanentes ativos são normais
        (teste_dir / "units.txt").write_text(
            "crm-api.service loaded active running CRM API\n"
            "crm-robo-mapfre.service loaded active running Robô MAPFRE\n"
        )
        if cenario in ("trava_atualizar", "trava_backup", "trava_bradesco"):
            alvo = {
                "trava_atualizar": crm / ".atualizar.lock",
                "trava_backup": crm / ".backup.lock",
                "trava_bradesco": crm / "bradesco/trava",
            }[cenario]
            alvo.parent.mkdir(parents=True, exist_ok=True)
            lk_file = alvo.open("a+")
            fcntl.flock(lk_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            st = alvo.stat()
            (proc_falso / "locks").write_text(
                f"1: FLOCK  ADVISORY  WRITE 999 {os.major(st.st_dev):02x}:{os.minor(st.st_dev):02x}:{st.st_ino} 0 EOF\n"
            )
        elif cenario == "robos_parados":
            (crm / ".robos-parados").write_text("crm-robo-mapfre.service\n")
        elif cenario == "unit_ezze_gravar":
            with (teste_dir / "units.txt").open("a") as f:
                f.write("crm-ezze-gravar.service loaded activating start Gravação Ezze\n")
        elif cenario == "unit_api_reloading":
            (teste_dir / "units.txt").write_text("crm-api.service loaded reloading reload CRM API\n")
        elif cenario == "proc_atualizar":
            (proc_falso / "222").mkdir()
            (proc_falso / "222/cmdline").write_bytes(b"bash\x00/home/x/.local/state/crm/deploy/atualizar.sh\x00" + b"a" * 40 + b"\x00")
        elif cenario == "proc_carregar_dados":
            (proc_falso / "223").mkdir()
            (proc_falso / "223/cmdline").write_bytes(b"bash\x00/home/x/.local/state/crm/deploy/carregar_dados.sh\x00crm_origem\x00")
        elif cenario == "proc_alembic":
            (proc_falso / "224").mkdir()
            (proc_falso / "224/cmdline").write_bytes(b"/x/.venv/bin/alembic\x00upgrade\x00head\x00")
        elif cenario == "sem_sinal_systemd":
            (teste_dir / "systemctl-falha").touch()
        elif cenario == "sem_sinal_proc":
            env["ORQ_PROC_DIR"] = str(tmp_path / "proc-inexistente")

        r = _roda_orq_conta(env, "2", "--emergencia", cwd=proj)
        assert r.returncode != 0, f"deveria recusar no cenário {cenario}"
        assert orq_limite.conta_orquestrador(home) == 1
    finally:
        if lk_file is not None:
            lk_file.close()
        _fecha_tmux(bin_, env)


# ---------------------------------------------------------------- regressão t145b (itens 1 a 11)


def _chamadas_orq(teste_dir: Path) -> list[str]:
    log = teste_dir / "claude-chamadas.log"
    if not log.exists():
        return []
    return [ln for ln in log.read_text().splitlines() if "-n orquestrador" in ln]


def _barra_orq(bin_: Path, env: dict[str, str]) -> str:
    return subprocess.run(
        [str(bin_ / "tmux"), "show-option", "-qv", "-t", "orq", "status-left"],
        env=env,
        capture_output=True,
        text=True,
    ).stdout.strip()


def test_orq_conta_usa_processo_aberto_sem_arquivo_para_barra_reserva_vigia_e_anterior(tmp_path, monkeypatch):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _bash_lib(home, "orq_conta_gravar 2")
        _abre_dev_inicial(proj, teste_dir, env)
        arq_conta = home / ".config/agentes-hub/conta-orquestrador"
        arq_conta.unlink()

        # Sem arquivo, o vigia mantém a barra em conta 2 e grava a conta realmente aberta no 1o uso
        subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env, check=True, capture_output=True)
        assert "conta 2" in _barra_orq(bin_, env)
        assert arq_conta.read_text().strip() == "2"

        # Mesmo apagando o arquivo de novo ou trocando o arquivo para 1, reserva e `anterior` vêm do processo aberto
        arq_conta.unlink()
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("PATH", env["PATH"])
        monkeypatch.setenv("TMUX_TMPDIR", env["TMUX_TMPDIR"])
        assert orq_limite.conta_orquestrador(home) == 2
        assert orq_fila.medir(proj / ".orq", AGORA).reserva_orq == "claude2"

        mostra = _roda_orq_conta(env, cwd=proj)
        assert mostra.returncode == 0 and "conta 2" in mostra.stdout
        assert arq_conta.read_text().strip() == "2"

        # Se a escolha gravada for 1 mas o painel está na conta 2 e a ida para 1 falhar, restaura a conta 2 (processo aberto)
        _bash_lib(home, "orq_conta_gravar 1")
        subprocess.run([str(bin_ / "tmux"), "set-environment", "-g", "FAKE_FALHAR_CONTA", "conta1"], env=env, check=True)
        falha_c1 = _roda_orq_conta({**env, "ORQ_CONTA_TIMEOUT_ABRIR": "1.5"}, "1", cwd=proj)
        assert falha_c1.returncode != 0 and "conta 2" in falha_c1.stderr
        assert "conta 2" in _barra_orq(bin_, env)
        assert _chamadas_orq(teste_dir)[-1].startswith(f"{home}/.claude-conta2\t")
    finally:
        _fecha_tmux(bin_, env)


def test_vigia_reabre_conta_do_snapshot_quando_arquivo_ausente(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _bash_lib(home, "orq_conta_gravar 2")
        _abre_dev_inicial(proj, teste_dir, env)
        (home / ".config/agentes-hub/conta-orquestrador").unlink()
        pid = int((teste_dir / "orq-ativo-pid").read_text().strip())
        os.kill(pid, 15)
        for _ in range(30):
            if not (teste_dir / "orq-ativo-pid").exists():
                break
            time.sleep(0.1)

        n_antes = len(_chamadas_orq(teste_dir))
        for _ in range(2):
            subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env, check=True, capture_output=True)
        for _ in range(30):
            if len(_chamadas_orq(teste_dir)) > n_antes:
                break
            time.sleep(0.1)
        assert _chamadas_orq(teste_dir)[-1].startswith(f"{home}/.claude-conta2\t")
        assert (home / ".config/agentes-hub/conta-orquestrador").read_text().strip() == "2"
    finally:
        _fecha_tmux(bin_, env)


def test_orq_conta_troca_pendente_reconciliada_no_sigkill(tmp_path):
    import signal

    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _abre_dev_inicial(proj, teste_dir, env)
        f = bin_ / "claude"
        f.write_text(f.read_text().replace("# Grava snapshot real", "sleep 2.5\n# Grava snapshot real"))
        q = subprocess.Popen(
            [str(RAIZ / "bin/orq-conta"), "2"],
            cwd=proj,
            env={**env, "ORQ_CONTA_TIMEOUT_ABRIR": "12"},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            for _ in range(150):
                if len(_chamadas_orq(teste_dir)) > 1:
                    break
                time.sleep(0.05)
            assert len(_chamadas_orq(teste_dir)) > 1
            q.send_signal(signal.SIGKILL)
        finally:
            q.wait(timeout=10)

        # Espera o novo Claude gravar snapshot na conta 2; o vigia acerta escolha e barra pelo processo
        for _ in range(50):
            if (teste_dir / "orq-ativo-pid").exists():
                break
            time.sleep(0.1)
        time.sleep(0.3)
        subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env, check=True, capture_output=True)
        assert _bash_lib(home, "orq_conta_atual").stdout.strip() == "2"
        assert "conta 2" in _barra_orq(bin_, env)
        assert not (home / ".config/agentes-hub/troca-pendente").exists()
    finally:
        _fecha_tmux(bin_, env)


@pytest.mark.parametrize("sig_nome", ["SIGHUP", "SIGTERM"])
def test_orq_conta_trata_sighup_e_sigterm_limpando_trava_e_restaurando(tmp_path, sig_nome):
    import signal

    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _abre_dev_inicial(proj, teste_dir, env)
        f = bin_ / "claude"
        f.write_text(f.read_text().replace("# Grava snapshot real", "sleep 3\n# Grava snapshot real"))
        q = subprocess.Popen(
            [str(RAIZ / "bin/orq-conta"), "2"],
            cwd=proj,
            env={**env, "ORQ_CONTA_TIMEOUT_ABRIR": "12"},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(150):
            if len(_chamadas_orq(teste_dir)) > 1:
                break
            time.sleep(0.05)
        assert len(_chamadas_orq(teste_dir)) > 1
        q.send_signal(getattr(signal, sig_nome))
        _, err = q.communicate(timeout=15)
        assert q.returncode != 0
        assert not (home / ".config/agentes-hub/troca-conta.lock").exists()
        assert not (home / ".config/agentes-hub/troca-pendente").exists()
        assert _bash_lib(home, "orq_conta_atual").stdout.strip() == "1"
        assert "conta 1" in _barra_orq(bin_, env)
        assert _chamadas_orq(teste_dir)[-1].startswith(f"{home}/.claude\t"), err
    finally:
        _fecha_tmux(bin_, env)


def test_dev_vigia_e_tmux_dev_limpam_claude_config_dir_herdado(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        env_sujo = {**env, "CLAUDE_CONFIG_DIR": str(home / ".claude-conta2")}
        _abre_dev_inicial(proj, teste_dir, env_sujo)
        assert _chamadas_orq(teste_dir)[-1].startswith(f"{home}/.claude\t")
        assert "conta 1" in _barra_orq(bin_, env)

        # Mata o orquestrador e confirma que o vigia também envia `unset CLAUDE_CONFIG_DIR;`
        pid = int((teste_dir / "orq-ativo-pid").read_text().strip())
        os.kill(pid, 15)
        for _ in range(30):
            if not (teste_dir / "orq-ativo-pid").exists():
                break
            time.sleep(0.1)
        n_antes = len(_chamadas_orq(teste_dir))
        for _ in range(2):
            subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env_sujo, check=True, capture_output=True)
        for _ in range(30):
            if len(_chamadas_orq(teste_dir)) > n_antes:
                break
            time.sleep(0.1)
        assert _chamadas_orq(teste_dir)[-1].startswith(f"{home}/.claude\t")

        # tmux-dev com TMUX_DEV_NOSTART=0 também limpa CLAUDE_CONFIG_DIR para o executor `claude`
        subprocess.run([str(bin_ / "tmux"), "kill-session", "-t", "crm-dev"], env=env, check=True)
        subprocess.run(
            [str(RAIZ / "bin/tmux-dev"), "crm-dev", str(proj)],
            env={**env_sujo, "TMUX_DEV_NOSTART": "0", "TMUX_DEV_NOATTACH": "1"},
            check=True,
        )
        for _ in range(30):
            execs = [ln for ln in (teste_dir / "claude-chamadas.log").read_text().splitlines() if ln.rstrip().endswith("-n executor")]
            if execs:
                break
            time.sleep(0.1)
        assert execs[-1].startswith(f"{home}/.claude\t")
    finally:
        _fecha_tmux(bin_, env)


def test_orq_conta_erro_retomada_nao_fecha_antigo_e_erro_depois_de_fechar_restaura(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _abre_dev_inicial(proj, teste_dir, env)
        pid_antes = (teste_dir / "orq-ativo-pid").read_text().strip()

        # 1) Erro ao gravar retomada acontece ANTES de fechar: antigo continua vivo e recebe aviso de cancelamento
        (proj / ".orq/revezamento-retomada.md").mkdir()
        r1 = _roda_orq_conta(env, "2", cwd=proj)
        assert r1.returncode != 0 and "Traceback" not in r1.stderr
        assert (teste_dir / "orq-ativo-pid").read_text().strip() == pid_antes
        assert "troca cancelada, continue" in (teste_dir / "stdin-conta1.log").read_text()
        (proj / ".orq/revezamento-retomada.md").rmdir()

        # 2) Erro DEPOIS de fechar (falha ao gravar ultima.json após abrir): try/except chama restaurar_anterior
        cache_rev = home / ".cache/orq-revezar"
        cache_rev.mkdir(parents=True, exist_ok=True)
        (cache_rev / "ultima.json").mkdir()
        r2 = _roda_orq_conta(env, "2", cwd=proj)
        assert r2.returncode != 0 and "Traceback" not in r2.stderr
        assert "conta 1" in r2.stderr.lower()
        assert _chamadas_orq(teste_dir)[-1].startswith(f"{home}/.claude\t")
        assert _bash_lib(home, "orq_conta_atual").stdout.strip() == "1"
    finally:
        _fecha_tmux(bin_, env)


def test_orq_conta_quando_nenhuma_conta_abre_avisa_nenhum_aberto_e_comando_manual(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _abre_dev_inicial(proj, teste_dir, env)
        (bin_ / "claude").write_text("#!/bin/bash\nexit 1\n")
        (bin_ / "claude").chmod(0o755)
        r = _roda_orq_conta({**env, "ORQ_CONTA_TIMEOUT_ABRIR": "1.5"}, "2", cwd=proj)
        assert r.returncode != 0
        assert "NENHUM orquestrador está aberto" in r.stderr
        assert "--append-system-prompt-file" in r.stderr and "claude" in r.stderr
        assert not (teste_dir / "orq-ativo-pid").exists()
    finally:
        _fecha_tmux(bin_, env)


def test_orq_conta_fechar_com_sigterm_143_nao_reabre_conta_antiga_pelo_ou(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        f = bin_ / "claude"
        f.write_text(f.read_text().replace("  exit 0\n}\ntrap limpa", "  exit 143\n}\ntrap limpa"))
        _abre_dev_inicial(proj, teste_dir, env)
        # Mata o orq e reabre pelo dev para gerar comando com `claude --resume ... || claude ...`
        subprocess.run([str(bin_ / "tmux"), "kill-session", "-t", "orq"], env=env, check=True)
        (teste_dir / "orq-ativo-pid").unlink(missing_ok=True)
        _abre_dev_inicial(proj, teste_dir, env)

        n_antes = len(_chamadas_orq(teste_dir))
        r = _roda_orq_conta(env, "2", cwd=proj)
        assert r.returncode == 0, r.stderr
        novas = _chamadas_orq(teste_dir)[n_antes:]
        assert len(novas) == 1 and novas[0].startswith(f"{home}/.claude-conta2\t")
        assert not (teste_dir / "sobreposicao.log").exists()
    finally:
        _fecha_tmux(bin_, env)


def test_orq_conta_aceita_snapshot_antes_de_texto_login_e_recusa_sem_snapshot_no_fim(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _abre_dev_inicial(proj, teste_dir, env)
        f = bin_ / "claude"
        orig = f.read_text()

        # 1) Texto da conversa cita "not logged in", mas o snapshot chega -> aceita!
        f.write_text(
            orig.replace(
                "# Grava snapshot real",
                "echo 'Li na FILA: robo Suhai mostrou not logged in'; sleep 0.6\n# Grava snapshot real",
            )
        )
        ok = _roda_orq_conta(env, "2", cwd=proj)
        assert ok.returncode == 0, ok.stderr
        assert _bash_lib(home, "orq_conta_atual").stdout.strip() == "2"

        # 2) Tela pede login e NÃO grava snapshot até o fim do prazo -> recusa por login e volta à conta 2
        f.write_text(
            "#!/bin/bash\ntrap 'exit 0' TERM INT HUP\nif [ \"${CLAUDE_CONFIG_DIR:-}\" = \"\" ]; then\n"
            "  echo 'Please run /login'\n  while true; do sleep 0.2; done\nfi\n"
            + orig.split("#!/bin/bash\n", 1)[1]
        )
        f.chmod(0o755)
        rec = _roda_orq_conta({**env, "ORQ_CONTA_TIMEOUT_ABRIR": "1.5"}, "1", cwd=proj)
        assert rec.returncode != 0 and "login" in rec.stderr.lower()
        assert _bash_lib(home, "orq_conta_atual").stdout.strip() == "2"
    finally:
        _fecha_tmux(bin_, env)


def test_orq_conta_recusa_apos_pedido_de_salvar_envia_troca_cancelada_continue(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _abre_dev_inicial(proj, teste_dir, env)
        (proj / ".orq/mensagens.jsonl").write_text(
            json.dumps({"id": "mpen01", "ts": 1, "hora": "10:00", "sid": "s", "texto": "pergunta", "situacao": "sem resposta"}) + "\n"
        )
        r = _roda_orq_conta(env, "2", cwd=proj)
        assert r.returncode != 0 and "mpen01" in r.stderr
        stdin_log = (teste_dir / "stdin-conta1.log").read_text().splitlines()
        assert any("[revezamento]" in ln for ln in stdin_log)
        assert stdin_log[-1] == "troca cancelada, continue"
    finally:
        _fecha_tmux(bin_, env)


def test_orq_conta_mesma_conta_com_tudo_fechado_retorna_erro(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        r = _roda_orq_conta(env, "1", cwd=proj)
        assert r.returncode != 0
        assert "fechado" in r.stderr.lower()
        assert not (teste_dir / "orq-ativo-pid").exists()
    finally:
        _fecha_tmux(bin_, env)


def test_orq_conta_recusa_emergencia_de_dentro_do_painel_orquestrador(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _abre_dev_inicial(proj, teste_dir, env)
        pane_id = subprocess.run(
            [str(bin_ / "tmux"), "display-message", "-p", "-t", "orq", "#{pane_id}"],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        pid_antes = (teste_dir / "orq-ativo-pid").read_text().strip()

        r = _roda_orq_conta({**env, "TMUX_PANE": pane_id}, "2", "--emergencia", cwd=proj)
        assert r.returncode != 0
        assert "painel do orquestrador" in r.stderr.lower()
        assert (teste_dir / "orq-ativo-pid").read_text().strip() == pid_antes
        assert _bash_lib(home, "orq_conta_atual").stdout.strip() == "1"
    finally:
        _fecha_tmux(bin_, env)


def test_orq_conta_confere_posse_da_trava_antes_de_fechar_e_antes_de_abrir(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    proc = subprocess.Popen(["sleep", "30"])
    outro = subprocess.Popen(["sleep", "30"])
    try:
        assert _bash_lib(home, f"orq_troca_conta_travar 60 {proc.pid}").returncode == 0
        assert _bash_lib(home, f"orq_troca_conta_dono 60 {proc.pid}").returncode == 0
        # Se a trava venceu (ex.: notebook suspenso), orq_troca_conta_dono recusa em vez de recriar
        trava = home / ".config/agentes-hub/troca-conta.lock"
        partes = trava.read_text().split()
        trava.write_text(f"{partes[0]} {int(time.time()) - 5} {partes[2] if len(partes) > 2 else ''}\n")
        assert _bash_lib(home, f"orq_troca_conta_dono 60 {proc.pid}").returncode != 0
        assert not trava.exists() or int(trava.read_text().split()[1]) < int(time.time())
        # E outro dono também falha
        assert _bash_lib(home, f"orq_troca_conta_travar 60 {outro.pid}").returncode == 0
        assert _bash_lib(home, f"orq_troca_conta_dono 60 {proc.pid}").returncode != 0
    finally:
        proc.kill()
        proc.wait()
        outro.kill()
        outro.wait()

    # Ponta a ponta: se perder a posse durante o salvamento, recusa ANTES de fechar e avisa para continuar
    home2, proj2, bin2, teste_dir2, _, env2 = _ambiente_troca(tmp_path / "e2e")
    outro2 = subprocess.Popen(["sleep", "30"])
    try:
        f2 = bin2 / "claude"
        f2.write_text(
            f2.read_text().replace(
                'cod="${linha##*Código }"',
                'while [ -f "$TESTE_DIR/pausa-resposta" ]; do sleep 0.05; done\n    cod="${linha##*Código }"',
            )
        )
        _abre_dev_inicial(proj2, teste_dir2, env2)
        pid_antes = (teste_dir2 / "orq-ativo-pid").read_text().strip()
        (teste_dir2 / "pausa-resposta").touch()
        q = subprocess.Popen(
            [str(RAIZ / "bin/orq-conta"), "2"],
            cwd=proj2,
            env=env2,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        trava2 = home2 / ".config/agentes-hub/troca-conta.lock"
        for _ in range(100):
            if trava2.exists() and (teste_dir2 / "stdin-conta1.log").exists():
                break
            time.sleep(0.05)
        # Simula expiração e tomada por outro processo durante o salvamento
        trava2.write_text(f"{outro2.pid} {int(time.time()) + 120}\n")
        (teste_dir2 / "pausa-resposta").unlink()
        _, err = q.communicate(timeout=15)
        assert q.returncode != 0 and "trava" in err.lower()
        assert (teste_dir2 / "orq-ativo-pid").read_text().strip() == pid_antes
        assert "troca cancelada, continue" in (teste_dir2 / "stdin-conta1.log").read_text()
    finally:
        outro2.kill()
        outro2.wait()
        _fecha_tmux(bin2, env2)


# ---------------------------------------------------------------- regressão t145c (achados 1 a 7 + travas/unset)


def test_painel_morto_sigkill_reabre_pelo_vigia_e_dev_respeitando_trava(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    outro = subprocess.Popen(["sleep", "30"])
    try:
        f = bin_ / "claude"
        f.write_text(
            f.read_text().replace(
                "  exit 0\n}\ntrap limpa",
                '  touch "$TESTE_DIR/recebeu-term"; sleep 1.5; exit 0\n}\ntrap limpa',
            )
        )
        _abre_dev_inicial(proj, teste_dir, env)
        q = subprocess.Popen([str(RAIZ / "bin/orq-conta"), "2"], cwd=proj, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        for _ in range(300):
            if (teste_dir / "recebeu-term").exists():
                break
            time.sleep(0.02)
        assert (teste_dir / "recebeu-term").exists()
        time.sleep(0.1)
        q.kill()
        q.wait(timeout=10)
        for _ in range(40):
            if not (teste_dir / "orq-ativo-pid").exists():
                break
            time.sleep(0.1)

        assert subprocess.run([str(bin_ / "tmux"), "display-message", "-p", "-t", "orq", "#{pane_dead}"], env=env, capture_output=True, text=True).stdout.strip() == "1"

        # Com a trava segurada por processo vivo, nem vigia nem dev podem reabrir
        assert _bash_lib(home, f"orq_troca_conta_travar 120 {outro.pid}").returncode == 0
        for _ in range(3):
            subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env, check=True, capture_output=True)
        assert subprocess.run([str(bin_ / "tmux"), "display-message", "-p", "-t", "orq", "#{pane_dead}"], env=env, capture_output=True, text=True).stdout.strip() == "1"
        dev_bloq = subprocess.run([str(RAIZ / "bin/dev"), str(proj)], env=env, capture_output=True, text=True)
        assert dev_bloq.returncode != 0
        assert not (teste_dir / "orq-ativo-pid").exists()

        # Trava liberada: vigia reabre o painel morto e desliga remain-on-exit
        outro.kill()
        outro.wait()
        assert _bash_lib(home, f"orq_troca_conta_destravar {outro.pid}").returncode == 0
        n_antes = len(_chamadas_orq(teste_dir))
        for _ in range(3):
            subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env, check=True, capture_output=True)
        for _ in range(40):
            if len(_chamadas_orq(teste_dir)) > n_antes and (teste_dir / "orq-ativo-pid").exists():
                break
            time.sleep(0.1)
        assert (teste_dir / "orq-ativo-pid").exists()
        assert subprocess.run([str(bin_ / "tmux"), "display-message", "-p", "-t", "orq", "#{pane_dead}"], env=env, capture_output=True, text=True).stdout.strip() == "0"
        assert "remain-on-exit" not in subprocess.run([str(bin_ / "tmux"), "show-options", "-p", "-t", "orq"], env=env, capture_output=True, text=True).stdout

        # Também reabre pelo comando `dev` quando o painel está morto e remain-on-exit on
        pane_id = subprocess.run([str(bin_ / "tmux"), "display-message", "-p", "-t", "orq", "#{pane_id}"], env=env, capture_output=True, text=True).stdout.strip()
        pane_pid = subprocess.run([str(bin_ / "tmux"), "display-message", "-p", "-t", "orq", "#{pane_pid}"], env=env, capture_output=True, text=True).stdout.strip()
        subprocess.run([str(bin_ / "tmux"), "set-option", "-p", "-t", pane_id, "remain-on-exit", "on"], env=env, check=True)
        subprocess.run(["pkill", "-KILL", "-P", pane_pid], check=False)
        os.kill(int(pane_pid), signal.SIGKILL)
        for _ in range(30):
            if subprocess.run([str(bin_ / "tmux"), "display-message", "-p", "-t", "orq", "#{pane_dead}"], env=env, capture_output=True, text=True).stdout.strip() == "1":
                break
            time.sleep(0.1)
        (teste_dir / "orq-ativo-pid").unlink(missing_ok=True)
        n_antes2 = len(_chamadas_orq(teste_dir))
        dev_ok = subprocess.run([str(RAIZ / "bin/dev"), str(proj)], env=env, capture_output=True, text=True)
        assert dev_ok.returncode == 0, dev_ok.stderr
        for _ in range(40):
            if len(_chamadas_orq(teste_dir)) > n_antes2 and (teste_dir / "orq-ativo-pid").exists():
                break
            time.sleep(0.1)
        assert (teste_dir / "orq-ativo-pid").exists()
        assert subprocess.run([str(bin_ / "tmux"), "display-message", "-p", "-t", "orq", "#{pane_dead}"], env=env, capture_output=True, text=True).stdout.strip() == "0"
        assert "remain-on-exit" not in subprocess.run([str(bin_ / "tmux"), "show-options", "-p", "-t", "orq"], env=env, capture_output=True, text=True).stdout
    finally:
        if outro.poll() is None:
            outro.kill()
            outro.wait()
        _fecha_tmux(bin_, env)


def test_troca_pendente_sem_snapshot_vigia_avisa_e_orq_conta_nao_diz_ja_esta(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        (bin_ / "powershell.exe").write_text(f'#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "{teste_dir}/notificacoes.log"\n')
        (bin_ / "powershell.exe").chmod(0o755)
        _abre_dev_inicial(proj, teste_dir, env)
        f = bin_ / "claude"
        f.write_text(
            f.read_text().replace(
                "# Grava snapshot real",
                'if [ "$NOME_CONTA" = conta2 ] && [[ "$*" == *"-n orquestrador"* ]]; then echo "Please run /login"; echo $$ > "$ATIVO_ARQ"; while true; do sleep 0.2; done; fi\n# Grava snapshot real',
            )
        )
        q = subprocess.Popen([str(RAIZ / "bin/orq-conta"), "2"], cwd=proj, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        for _ in range(150):
            if len(_chamadas_orq(teste_dir)) > 1:
                break
            time.sleep(0.05)
        q.kill()
        q.wait(timeout=10)
        assert (home / ".config/agentes-hub/troca-pendente").exists()
        erros_arq = home / ".local/state/agentes-hub/erros.jsonl"

        # Vigia aguarda rodadas iniciais e avisa após N rodadas (padrão 3) sem repetir
        for _ in range(2):
            subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env, check=True, capture_output=True)
        assert not erros_arq.exists() or "Troca de conta pendente" not in erros_arq.read_text()

        subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env, check=True, capture_output=True)
        subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env, check=True, capture_output=True)
        avisos = [ln for ln in erros_arq.read_text().splitlines() if "Troca de conta pendente" in ln]
        assert len(avisos) == 1
        assert "Troca pendente" in (teste_dir / "notificacoes.log").read_text()
        assert "troca pendente" in _barra_orq(bin_, env)

        # orq-conta 1 NÃO pode responder "já está na conta 1" com código 0
        r = _roda_orq_conta(env, "1", cwd=proj)
        assert r.returncode != 0
        assert "já está" not in (r.stdout + r.stderr).lower()

        # Com --emergencia volta para a conta 1 normalmente e limpa a pendência
        ok = _roda_orq_conta(env, "1", "--emergencia", cwd=proj)
        assert ok.returncode == 0, ok.stderr
        assert not (home / ".config/agentes-hub/troca-pendente").exists()
        assert _chamadas_orq(teste_dir)[-1].startswith(f"{home}/.claude\t")
    finally:
        _fecha_tmux(bin_, env)


def test_erro_gravar_troca_pendente_nao_da_traceback_e_cancela_orquestrador(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _abre_dev_inicial(proj, teste_dir, env)
        pid_antes = (teste_dir / "orq-ativo-pid").read_text().strip()
        pend = home / ".config/agentes-hub/troca-pendente"
        pend.mkdir(parents=True)
        (pend / "trava").touch()

        r = _roda_orq_conta(env, "2", cwd=proj)
        assert r.returncode != 0
        assert "Traceback" not in r.stderr
        assert (teste_dir / "orq-ativo-pid").read_text().strip() == pid_antes
        assert "troca cancelada, continue" in (teste_dir / "stdin-conta1.log").read_text()
    finally:
        _fecha_tmux(bin_, env)


def test_processo_conta2_com_arquivo_divergente_1_corrigido_pelo_vigia_e_na_volta(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _bash_lib(home, "orq_conta_gravar 2")
        _abre_dev_inicial(proj, teste_dir, env)
        _bash_lib(home, "orq_conta_gravar 1")

        # 1) Vigia corrige arquivo divergente para a conta 2 do processo aberto; se cair, reabre na conta 2
        subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env, check=True, capture_output=True)
        assert _bash_lib(home, "orq_conta_atual").stdout.strip() == "2"

        pid = int((teste_dir / "orq-ativo-pid").read_text().strip())
        os.kill(pid, signal.SIGTERM)
        for _ in range(30):
            if not (teste_dir / "orq-ativo-pid").exists():
                break
            time.sleep(0.1)
        n_antes = len(_chamadas_orq(teste_dir))
        for _ in range(2):
            subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env, check=True, capture_output=True)
        for _ in range(30):
            if len(_chamadas_orq(teste_dir)) > n_antes:
                break
            time.sleep(0.1)
        assert _chamadas_orq(teste_dir)[-1].startswith(f"{home}/.claude-conta2\t")

        # 2) Arquivo divergente 1 durante falha de troca de volta para 1: restaurar_anterior grava conta_ant (2)
        _bash_lib(home, "orq_conta_gravar 1")
        subprocess.run([str(bin_ / "tmux"), "set-environment", "-g", "FAKE_FALHAR_CONTA", "conta1"], env=env, check=True)
        r = _roda_orq_conta({**env, "ORQ_CONTA_TIMEOUT_ABRIR": "1.5"}, "1", cwd=proj)
        assert r.returncode != 0
        assert _bash_lib(home, "orq_conta_atual").stdout.strip() == "2"
        assert "conta 2" in _barra_orq(bin_, env)
    finally:
        _fecha_tmux(bin_, env)


def test_restaurar_reabre_antes_de_gravar_escolha_mesmo_com_pasta_sem_escrita(tmp_path):
    # 1) Falha ao gravar conta 2 após abrir: pasta sem escrita -> restaura conta 1 primeiro, sem Traceback
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    cfg = home / ".config/agentes-hub"
    try:
        _bash_lib(home, "orq_conta_gravar 1")
        _abre_dev_inicial(proj, teste_dir, env)
        f = bin_ / "claude"
        f.write_text(f.read_text().replace("# Grava snapshot real", f'chmod 555 "{cfg}"\n# Grava snapshot real'))
        r = _roda_orq_conta(env, "2", cwd=proj)
        os.chmod(cfg, 0o755)
        assert r.returncode != 0
        assert "Traceback" not in r.stderr
        assert _chamadas_orq(teste_dir)[-1].startswith(f"{home}/.claude\t")
        assert (teste_dir / "orq-ativo-pid").exists()
    finally:
        os.chmod(cfg, 0o755)
        _fecha_tmux(bin_, env)

    # 2) Nenhuma conta abre com pasta sem escrita: sem Traceback, avisa NENHUM aberto e comando manual
    home2, proj2, bin2, teste_dir2, _, env2 = _ambiente_troca(tmp_path / "nenhuma")
    cfg2 = home2 / ".config/agentes-hub"
    try:
        _bash_lib(home2, "orq_conta_gravar 1")
        _abre_dev_inicial(proj2, teste_dir2, env2)
        (bin2 / "claude").write_text(f'#!/bin/bash\nchmod 555 "{cfg2}"\nexit 1\n')
        (bin2 / "claude").chmod(0o755)
        r2 = _roda_orq_conta({**env2, "ORQ_CONTA_TIMEOUT_ABRIR": "1.5"}, "2", cwd=proj2)
        os.chmod(cfg2, 0o755)
        assert r2.returncode != 0
        assert "Traceback" not in r2.stderr
        assert "NENHUM orquestrador está aberto" in r2.stderr
        assert "--append-system-prompt-file" in r2.stderr
    finally:
        os.chmod(cfg2, 0o755)
        _fecha_tmux(bin2, env2)


@pytest.mark.parametrize(
    ("modo", "tela_sql", "proibido"),
    [
        ("dialogo", 'printf "\\nDo you want to proceed?\\n❯ 1. Yes\\n  2. No\\n\\nEsc to cancel\\n"', "troca cancelada, continue"),
        ("rascunho", 'printf "\\n❯ rascunho pendente"', "troca cancelada, continue"),
    ],
)
def test_aviso_cancelamento_nao_entregue_com_dialogo_ou_rascunho(tmp_path, modo, tela_sql, proibido):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        f = bin_ / "claude"
        f.write_text(f.read_text().replace('printf "\\n(esc to interrupt)\\n❯ "', tela_sql))
        (teste_dir / "nao-responder").touch()
        _abre_dev_inicial(proj, teste_dir, env)

        r = _roda_orq_conta({**env, "ORQ_CONTA_TIMEOUT_SALVAR": "1.5"}, "2", cwd=proj)
        assert r.returncode != 0
        assert "aviso de cancelamento não chegou ao painel" in r.stderr
        assert proibido not in (teste_dir / "stdin-conta1.log").read_text()
    finally:
        _fecha_tmux(bin_, env)


def test_painel_ja_morto_nao_mata_pid_reciclado(tmp_path, monkeypatch):
    carga = SourceFileLoader("orq_conta_mod", str(RAIZ / "bin/orq-conta"))
    spec = importlib.util.spec_from_loader("orq_conta_mod", carga)
    assert spec is not None
    orq_conta_mod = importlib.util.module_from_spec(spec)
    carga.exec_module(orq_conta_mod)

    vitima = subprocess.Popen(["sleep", "30"])
    chamadas: list[tuple[str, ...]] = []

    def fake_tmux(*args: str):
        chamadas.append(args)
        if args[0] == "display-message":
            fmt = args[-1]
            if "#{pane_dead}" in fmt:
                return f"{vitima.pid}\tbash\t1\n"
            return f"{vitima.pid}\tbash\n"
        return ""

    try:
        monkeypatch.setattr(orq_conta_mod.revezar, "tmux", fake_tmux)
        orq_conta_mod._encerra_painel("%99", matar_painel=False, proj=tmp_path)
        time.sleep(0.2)
        assert vitima.poll() is None
        assert any(a[0] == "respawn-pane" for a in chamadas)
        assert any(a[:5] == ("set-option", "-p", "-u", "-t", "%99") and a[5] == "remain-on-exit" for a in chamadas)
    finally:
        if vitima.poll() is None:
            vitima.kill()
            vitima.wait()


def test_confere_posse_trava_antes_de_abrir_apos_fechar_antigo(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    outro = subprocess.Popen(["sleep", "30"])
    try:
        f = bin_ / "claude"
        f.write_text(
            f.read_text().replace(
                "  exit 0\n}\ntrap limpa",
                '  touch "$TESTE_DIR/fechando-antigo"\n  sleep 1.5\n  exit 0\n}\ntrap limpa',
            )
        )
        _abre_dev_inicial(proj, teste_dir, env)
        q = subprocess.Popen(
            [str(RAIZ / "bin/orq-conta"), "2"],
            cwd=proj,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(200):
            if (teste_dir / "fechando-antigo").exists():
                break
            time.sleep(0.05)
        assert (teste_dir / "fechando-antigo").exists()

        # Rouba a trava APÓS fechar o antigo ter começado (já passou da checagem pré-fechamento)
        trava = home / ".config/agentes-hub/troca-conta.lock"
        trava.write_text(f"{outro.pid} {int(time.time()) + 120}\n")
        _, err = q.communicate(timeout=20)
        assert q.returncode != 0
        assert "trava" in err.lower()
        assert not any(ln.startswith(f"{home}/.claude-conta2\t") for ln in _chamadas_orq(teste_dir))
    finally:
        outro.kill()
        outro.wait()
        _fecha_tmux(bin_, env)


def test_vigia_envia_unset_claude_config_dir_no_painel_sujo(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _abre_dev_inicial(proj, teste_dir, env)
        pid = int((teste_dir / "orq-ativo-pid").read_text().strip())
        os.kill(pid, signal.SIGTERM)
        for _ in range(30):
            if not (teste_dir / "orq-ativo-pid").exists():
                break
            time.sleep(0.1)

        # Polui o próprio shell interativo do painel `orq` com CLAUDE_CONFIG_DIR da conta 2
        subprocess.run(
            [str(bin_ / "tmux"), "send-keys", "-t", "orq", f"export CLAUDE_CONFIG_DIR={home}/.claude-conta2", "Enter"],
            env=env,
            check=True,
        )
        time.sleep(0.2)
        (teste_dir / "claude-chamadas.log").unlink()

        for _ in range(2):
            subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env, check=True, capture_output=True)
        for _ in range(30):
            if _chamadas_orq(teste_dir):
                break
            time.sleep(0.1)
        assert _chamadas_orq(teste_dir)[-1].startswith(f"{home}/.claude\t")
    finally:
        _fecha_tmux(bin_, env)


def test_tmux_dev_envia_unset_claude_config_dir_com_servidor_sujo(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        # Servidor tmux já existe com CLAUDE_CONFIG_DIR global apontando para a conta 2
        subprocess.run([str(bin_ / "tmux"), "new-session", "-d", "-s", "pre"], env=env, check=True)
        subprocess.run(
            [str(bin_ / "tmux"), "set-environment", "-g", "CLAUDE_CONFIG_DIR", str(home / ".claude-conta2")],
            env=env,
            check=True,
        )
        subprocess.run(
            [str(RAIZ / "bin/tmux-dev"), "crm-dev", str(proj)],
            env={**env, "TMUX_DEV_NOSTART": "0", "TMUX_DEV_NOATTACH": "1"},
            check=True,
        )
        execs: list[str] = []
        for _ in range(40):
            log = teste_dir / "claude-chamadas.log"
            if log.exists():
                execs = [ln for ln in log.read_text().splitlines() if ln.rstrip().endswith("-n executor")]
                if execs:
                    break
            time.sleep(0.1)
        assert execs and execs[-1].startswith(f"{home}/.claude\t")
    finally:
        _fecha_tmux(bin_, env)


# ---------------------------------------------------------------- regressão t145d (achados 1, 2 e 3)


def _orqs_vivos_no_proc(bin_: Path) -> list[int]:
    alvo = str(bin_ / "claude").encode()
    pids: list[int] = []
    for cmd_arq in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            partes = cmd_arq.read_bytes().split(b"\0")
        except OSError:
            continue
        if len(partes) > 2 and partes[1] == alvo and b"orquestrador" in b" ".join(partes):
            pids.append(int(cmd_arq.parent.name))
    return pids


def _prepara_claude_lento(bin_: Path, modo: str) -> None:
    f = bin_ / "claude"
    txt = f.read_text()
    if modo == "2s":
        txt = txt.replace("limpa() {", 'limpa() {\n  trap "" TERM HUP INT\n  touch "$TESTE_DIR/fechando"\n  sleep 2')
    elif modo == "6s":
        txt = txt.replace("limpa() {", 'limpa() {\n  trap "" TERM HUP INT\n  touch "$TESTE_DIR/fechando"\n  sleep 6')
    elif modo == "ignora_sigterm":
        txt = txt.replace("trap limpa TERM INT HUP", 'trap "" TERM HUP\ntrap limpa INT')
        txt = txt.rstrip() + "\nwhile true; do sleep 0.2; done\n"
    else:
        raise ValueError(modo)
    f.write_text(txt)


def _espera_pane_morto(bin_: Path, env: dict[str, str], timeout_s: float = 10.0) -> None:
    prazo = time.monotonic() + timeout_s
    while time.monotonic() < prazo:
        out = subprocess.run(
            [str(bin_ / "tmux"), "display-message", "-p", "-t", "orq", "#{pane_dead}"],
            env=env,
            capture_output=True,
            text=True,
        ).stdout.strip()
        if out == "1":
            return
        time.sleep(0.02)
    raise AssertionError("painel orq não ficou morto dentro do prazo")


@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
@pytest.mark.parametrize("modo", ["2s", "6s", "ignora_sigterm"])
def test_interrupcao_por_sinal_durante_fechamento_espera_ou_mata_claude_antigo(tmp_path, sig, modo):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _prepara_claude_lento(bin_, modo)
        _abre_dev_inicial(proj, teste_dir, env)
        q = subprocess.Popen(
            [str(RAIZ / "bin/orq-conta"), "2"],
            cwd=proj,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        _espera_pane_morto(bin_, env)
        time.sleep(0.1)
        q.send_signal(sig)

        max_vivos = 0
        while q.poll() is None:
            max_vivos = max(max_vivos, len(_orqs_vivos_no_proc(bin_)))
            time.sleep(0.03)
        _, err = q.communicate(timeout=20)
        max_vivos = max(max_vivos, len(_orqs_vivos_no_proc(bin_)))

        assert q.returncode != 0
        assert "Traceback" not in err
        assert "voltei para a conta 1" in err
        assert max_vivos <= 1, f"dois orquestradores vivos ao mesmo tempo ({max_vivos})"
        assert not (teste_dir / "sobreposicao.log").exists()
        assert len(_orqs_vivos_no_proc(bin_)) == 1
        assert (teste_dir / "orq-ativo-pid").exists()
        assert _chamadas_orq(teste_dir)[-1].startswith(f"{home}/.claude\t")
    finally:
        _fecha_tmux(bin_, env)


@pytest.mark.parametrize("consumidor", ["dev", "vigia", "orq_conta_2"])
@pytest.mark.parametrize("modo", ["2s", "6s", "ignora_sigterm"])
def test_sigkill_durante_fechamento_dev_vigia_e_novo_orq_conta_esperam_claude_antigo(tmp_path, consumidor, modo):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _prepara_claude_lento(bin_, modo)
        _abre_dev_inicial(proj, teste_dir, env)
        q = subprocess.Popen(
            [str(RAIZ / "bin/orq-conta"), "2"],
            cwd=proj,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        _espera_pane_morto(bin_, env)
        time.sleep(0.1)
        q.kill()
        q.wait(timeout=10)

        max_vivos = 0
        if consumidor == "dev":
            proc = subprocess.Popen([str(RAIZ / "bin/dev"), str(proj)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            while proc.poll() is None:
                max_vivos = max(max_vivos, len(_orqs_vivos_no_proc(bin_)))
                time.sleep(0.03)
            out, err = proc.communicate(timeout=20)
            assert proc.returncode == 0, out + err
        elif consumidor == "vigia":
            for _ in range(2):
                proc = subprocess.Popen([str(RAIZ / "bin/agentes-vigia")], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                while proc.poll() is None:
                    max_vivos = max(max_vivos, len(_orqs_vivos_no_proc(bin_)))
                    time.sleep(0.03)
                out, err = proc.communicate(timeout=20)
                assert proc.returncode == 0, out + err
        else:
            proc = subprocess.Popen(
                [str(RAIZ / "bin/orq-conta"), "2"],
                cwd=proj,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            while proc.poll() is None:
                max_vivos = max(max_vivos, len(_orqs_vivos_no_proc(bin_)))
                time.sleep(0.03)
            out, err = proc.communicate(timeout=20)
            assert proc.returncode == 0, out + err

        for _ in range(40):
            vivos = _orqs_vivos_no_proc(bin_)
            max_vivos = max(max_vivos, len(vivos))
            if len(vivos) == 1 and (teste_dir / "orq-ativo-pid").exists():
                break
            time.sleep(0.1)

        assert max_vivos <= 1, f"dois orquestradores vivos ao mesmo tempo ({max_vivos})"
        assert not (teste_dir / "sobreposicao.log").exists()
        assert len(_orqs_vivos_no_proc(bin_)) == 1
        assert (teste_dir / "orq-ativo-pid").exists()
        esperado_dir = f"{home}/.claude-conta2\t" if consumidor == "orq_conta_2" else f"{home}/.claude\t"
        assert _chamadas_orq(teste_dir)[-1].startswith(esperado_dir)
    finally:
        _fecha_tmux(bin_, env)


def test_segundo_sigint_nao_interrompe_volta_e_informa_o_que_ficou_aberto(tmp_path):
    # 1) Dois Ctrl-C (via grupo de processo) durante a volta não interrompem a restauração
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    try:
        _prepara_claude_lento(bin_, "2s")
        f = bin_ / "claude"
        f.write_text(
            f.read_text().replace("# Grava snapshot real", '[ "$NOME_CONTA" = conta2 ] && sleep 2\n# Grava snapshot real')
        )
        _abre_dev_inicial(proj, teste_dir, env)
        q = subprocess.Popen(
            [str(RAIZ / "bin/orq-conta"), "2"],
            cwd=proj,
            env={**env, "ORQ_CONTA_TIMEOUT_ABRIR": "10"},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        _espera_pane_morto(bin_, env)
        time.sleep(0.1)
        os.killpg(q.pid, signal.SIGINT)
        time.sleep(0.2)
        if q.poll() is None:
            os.killpg(q.pid, signal.SIGINT)
        _, err = q.communicate(timeout=20)
        assert q.returncode == 1
        assert "Traceback" not in err
        assert "voltei para a conta 1" in err
        assert not (home / ".config/agentes-hub/troca-conta.lock").exists()
        assert not (home / ".config/agentes-hub/troca-pendente").exists()
        assert len(_orqs_vivos_no_proc(bin_)) == 1
        assert _chamadas_orq(teste_dir)[-1].startswith(f"{home}/.claude\t")
    finally:
        _fecha_tmux(bin_, env)

    # 2) Dois Ctrl-C ainda antes de fechar avisam que o orquestrador segue na conta anterior
    home2, proj2, bin2, teste_dir2, _, env2 = _ambiente_troca(tmp_path / "antes")
    try:
        f2 = bin2 / "claude"
        f2.write_text(
            f2.read_text().replace(
                'cod="${linha##*Código }"',
                'sleep 1.5\n    cod="${linha##*Código }"',
            )
        )
        _abre_dev_inicial(proj2, teste_dir2, env2)
        q2 = subprocess.Popen(
            [str(RAIZ / "bin/orq-conta"), "2"],
            cwd=proj2,
            env=env2,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        for _ in range(100):
            if (teste_dir2 / "stdin-conta1.log").exists():
                break
            time.sleep(0.05)
        os.killpg(q2.pid, signal.SIGINT)
        time.sleep(0.05)
        if q2.poll() is None:
            os.killpg(q2.pid, signal.SIGINT)
        _, err2 = q2.communicate(timeout=15)
        assert q2.returncode == 1
        assert "Traceback" not in err2
        assert "orquestrador segue na conta 1" in err2
        assert len(_orqs_vivos_no_proc(bin2)) == 1
    finally:
        _fecha_tmux(bin2, env2)


def test_orq_garantir_claude_encerrado_ignora_pid_reutilizado_e_bloqueia_se_nao_sair(tmp_path):
    home, proj, bin_, teste_dir, _, env = _ambiente_troca(tmp_path)
    vitima = subprocess.Popen(["sleep", "30"])
    teimoso = subprocess.Popen(["bash", "-c", 'trap "" TERM; while true; do sleep 0.2; done'])
    try:
        pend = home / ".config/agentes-hub/troca-pendente"
        # 1) PID reutilizado (starttime diferente) não é morto e não atrasa
        pend.write_text(json.dumps({"anterior": 1, "destino": 2, "claude_antigos": [{"pid": vitima.pid, "inicio": "999999999"}]}))
        r_reuso = subprocess.run(
            ["bash", "-euo", "pipefail", "-c", f'. "{RAIZ}/bin/orq-lib.sh"; orq_garantir_claude_encerrado'],
            env=env,
            capture_output=True,
            text=True,
            timeout=5,
        )
        assert r_reuso.returncode == 0
        assert vitima.poll() is None

        # 2) Processo que não sai nem após SIGKILL: função única, dev, agentes-vigia e orq-conta avisam e NÃO abrem outro
        _abre_dev_inicial(proj, teste_dir, env)
        pane_id = subprocess.run(
            [str(bin_ / "tmux"), "display-message", "-p", "-t", "orq", "#{pane_id}"],
            env=env, capture_output=True, text=True, check=True,
        ).stdout.strip()
        pane_pid = subprocess.run(
            [str(bin_ / "tmux"), "display-message", "-p", "-t", "orq", "#{pane_pid}"],
            env=env, capture_output=True, text=True, check=True,
        ).stdout.strip()
        subprocess.run([str(bin_ / "tmux"), "set-option", "-p", "-t", pane_id, "remain-on-exit", "on"], env=env, check=True)
        subprocess.run(["pkill", "-KILL", "-P", pane_pid], check=False)
        os.kill(int(pane_pid), signal.SIGKILL)
        _espera_pane_morto(bin_, env)
        (teste_dir / "orq-ativo-pid").unlink(missing_ok=True)
        n_antes = len(_chamadas_orq(teste_dir))

        stat_txt = Path(f"/proc/{teimoso.pid}/stat").read_text(encoding="utf-8", errors="replace")
        ini_teimoso = stat_txt[stat_txt.rfind(")") + 2 :].split()[19]
        pend.write_text(json.dumps({"anterior": 1, "destino": 2, "claude_antigos": [{"pid": teimoso.pid, "inicio": ini_teimoso}]}))
        (home / ".config/agentes-hub/caido-orquestrador").write_text("1\n")

        bash_env = tmp_path / "ignora-kill.sh"
        bash_env.write_text(
            f"""kill() {{
  if [ "${{1:-}}" = "-KILL" ] && [ "${{2:-}}" = "{teimoso.pid}" ]; then
    return 0
  fi
  builtin kill "$@"
}}
"""
        )
        env_teimoso = {
            **env,
            "BASH_ENV": str(bash_env),
            "ORQ_CLAUDE_SAIR_TIMEOUT_MS": "200",
            "ORQ_CLAUDE_KILL_CONFIRMA_MS": "200",
        }

        r_lib = subprocess.run(
            ["bash", "-euo", "pipefail", "-c", f'. "{RAIZ}/bin/orq-lib.sh"; orq_garantir_claude_encerrado'],
            env=env_teimoso, capture_output=True, text=True, timeout=5,
        )
        assert r_lib.returncode != 0 and "não encerrou" in r_lib.stderr

        r_dev = subprocess.run([str(RAIZ / "bin/dev"), str(proj)], env=env_teimoso, capture_output=True, text=True, timeout=10)
        assert r_dev.returncode != 0 and "não encerrou" in r_dev.stderr
        assert len(_chamadas_orq(teste_dir)) == n_antes

        r_vigia = subprocess.run([str(RAIZ / "bin/agentes-vigia")], env=env_teimoso, capture_output=True, text=True, timeout=10)
        assert r_vigia.returncode == 0
        assert len(_chamadas_orq(teste_dir)) == n_antes
        assert "não encerrou" in (home / ".local/state/agentes-hub/erros.jsonl").read_text()

        r_conta = _roda_orq_conta(env_teimoso, "2", cwd=proj)
        assert r_conta.returncode != 0 and "não encerrou" in r_conta.stderr
        assert len(_chamadas_orq(teste_dir)) == n_antes
    finally:
        for p in (vitima, teimoso):
            if p.poll() is None:
                p.kill()
                p.wait()
        _fecha_tmux(bin_, env)


def test_claude_antigos_que_nao_e_lista_e_ignorado():
    carrega = runpy.run_path(str(RAIZ / "bin/orq-conta"))["_carregar_claudes_pendente"]
    assert carrega({"claude_antigos": 5}) == []
