#!/bin/bash
# From Cloud Shell: run a diagnostics script (default diagnose_teams.py) on the pipeline VM in the background. The VM powers
# itself off when the script ends (log in ~/diag.log). The boot-time autorun is held off for
# this one boot and put back once the job is running.
#   curl -sLo /tmp/run.sh <raw url of this file> && bash /tmp/run.sh [script.py args...]   (gcloud ssh reads stdin)
set -euo pipefail
VM=research-cpu
ZONE=us-central1-a
BRANCH=research-team-diagnostics
JOB="${*:-diagnose_teams.py}"

gcloud compute instances describe "$VM" --zone "$ZONE" --format=json | python3 -c '
import json, sys
items = json.load(sys.stdin)["metadata"]["items"]
sys.stdout.write(next(i["value"] for i in items if i["key"] == "startup-script"))' > /tmp/startup-script.sh
gcloud compute instances remove-metadata "$VM" --zone "$ZONE" --keys startup-script
gcloud compute instances start "$VM" --zone "$ZONE"

for _ in $(seq 1 20); do
  gcloud compute ssh "$VM" --zone "$ZONE" --quiet --command true < /dev/null 2>/dev/null && break
  sleep 10
done
gcloud compute ssh "$VM" --zone "$ZONE" --quiet < /dev/null --command "cd ~/opensport-website && git fetch -q \
  && git checkout -q -f $BRANCH && git reset -q --hard origin/$BRANCH && git log --oneline -1 \
  && cd research-pipeline && (nohup bash -c '. ~/research.env; . ~/research-venv/bin/activate; \
  export OMP_NUM_THREADS=4; python3 -u $JOB; sudo shutdown -h now' > ~/diag.log 2>&1 < /dev/null &)"

sleep 60
gcloud compute instances add-metadata "$VM" --zone "$ZONE" --metadata-from-file startup-script=/tmp/startup-script.sh
gcloud compute ssh "$VM" --zone "$ZONE" --quiet < /dev/null --command "tail -3 ~/diag.log; pgrep -fa '[d]iagnose_'"
echo "launched; startup-script restored"
