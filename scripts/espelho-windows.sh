#!/usr/bin/env bash
# espelho-windows.sh — copia o repositório (sem .git) para uma pasta do Windows.
# Destino: $AGENTES_HUB_WIN_DIR, ou C:\Users\<usuário>\ferramentas\agentes-hub (detectado e guardado em .git/espelho-destino).
# Chamado pelos git hooks (post-commit/merge/checkout/rewrite). Cópia só para consulta/backup: edite no WSL.
set -euo pipefail
ROOT="$(git -C "$(dirname "$0")/.." rev-parse --show-toplevel)"
CACHE="$ROOT/.git/espelho-destino"
DEST="${AGENTES_HUB_WIN_DIR:-}"
if [ -z "$DEST" ] && [ -s "$CACHE" ]; then DEST="$(cat "$CACHE")"; fi
if [ -z "$DEST" ]; then
  command -v cmd.exe >/dev/null || { echo "espelho: sem cmd.exe (não é WSL?); defina AGENTES_HUB_WIN_DIR" >&2; exit 0; }
  WINUSER="$(cd /mnt/c && cmd.exe /c 'echo %USERNAME%' 2>/dev/null | tr -d '\r')"
  [ -n "$WINUSER" ] || { echo "espelho: usuário do Windows não detectado" >&2; exit 0; }
  DEST="/mnt/c/Users/$WINUSER/ferramentas/$(basename "$ROOT")"
  echo "$DEST" > "$CACHE"
fi
mkdir -p "$DEST"
# rsync não respeita .gitignore: exclui worktrees de tarefa, tarefas do agy e config local
rsync -a --delete --exclude '.git/' --exclude '__pycache__/' --exclude '.ruff_cache/' \
  --exclude '/.worktrees/' --exclude '/.tasks/' --exclude 'mise.local.toml' "$ROOT/" "$DEST/"
echo "espelho: $DEST atualizado"
