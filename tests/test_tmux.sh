#!/usr/bin/env bash
# Testa tmux-dev e tmux-focus num servidor tmux isolado (TMUX_TMPDIR temporário, TMUX limpo):
# nenhum comando toca o servidor padrão do usuário.
set -euo pipefail
HUB="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"
unset TMUX TMUX_PANE
export TMUX_TMPDIR="$T"
trap 'tmux kill-server 2>/dev/null || true; rm -rf "$T"' EXIT
fail() { echo "FALHOU: $*" >&2; exit 1; }

TMUX_DEV_NOSTART=1 TMUX_DEV_NOATTACH=1 "$HUB/bin/tmux-dev" t1 /tmp
[ "$(tmux list-windows -t t1 -F '#W' | paste -sd' ')" = "painel dia agentes1 agentes2 logs agentes3" ] || fail "janelas de t1"
tmux list-panes -s -t t1 -F '#{@role}' | grep -qx dia || fail "sem @role dia"
[ "$(tmux list-panes -t t1:agentes1 | wc -l)" = 2 ] || fail "agentes1 sem 2 panes"
[ "$(tmux list-panes -t t1:agentes2 | wc -l)" = 2 ] || fail "agentes2 sem 2 panes"
tmux list-panes -s -t t1 -F '#{@role}' | grep -x -e claude -e codex -e agy -e claude2 | wc -l | grep -qx 4 || fail "papéis dos agentes"

# tmux-claude2 numa sessão aberta sem o painel: cria um só, mesmo rodando duas vezes, e não mexe nos outros
foto() { tmux list-panes -s -t t1 -F '#{window_index} #{pane_id} #{pane_pid} #{pane_width}x#{pane_height} #{pane_active} #{window_active} #{@role}' | grep -v ' claude2$'; }
tmux kill-pane -t "$(tmux list-panes -s -t t1 -F '#{pane_id} #{@role}' | awk '$2=="claude2"{print $1}')"
[ "$(tmux list-panes -s -t t1 -F '#{@role}' | grep -cx claude2)" = 0 ] || fail "claude2 não saiu"
ANTES="$(foto)"
for _ in 1 2; do TMUX_DEV_NOSTART=1 "$HUB/bin/tmux-claude2" t1 >/dev/null || fail "tmux-claude2 saiu != 0"; done
[ "$(tmux list-panes -s -t t1 -F '#{@role}' | grep -cx claude2)" = 1 ] || fail "claude2 duplicado ou ausente"
[ "$(foto)" = "$ANTES" ] || fail "tmux-claude2 mexeu nos outros painéis"
[ "$(tmux display-message -p -t t1:agentes3 '#{pane_current_path}')" = /tmp ] || fail "claude2 fora da pasta do projeto"
if "$HUB/bin/tmux-claude2" nao-existe 2>/dev/null; then fail "tmux-claude2 aceitou sessão inexistente"; fi

# comando digitado: conta 2 e retomada da conversa executor2 (o painel roda cat, nenhum agente abre)
CONVERSA=33333333-0000-4000-8000-000000000000; H="$T/casa"; C="$H/.cache/agents-dash/claude"; mkdir -p "$C"; echo '{}' > "$T/conversa.jsonl"
printf '{"session_id":"%s","session_name":"executor2","cwd":"/tmp","_account_dir":"%s","_written_at":1,"transcript_path":"%s"}' "$CONVERSA" "$H/.claude-conta2" "$T/conversa.jsonl" > "$C/a.json"
tmux kill-window -t t1:agentes3
tmux set-option -g default-command cat
HOME="$H" PATH=/usr/bin:/bin "$HUB/bin/tmux-claude2" t1 >/dev/null
tmux set-option -gu default-command
sleep 1
TELA="$(tmux capture-pane -p -J -t t1:agentes3)"
grep -qF "CLAUDE_CONFIG_DIR=$H/.claude-conta2 claude --resume $CONVERSA --append-system-prompt-file" <<<"$TELA" || fail "claude2 sem --resume na conta 2: $TELA"
grep -qF -- "-n executor2 || CLAUDE_CONFIG_DIR=$H/.claude-conta2 claude --append-system-prompt-file" <<<"$TELA" || fail "claude2 sem conversa nova na conta 2: $TELA"

# foco entre sessões: o cliente está em o1, ORQ_SESSION=t1 → seleciona t1:dia
tmux new-session -d -s o1 -e ORQ_SESSION=t1
SOCK="$(tmux display-message -p '#{socket_path}')"
SID="$(tmux display-message -p -t o1 '#{session_id}')"
PID="$(tmux display-message -p '#{pid}')"
TMUX="$SOCK,$PID,${SID#\$}" "$HUB/bin/tmux-focus" dia
[ "$(tmux display-message -p -t t1 '#W')" = dia ] || fail "t1 não foi para dia"

TMUX="$SOCK,$PID,${SID#\$}" "$HUB/bin/tmux-focus" claude2
[ "$(tmux display-message -p -t t1 '#W')" = agentes3 ] || fail "Alt+7 não foi para o claude2"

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
