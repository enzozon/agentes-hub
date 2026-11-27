# shellcheck shell=bash
# orq-lib.sh — funções comuns do protocolo .orq/ (fonte: source "$(dirname "$0")/orq-lib.sh")
#   .orq/tarefas/<id>.md            pedido (escrito pelo orquestrador)
#   .orq/tarefas/<id>.agente        para quem foi
#   .orq/tarefas/<id>.resultado.md  resposta do agente (máx. ~30 linhas)
#   .orq/eventos.jsonl              linha do tempo: {ts, de, para, tarefa, tipo, resumo}
ORQ_SESSION="${ORQ_SESSION:-crm-dev}"
orq_raiz() { git -C "${1:-$PWD}" rev-parse --path-format=absolute --git-common-dir 2>/dev/null | sed 's#/\.git$##' || pwd; }
orq_dir() { # cria <repo>/.orq e garante que fica fora do git (mesmo sem regra no .gitignore)
  local r; r="$(orq_raiz "$@")"; mkdir -p "$r/.orq/tarefas"
  if git -C "$r" rev-parse --git-dir >/dev/null 2>&1 && ! git -C "$r" check-ignore -q "$r/.orq/x"; then
    echo ".orq/" >> "$(git -C "$r" rev-parse --path-format=absolute --git-common-dir)/info/exclude"
  fi
  echo "$r/.orq"
}
orq_evento() { # orq_evento <dir .orq> <de> <para> <tarefa> <tipo> <resumo>
  python3 -I -c 'import json,sys,time; print(json.dumps({"ts":round(time.time(),1),"de":sys.argv[1],"para":sys.argv[2],"tarefa":sys.argv[3],"tipo":sys.argv[4],"resumo":sys.argv[5][:300]},ensure_ascii=False))' \
    "$2" "$3" "$4" "$5" "$6" >> "$1/eventos.jsonl"
}
orq_painel() { # orq_painel <papel> — pane_id do painel com @role=<papel> na sessão
  tmux list-panes -s -t "$ORQ_SESSION" -F '#{pane_id} #{@role}' 2>/dev/null | awk -v r="$1" '$2==r{print $1; exit}'
}
orq_valida_id() { [[ "$1" =~ ^[A-Za-z0-9_-]{1,40}$ ]] || { echo "id inválido '$1'" >&2; exit 2; }; }
