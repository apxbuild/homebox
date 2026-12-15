#!/usr/bin/env bash
# Mirror every repo GITHUB_OWNER owns into data/backups/github/<repo>.git (full history, all branches).
# The token is sent as a header on each call and never written into the git config.
set -euo pipefail
DIR=/opt/stacks/homebox
cd "$DIR"
TOKEN=$(grep '^GITHUB_TOKEN=' .env | cut -d= -f2-)
OWNER=$(grep '^GITHUB_OWNER=' .env | cut -d= -f2-)
[ -n "$TOKEN" ] || { echo "No GitHub token yet: homebox github <token>"; exit 0; }
OUT="$DIR/data/backups/github"
mkdir -p "$OUT"
AUTH="Authorization: Bearer $TOKEN"
page=1; n=0
while :; do
  repos=$(curl -fsS -H "$AUTH" -H "Accept: application/vnd.github+json" \
    "https://api.github.com/user/repos?affiliation=owner&per_page=100&page=$page" \
    | jq -r --arg o "$OWNER" '.[] | select(.owner.login==$o) | .name')
  [ -z "$repos" ] && break
  for r in $repos; do
    dest="$OUT/$r.git"
    if [ -d "$dest" ]; then
      git -C "$dest" -c http.extraHeader="$AUTH" remote update --prune -q
    else
      git -c http.extraHeader="$AUTH" clone -q --mirror "https://github.com/$OWNER/$r.git" "$dest"
    fi
    n=$((n+1))
  done
  page=$((page+1))
done
echo "$(date '+%F %T') backed up $n repos to $OUT"
