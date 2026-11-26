#!/usr/bin/env bash
# install.sh — instala o agentes-hub neste usuário. Idempotente. Sem sudo.
#  1) symlinks de bin/* em ~/.local/bin
#  2) ~/.tmux.conf carrega tmux/agentes-hub.conf
#  3) git hooks do repositório (espelho no Windows) e primeira cópia
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/.local/bin"
for f in "$ROOT"/bin/*; do
  n="$(basename "$f")"; [ -f "$f" ] && [[ "$n" != *.py ]] || continue
  ln -sfn "$f" "$HOME/.local/bin/$n"; echo "link: ~/.local/bin/$n -> $f"
done

CONF="$HOME/.tmux.conf"; B="# >>> agentes-hub >>>"; E="# <<< agentes-hub <<<"
touch "$CONF"
awk -v b="$B" -v e="$E" '$0==b{skip=1;next} skip&&$0==e{skip=0;next} !skip' "$CONF" > "$CONF.tmp" && cat "$CONF.tmp" > "$CONF" && rm -f "$CONF.tmp"
printf '%s\nsource-file %s/tmux/agentes-hub.conf\n%s\n' "$B" "$ROOT" "$E" >> "$CONF"
tmux info >/dev/null 2>&1 && tmux source-file "$CONF" && echo "tmux: config recarregada"

git -C "$ROOT" config core.hooksPath .githooks
chmod +x "$ROOT"/bin/* "$ROOT"/scripts/*.sh "$ROOT"/.githooks/*
"$ROOT/scripts/espelho-windows.sh" || true
echo "agentes-hub instalado."
