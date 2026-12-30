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
orq_conta_arquivo() { echo "$HOME/.config/agentes-hub/conta-orquestrador"; }
orq_conta_atual() { # única leitura da conta escolhida para o orquestrador (1 ou 2; ausente ou inválido = 1)
  local arq v=""
  arq="$(orq_conta_arquivo)"
  if [ -f "$arq" ] && [ ! -d "$arq" ]; then
    v="$(cat "$arq" 2>/dev/null || true)"
  fi
  [ "$v" = 2 ] && echo 2 || echo 1
}
orq_conta_gravar() { # orq_conta_gravar <1|2> — gravação atômica da conta escolhida
  case "${1:-}" in 1|2) ;; *) echo "conta inválida: ${1:-} (use 1 ou 2)" >&2; return 2 ;; esac
  local dir="$HOME/.config/agentes-hub" tmp
  mkdir -p "$dir"
  tmp="$(mktemp "$dir/.conta-orquestrador.XXXXXX")"
  printf '%s\n' "$1" > "$tmp"
  mv -f "$tmp" "$dir/conta-orquestrador"
}
orq_conta_config_dir() { # orq_conta_config_dir [1|2] — pasta da conta (~/.claude ou ~/.claude-conta2)
  local c
  c="${1:-$(orq_conta_atual)}"
  [ "$c" = 2 ] && echo "$HOME/.claude-conta2" || echo "$HOME/.claude"
}
orq_memoria_conta1() { # orq_memoria_conta1 <dir-projeto> — caminho do MEMORY.md do projeto na conta 1
  local r por_barra slug
  r="$(realpath "${1:-$PWD}")"
  por_barra="$(printf '%s' "$r" | tr '/' '-')"
  if [ -d "$HOME/.claude/projects/$por_barra" ]; then
    echo "$HOME/.claude/projects/$por_barra/memory/MEMORY.md"
  else
    slug="$(printf '%s' "$r" | sed 's/[^A-Za-z0-9-]/-/g')"
    echo "$HOME/.claude/projects/$slug/memory/MEMORY.md"
  fi
}
orq_troca_conta_trava_arq() { echo "$HOME/.config/agentes-hub/troca-conta.lock"; }
orq_troca_pendente_arq() { echo "$HOME/.config/agentes-hub/troca-pendente"; }
_orq_proc_inicio() { # starttime em ticks de /proc/<pid>/stat (evita falso positivo por reuso de PID)
  [ -r "/proc/$1/stat" ] || return 1
  sed 's/^.*)//' "/proc/$1/stat" 2>/dev/null | awk '{print $20}'
}
_orq_trava_valida_para_dono() { # uso interno sob flock: <arq> <dono>
  local arq="$1" dono="$2" pid="" ate="" ini="" agora atual
  [ -f "$arq" ] || return 1
  IFS=' ' read -r pid ate ini < "$arq" 2>/dev/null || return 1
  [[ "$pid" =~ ^[0-9]+$ ]] && [[ "$ate" =~ ^[0-9]+$ ]] || return 1
  [ "$pid" = "$dono" ] || return 1
  agora="${EPOCHSECONDS:-$(date +%s)}"
  [ "$agora" -lt "$ate" ] || return 1
  [ -d "/proc/$pid" ] && kill -0 "$pid" 2>/dev/null || return 1
  if [ -n "$ini" ]; then
    atual="$(_orq_proc_inicio "$pid" || true)"
    [ -z "$atual" ] || [ "$atual" = "$ini" ] || return 1
  fi
  return 0
}
orq_troca_conta_ativa() { # 0 = troca em andamento (dono vivo e dentro da validade); 1 = livre/vencida/órfã
  local arq pid="" ate="" ini="" agora atual
  arq="$(orq_troca_conta_trava_arq)"
  [ -f "$arq" ] || return 1
  IFS=' ' read -r pid ate ini < "$arq" 2>/dev/null || return 1
  [[ "$pid" =~ ^[0-9]+$ ]] && [[ "$ate" =~ ^[0-9]+$ ]] || { rm -f "$arq" 2>/dev/null || true; return 1; }
  agora="${EPOCHSECONDS:-$(date +%s)}"
  if [ "$agora" -ge "$ate" ] || [ ! -d "/proc/$pid" ] || ! kill -0 "$pid" 2>/dev/null; then
    rm -f "$arq" 2>/dev/null || true
    return 1
  fi
  if [ -n "$ini" ]; then
    atual="$(_orq_proc_inicio "$pid" || true)"
    if [ -n "$atual" ] && [ "$atual" != "$ini" ]; then
      rm -f "$arq" 2>/dev/null || true
      return 1
    fi
  fi
  return 0
}
orq_troca_conta_travar() { # orq_troca_conta_travar [validade_s=180] [pid_dono=$$] — cria/renova trava exclusiva
  local ttl="${1:-180}" dono="${2:-$$}" dir="$HOME/.config/agentes-hub" arq
  [[ "$ttl" =~ ^[0-9]+$ ]] && [[ "$dono" =~ ^[0-9]+$ ]] || return 2
  mkdir -p "$dir"
  arq="$(orq_troca_conta_trava_arq)"
  (
    flock -x 9
    local atual_pid="" ate="" ini="" tmp
    if orq_troca_conta_ativa; then
      IFS=' ' read -r atual_pid _ _ < "$arq" 2>/dev/null || true
      [ "$atual_pid" = "$dono" ] || exit 1
    fi
    ate=$(( ${EPOCHSECONDS:-$(date +%s)} + ttl ))
    ini="$(_orq_proc_inicio "$dono" || true)"
    tmp="$(mktemp "$dir/.troca-conta.XXXXXX")"
    printf '%s %s %s\n' "$dono" "$ate" "$ini" > "$tmp"
    mv -f "$tmp" "$arq"
  ) 9>>"$dir/.troca-conta.mutex"
}
orq_troca_conta_dono() { # orq_troca_conta_dono [validade_s=240] [pid_dono=$$] — falha se perdeu posse ou venceu
  local ttl="${1:-240}" dono="${2:-$$}" dir="$HOME/.config/agentes-hub" arq
  [[ "$ttl" =~ ^[0-9]+$ ]] && [[ "$dono" =~ ^[0-9]+$ ]] || return 2
  [ -d "$dir" ] || return 1
  arq="$(orq_troca_conta_trava_arq)"
  (
    flock -x 9
    _orq_trava_valida_para_dono "$arq" "$dono" || exit 1
    local ate ini tmp
    ate=$(( ${EPOCHSECONDS:-$(date +%s)} + ttl ))
    ini="$(_orq_proc_inicio "$dono" || true)"
    tmp="$(mktemp "$dir/.troca-conta.XXXXXX")"
    printf '%s %s %s\n' "$dono" "$ate" "$ini" > "$tmp"
    mv -f "$tmp" "$arq"
  ) 9>>"$dir/.troca-conta.mutex"
}
orq_troca_conta_destravar() { # orq_troca_conta_destravar [pid_dono=$$]
  local dono="${1:-$$}" dir="$HOME/.config/agentes-hub" arq
  arq="$(orq_troca_conta_trava_arq)"
  [ -f "$arq" ] || return 0
  [ -d "$dir" ] || { rm -f "$arq" 2>/dev/null || true; return 0; }
  (
    flock -x 9
    local atual_pid=""
    [ -f "$arq" ] || exit 0
    IFS=' ' read -r atual_pid _ _ < "$arq" 2>/dev/null || true
    if [ -z "$atual_pid" ] || [ "$atual_pid" = "$dono" ]; then
      rm -f "$arq" 2>/dev/null || true
    fi
  ) 9>>"$dir/.troca-conta.mutex"
}
_orq_agora_ms() { # relógio em ms para esperas curtas sem depender de locale
  local t="${EPOCHREALTIME:-}" s us
  if [[ "$t" == *[.,]* ]]; then
    s="${t%%[.,]*}"; us="${t#*[.,]}000000"
    echo $(( 10#$s * 1000 + 10#${us:0:3} ))
  else
    echo $(( ${EPOCHSECONDS:-$(date +%s)} * 1000 ))
  fi
}
_orq_proc_vivo_mesmo() { # <pid> <inicio> -> 0 se vivo (não-zumbi) com o mesmo starttime; 1 caso contrário
  local pid="$1" ini="$2" info="" estado="" atual=""
  [[ "$pid" =~ ^[0-9]+$ ]] && [ -n "$ini" ] || return 1
  [ -r "/proc/$pid/stat" ] && kill -0 "$pid" 2>/dev/null || return 1
  info="$(sed 's/^.*)//' "/proc/$pid/stat" 2>/dev/null | awk '{print $1, $20}' || true)"
  estado="${info%% *}"
  atual="${info#* }"
  [ "$estado" = "$info" ] && atual=""
  [ -n "$estado" ] && [ "$estado" != Z ] && [ "$estado" != X ] || return 1
  [ -n "$atual" ] && [ "$atual" = "$ini" ]
}
orq_garantir_claude_encerrado() { # [pid:inicio ...] — garante saída do Claude antigo (memória + troca-pendente) antes de reabrir
  local pend arg pid ini item prazo_ms confirma_ms ainda_vivo
  local -a pares=() vivos=() restantes=()
  local -A visto=()
  for arg in "$@"; do
    pid="${arg%%:*}"
    ini="${arg#*:}"
    if [[ "$pid" =~ ^[0-9]+$ ]] && [ -n "$ini" ] && [ "$ini" != "$arg" ] && [ -z "${visto[$pid:$ini]:-}" ]; then
      visto["$pid:$ini"]=1
      pares+=("$pid:$ini")
    fi
  done
  pend="$(orq_troca_pendente_arq)"
  if [ -f "$pend" ] && [ ! -d "$pend" ]; then
    while IFS=' ' read -r pid ini; do
      if [[ "$pid" =~ ^[0-9]+$ ]] && [ -n "$ini" ] && [ -z "${visto[$pid:$ini]:-}" ]; then
        visto["$pid:$ini"]=1
        pares+=("$pid:$ini")
      fi
    done < <(python3 -I -c '
import json, sys
try:
    d = json.load(open(sys.argv[1], encoding="utf-8"))
except Exception:
    sys.exit(0)
if not isinstance(d, dict):
    sys.exit(0)
for item in d.get("claude_antigos") or []:
    if isinstance(item, dict):
        p, i = item.get("pid"), item.get("inicio")
        if isinstance(p, int) and not isinstance(p, bool) and p > 0 and i is not None and str(i).isdigit():
            print(f"{p} {i}")
' "$pend" 2>/dev/null || true)
  fi
  for item in "${pares[@]+"${pares[@]}"}"; do
    pid="${item%%:*}"; ini="${item#*:}"
    if _orq_proc_vivo_mesmo "$pid" "$ini"; then
      vivos+=("$item")
    fi
  done
  [ "${#vivos[@]}" -gt 0 ] || return 0

  for item in "${vivos[@]}"; do
    pid="${item%%:*}"
    kill -TERM "$pid" 2>/dev/null || true
  done

  prazo_ms=$(( $(_orq_agora_ms) + ${ORQ_CLAUDE_SAIR_TIMEOUT_MS:-2500} ))
  while [ "$(_orq_agora_ms)" -lt "$prazo_ms" ]; do
    ainda_vivo=""
    for item in "${vivos[@]}"; do
      pid="${item%%:*}"; ini="${item#*:}"
      if _orq_proc_vivo_mesmo "$pid" "$ini"; then
        ainda_vivo=1
        break
      fi
    done
    [ -n "$ainda_vivo" ] || return 0
    sleep 0.05
  done

  restantes=()
  for item in "${vivos[@]}"; do
    pid="${item%%:*}"; ini="${item#*:}"
    if _orq_proc_vivo_mesmo "$pid" "$ini"; then
      kill -KILL "$pid" 2>/dev/null || true
      restantes+=("$item")
    fi
  done
  [ "${#restantes[@]}" -gt 0 ] || return 0

  confirma_ms=$(( $(_orq_agora_ms) + ${ORQ_CLAUDE_KILL_CONFIRMA_MS:-1000} ))
  while [ "$(_orq_agora_ms)" -lt "$confirma_ms" ]; do
    ainda_vivo=""
    for item in "${restantes[@]}"; do
      pid="${item%%:*}"; ini="${item#*:}"
      if _orq_proc_vivo_mesmo "$pid" "$ini"; then
        ainda_vivo=1
        break
      fi
    done
    [ -n "$ainda_vivo" ] || return 0
    sleep 0.05
  done

  local -a presos=()
  for item in "${restantes[@]}"; do
    pid="${item%%:*}"; ini="${item#*:}"
    if _orq_proc_vivo_mesmo "$pid" "$ini"; then
      presos+=("$pid")
    fi
  done
  if [ "${#presos[@]}" -gt 0 ]; then
    echo "orq: processo antigo do orquestrador (pid ${presos[*]}) não encerrou após SIGKILL; não abri outro" >&2
    return 1
  fi
  return 0
}
