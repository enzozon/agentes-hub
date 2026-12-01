#!/usr/bin/env bash
# Testa tmux-dev e tmux-focus num servidor tmux isolado (TMUX_TMPDIR temporário, TMUX limpo):
# nenhum comando toca o servidor padrão do usuário.
set -euo pipefail
HUB="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"
unset TMUX
export TMUX_TMPDIR="$T"
trap 'tmux kill-server 2>/dev/null || true; rm -rf "$T"' EXIT
fail() { echo "FALHOU: $*" >&2; exit 1; }

TMUX_DEV_NOSTART=1 TMUX_DEV_NOATTACH=1 "$HUB/bin/tmux-dev" t1 /tmp
[ "$(tmux list-windows -t t1 -F '#W' | paste -sd' ')" = "painel dia agentes1 agentes2 logs" ] || fail "janelas de t1"
tmux list-panes -s -t t1 -F '#{@role}' | grep -qx dia || fail "sem @role dia"
[ "$(tmux list-panes -t t1:agentes1 | wc -l)" = 2 ] || fail "agentes1 sem 2 panes"
[ "$(tmux list-panes -t t1:agentes2 | wc -l)" = 2 ] || fail "agentes2 sem 2 panes"
tmux list-panes -s -t t1 -F '#{@role}' | grep -x -e claude -e codex -e agy | wc -l | grep -qx 3 || fail "papéis dos agentes"

# foco entre sessões: o cliente está em o1, ORQ_SESSION=t1 → seleciona t1:dia
tmux new-session -d -s o1 -e ORQ_SESSION=t1
SOCK="$(tmux display-message -p '#{socket_path}')"
SID="$(tmux display-message -p -t o1 '#{session_id}')"
PID="$(tmux display-message -p '#{pid}')"
TMUX="$SOCK,$PID,${SID#\$}" "$HUB/bin/tmux-focus" dia
[ "$(tmux display-message -p -t t1 '#W')" = dia ] || fail "t1 não foi para dia"

# sessão alvo inexistente: sai com 0
tmux set-environment -t o1 ORQ_SESSION nao-existe
TMUX="$SOCK,$PID,${SID#\$}" "$HUB/bin/tmux-focus" dia || fail "tmux-focus saiu != 0"
# sem ORQ_SESSION: cai no padrão crm-dev
TMUX_DEV_NOSTART=1 TMUX_DEV_NOATTACH=1 "$HUB/bin/tmux-dev" crm-dev /tmp
tmux new-session -d -s o2
tmux select-window -t crm-dev:agentes1
SID2="$(tmux display-message -p -t o2 '#{session_id}')"
TMUX="$SOCK,$PID,${SID2#\$}" "$HUB/bin/tmux-focus" dia || fail "padrão crm-dev saiu != 0"
[ "$(tmux display-message -p -t crm-dev '#W')" = dia ] || fail "crm-dev não foi para dia"
echo OK
