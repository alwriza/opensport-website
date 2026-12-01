#!/bin/bash
# What the pipeline machine does on every boot (gcp/setup_autorun.sh installs it as the
# startup script, which powers the machine off afterwards): take the latest code, then
# run the pipeline until no match is waiting. Matches added during a run are picked up by
# the next pass. A failed pass stops the loop, so a broken step never spins.
set -uo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo "=== boot $(date -u '+%F %T')"
git -C "$DIR/.." pull -q --ff-only || { echo "git pull failed, nothing run"; exit 1; }
# YouTube changes its player every few weeks and an old yt-dlp then sees no formats.
"$HOME/research-venv/bin/pip" install -q -U yt-dlp yt-dlp-ejs || { echo "yt-dlp update failed, nothing run"; exit 1; }
echo "yt-dlp $("$HOME/research-venv/bin/yt-dlp" --version)"
for pass in $(seq 1 30); do
  PENDING=$(set -e; . "$HOME/research.env"; "$HOME/research-venv/bin/python" "$DIR/pending.py")
  echo "pass $pass: $PENDING match(es) waiting"
  if [ "$PENDING" = "0" ]; then break; fi
  if ! "$DIR/run.sh"; then echo "run.sh failed, stopping"; break; fi
done
echo "=== done $(date -u '+%F %T')"
