#!/usr/bin/env bash
# Encrypted, deduplicated offsite backup of the homebox to Cloudflare R2 (restic). Runs nightly at 4am as root.
# Keeps 7 daily, 4 weekly and 6 monthly snapshots. Restore guide: README.md, "If the box dies".
set -euo pipefail
DIR=/opt/stacks/homebox
cd "$DIR"
get() { grep "^$1=" .env | cut -d= -f2- || true; }
ACCT=$(get R2_ACCOUNT_ID); KEYID=$(get R2_ACCESS_KEY_ID); SECRET=$(get R2_SECRET_ACCESS_KEY)
[ -n "$ACCT" ] && [ -n "$KEYID" ] && [ -n "$SECRET" ] || { echo "Offsite backup not set up yet: homebox offsite <account-id> <access-key-id> <secret>"; exit 0; }
BUCKET=$(get R2_BUCKET)
export RESTIC_REPOSITORY="s3:https://$ACCT.r2.cloudflarestorage.com/${BUCKET:-homebox-backup}"
export RESTIC_PASSWORD; RESTIC_PASSWORD=$(get RESTIC_PASSWORD)
export AWS_ACCESS_KEY_ID="$KEYID" AWS_SECRET_ACCESS_KEY="$SECRET"
restic cat config >/dev/null 2>&1 || restic init
OWNER=$(stat -c %U "$DIR")
# The live Minecraft world is skipped: its nightly backup archives (data/minecraft-backups) are what goes offsite.
restic backup --tag homebox \
  "$DIR" "/home/$OWNER/.openclaw" "/home/$OWNER/work" /opt/stacks/openclaw/.env \
  --exclude "$DIR/data/minecraft" --exclude "$DIR/data/speaches" --exclude "$DIR/data/demucs-cache" \
  --exclude "$DIR/data/backups/github" --exclude "$DIR/media/stems" --exclude "**/node_modules" \
  --exclude "$DIR/media/music" --exclude "$DIR/media/audiobooks" --exclude "$DIR/media/podcasts" \
  /opt/stacks/subwave/state /opt/stacks/subwave/.env \
  --exclude-caches 2>&1 | grep -v "^unchanged" || true
restic forget --tag homebox --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune --quiet
echo "$(date '+%F %T') offsite backup done"; restic snapshots --latest 1 --compact | tail -3
