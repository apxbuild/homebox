#!/usr/bin/env bash
# The homebox dashboard for the screen and terminal. 'homebox dash' once; 'homebox dash --live' refreshes (screen mode).
D=docker; docker info >/dev/null 2>&1 || D="sudo -n docker"
# the PC's own screen (TERM=linux) has a small font with no symbols, so it gets plain ASCII marks
if [ "${TERM:-}" = linux ]; then UP="+"; DN="x"; TOP="== HOMEBOX =="; SEP="-"; else UP="●"; DN="●"; TOP="▄▀▀ HOMEBOX ▀▀▄"; SEP="·"; fi
G=$'\e[32m'; R=$'\e[31m'; Y=$'\e[33m'; C=$'\e[36m'; B=$'\e[1m'; DIM=$'\e[2m'; N=$'\e[0m'

draw() {
  local ip ts up load cpu ram disk temp svc lines=() n=0 down=0
  ip=$(hostname -I 2>/dev/null | awk '{print $1}')
  ts=$(tailscale ip -4 2>/dev/null | head -1)
  up=$(uptime -p 2>/dev/null | sed 's/^up //')
  load=$(cut -d' ' -f1 /proc/loadavg)
  cpu=$(nproc)
  ram=$(free -g | awk '/Mem/ {printf "%d/%dG", $3, $2}')
  disk=$(df -h / | awk 'NR==2 {print $3"/"$2" ("$5")"}')
  temp=$(cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | sort -n | tail -1)
  [ -n "$temp" ] && temp="  ${temp%???}C" || temp=""
  printf '%s\n' "${B}${C}  ${TOP}${N}  ${DIM}Apxbuild ${SEP} $(date '+%a %-d %b %H:%M') ${SEP} up ${up:-?}${N}"
  printf '  %sDashboard%s http://%s   %s\n' "$B" "$N" "${ip:-no network}" "${ts:+Tailscale http://$ts}"
  printf '  CPU load %s (%s cores)   RAM %s   Disk %s%s\n\n' "$load" "$cpu" "$ram" "$disk" "$temp"
  while IFS=$'\t' read -r name state; do
    [ -n "$name" ] || continue
    n=$((n+1))
    if [ "$state" = running ]; then lines+=("${G}${UP}${N} $(printf '%-15.15s' "$name")"); else down=$((down+1)); lines+=("${R}${DN}${N} $(printf '%-15.15s' "$name")"); fi
  done < <($D ps -a --format '{{.Names}}\t{{.State}}' 2>/dev/null | sort)
  if [ "$n" -eq 0 ]; then
    printf '  %sDocker is still starting...%s\n' "$Y" "$N"
  else
    printf '  %sServices%s %s\n' "$B" "$N" "$([ "$down" -eq 0 ] && echo "${G}all $n running${N}" || echo "${R}$down of $n down${N}")"
    for ((i=0; i<${#lines[@]}; i+=4)); do printf '  %s %s %s %s\n' "${lines[i]}" "${lines[i+1]:-}" "${lines[i+2]:-}" "${lines[i+3]:-}"; done
  fi
  echo
  svc=$(curl -s -m 3 http://localhost:8791/api/status 2>/dev/null)
  if [ -n "$svc" ]; then
      printf '  %sPodcasts%s\n' "$B" "$N"
      echo "$svc" | jq -r 'to_entries[] | [.key, (.value.next // "manual" | sub("T"; " ") | .[5:]), (if .value.last == null then "-" elif .value.last.ok then "ok \(.value.last.at[5:16] | sub("T"; " "))" else "FAILED \(.value.last.at[5:16] | sub("T"; " "))" end)] | @tsv' 2>/dev/null \
      | while IFS=$'\t' read -r show next last; do
          case "$last" in ok*) last="${G}${last}${N}" ;; FAILED*) last="${R}${last}${N}" ;; esac
          printf '  %-14.14s next %-12s last %s\n' "$show" "$next" "$last"
        done
  fi
  local b sp
  if [ -f /etc/raspotify/conf ]; then
    sp=$(grep '^LIBRESPOT_NAME=' /etc/raspotify/conf 2>/dev/null | cut -d= -f2- | tr -d '"')
    if systemctl is-active --quiet raspotify; then printf '  %sSpotify%s %s%s%s speaker "%s"\n' "$B" "$N" "$G" "$UP" "$N" "${sp:-Homebox}"
    else printf '  %sSpotify%s %s%s%s off (homebox spotify on)\n' "$B" "$N" "$R" "$DN" "$N"; fi
  fi
  b=$(systemctl show homebox-offsite.service -p Result -p ExecMainExitTimestamp --value 2>/dev/null | tr '\n' ' ')
  [ -n "${b// /}" ] && printf '  %sBackups%s offsite %s\n' "$B" "$N" "$(echo "$b" | awk '{r=$1; $1=""; print (r=="success"?"ok":r) " " $0}' | sed 's/ NZDT//;s/ NZST//')"
}

if [ "${1:-}" = "--live" ]; then
  setterm --blank 0 --powerdown 0 2>/dev/null || true
  tput civis 2>/dev/null || true
  while true; do
    out=$(draw 2>/dev/null)
    clear
    printf '%s\n\n  %s\n' "$out" "${DIM}Refreshes every 15 s - sign in on the box: Alt+F2 · from a laptop: ssh or the dashboard link${N}"
    sleep 15
  done
else
  draw
fi
