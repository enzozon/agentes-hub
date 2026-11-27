#!/usr/bin/env bash
# install.sh — instala o agentes-hub neste usuário. Idempotente. Sem sudo.
#  1) symlinks de bin/* em ~/.local/bin
#  2) ~/.tmux.conf carrega tmux/agentes-hub.conf
#  3) (opcional, AGENTES_HUB_ESPELHO=1) git hooks com espelho próprio no Windows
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

chmod +x "$ROOT"/bin/* "$ROOT"/scripts/*.sh "$ROOT"/.githooks/*
# espelho próprio no Windows (git hooks) é opcional: o claude-config já espelha todos os repositórios
# em C:\Users\<usuário>\Dev a cada 20 s (bootstrap/75-espelho-windows.sh). Para usar este: AGENTES_HUB_ESPELHO=1
if [ "${AGENTES_HUB_ESPELHO:-0}" = 1 ]; then
  git -C "$ROOT" config core.hooksPath .githooks
  "$ROOT/scripts/espelho-windows.sh" || true
else
  git -C "$ROOT" config --unset core.hooksPath 2>/dev/null || true
fi
echo "agentes-hub instalado."
