#!/bin/bash
# From Cloud Shell: print the result lines of the last diagnostics run (~/diag.log on the
# stopped VM). Boots the VM with the autorun held off, reads, stops it, puts autorun back.
#   curl -sLo /tmp/read.sh <raw url of this file> && bash /tmp/read.sh
set -euo pipefail
VM=research-cpu
ZONE=us-central1-a

gcloud compute instances describe "$VM" --zone "$ZONE" --format=json | python3 -c '
import json, sys
items = json.load(sys.stdin)["metadata"]["items"]
sys.stdout.write(next(i["value"] for i in items if i["key"] == "startup-script"))' > "$HOME/startup-script.sh"
gcloud compute instances remove-metadata "$VM" --zone "$ZONE" --keys startup-script
trap 'gcloud compute instances stop "$VM" --zone "$ZONE" --quiet;
      gcloud compute instances add-metadata "$VM" --zone "$ZONE" --metadata-from-file startup-script="$HOME/startup-script.sh";
      gcloud compute instances describe "$VM" --zone "$ZONE" --format="value(status,metadata.items[0].key)"' EXIT
gcloud compute instances start "$VM" --zone "$ZONE"
for _ in $(seq 1 20); do
  gcloud compute ssh "$VM" --zone "$ZONE" --quiet --command true < /dev/null 2>/dev/null && break
  sleep 5
done
gcloud compute ssh "$VM" --zone "$ZONE" --quiet < /dev/null \
  --command 'grep -E "^match|^  |Error|Traceback" ~/diag.log' > "$HOME/diag-result.txt"
echo "=== result (also in ~/diag-result.txt)"
cat "$HOME/diag-result.txt"
