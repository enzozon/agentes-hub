# shellcheck shell=bash
# orq-lib.sh — funções comuns do protocolo .orq/ (fonte: source "$(dirname "$0")/orq-lib.sh")
#   .orq/tarefas/<id>.md            pedido (escrito pelo orquestrador)
#   .orq/tarefas/<id>.agente        para quem foi
#   .orq/tarefas/<id>.resultado.md  resposta do agente (máx. ~30 linhas)
#   .orq/tarefas/<id>.resultado-pronto  marcador de publicação nos envios novos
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
  orq_vault_emit "$2" "$3" "$4" "$5" "$6" || true
}
orq_vault_emit() { # orq_vault_emit <de> <para> <tarefa> <tipo> <resumo> — Codex/agy aparecem no painel do vault; falha nunca quebra o orq
  local ag="" prov="" ve v ac
  for ac in "$1" "$2"; do case "$ac" in codex) ag=codex; prov=openai ;; agy|agy2) ag=agy; prov=google ;; esac; done
  [ -n "$ag" ] || return 0
  case "$4" in envio) ac="início" ;; resultado) ac="fim" ;; *) return 0 ;; esac
  for v in ${ORQ_VAULTS:-/mnt/c/Users/user/Documents/Schmid-Conhecimento /mnt/c/Users/user/Documents/DevVault}; do
    ve="$v/.tools/vault_events.py"
    [ -f "$ve" ] || continue
    python3 "$ve" emit --vault "$v" --agent "$ag" --provider "$prov" --action answer --task "$3"       --text "$ac: $5" >/dev/null 2>&1 || true
    return 0
  done
  return 0
}
orq_painel() { # orq_painel <papel> — pane_id do painel com @role=<papel> na sessão
  tmux list-panes -s -t "$ORQ_SESSION" -F '#{pane_id} #{@role}' 2>/dev/null | awk -v r="$1" '$2==r{print $1; exit}' || true # sessão ausente: vazio (o chamador avisa)
}
orq_resultado_publicado() { # $1 = caminho do pedido sem extensão
  # regra em orq_limite.resultado_publicado; os dois primeiros testes só evitam abrir o Python nos casos óbvios
  [ -s "$1.resultado.md" ] && { [ ! -e "$1.resultado-exige-marca" ] || [ -e "$1.resultado-pronto" ] || orq_limite publicado "$1"; }
}
orq_valida_id() { [[ "$1" =~ ^[A-Za-z0-9_-]{1,40}$ ]] || { echo "id inválido '$1'" >&2; exit 2; }; }
orq_limite() { python3 -I "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/orq_limite.py" "$@"; }
orq_checa_limite() { # orq_checa_limite <dir .orq> <agente> [tarefa] — 0 = bloqueado (registra uma vez: limites.json, evento, daily log)
  local p tela out tipo hora trecho
  p="$(orq_painel "$2")"; [ -n "$p" ] || return 1
  tela="$(tmux capture-pane -p -t "$p" 2>/dev/null | { grep -v '^[[:space:]]*$' || true; } | tail -15)"
  # agente trabalhando: o texto na tela é da tarefa (pode citar "429"/"limit"), não aviso de cota
  [ "$(orq_limite situacao <<<"$tela")" = trabalhando ] && return 1
  out="$(orq_limite detecta "$2" --orq "$1" <<<"$tela")" || return 1
  IFS=$'\t' read -r tipo hora trecho <<<"$out"
  if [ "$tipo" = novo ]; then
    orq_evento "$1" "$2" orquestrador "${3:-}" limite "$2 bloqueado até $hora: $trecho"
    orq_limite log limite "$2 bloqueado até $hora" || true # sem o trecho: nada da tarefa no log
  fi
  return 0
}
orq_nivel() { # orq_nivel <pedido.md> [nivel da flag] — flag > linha `nivel:` do pedido > medio
  local n="${2:-}"
  [ -n "$n" ] || n="$(orq_limite nivel "$1")" || return 2
  case "$n" in leve|medio|pesado) echo "$n" ;; *) echo "nível inválido '$n' (leve|medio|pesado)" >&2; return 2 ;; esac
}
orq_modelo() { # orq_modelo <agente> <nivel> — imprime "<modelo>\t<comando de troca>"; comando vazio = sem troca
  python3 -I -c 'import sys,tomllib
m=tomllib.load(open(sys.argv[1],"rb")).get(sys.argv[2],{}); mod=m.get(sys.argv[3],"")
c=m.get("comando","") if mod else ""
print(mod+"\t"+c.replace("{modelo}",mod))' \
    "${ORQ_MODELOS:-$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../config/modelos.toml}" "$1" "$2"
}
