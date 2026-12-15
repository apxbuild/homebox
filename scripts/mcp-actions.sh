#!/usr/bin/env bash
# Does what the homebox MCP asked for, and nothing else: "restart <service>" (homebox services only) or "update".
# Started by homebox-mcp-actions.path whenever a request file appears.
set -uo pipefail
DIR=/opt/stacks/homebox; Q=$DIR/data/mcp/requests; R=$DIR/data/mcp/results
mkdir -p "$R"
for f in "$Q"/*.req; do
  [ -e "$f" ] || continue
  id=$(basename "$f" .req)
  read -r action arg _ < "$f" || true
  rm -f "$f"
  case "$action" in
    restart)
      if [[ "${arg:-}" =~ ^[a-z0-9-]+$ ]] && (cd "$DIR" && docker compose --env-file .env --profile tunnel --profile ai --profile tools config --services 2>/dev/null) | grep -qx "$arg"; then
        out=$(/usr/local/bin/homebox restart "$arg" 2>&1 && echo "Restarted $arg.")
      else
        out="Refused: '$arg' isn't a homebox service."
      fi ;;
    update) out=$(/usr/local/bin/homebox update 2>&1 | tail -15) ;;
    *) out="Refused: only restart and update are allowed." ;;
  esac
  printf '%s\n' "$out" > "$R/$id.tmp" && mv "$R/$id.tmp" "$R/$id.txt"
done
