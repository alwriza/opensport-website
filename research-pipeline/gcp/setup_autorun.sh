#!/bin/bash
# Make the pipeline run by itself. Run once in Cloud Shell:
#   - the pipeline machine gets a startup script: autorun.sh as the user who owns the
#     checkout, then power off;
#   - Cloud Scheduler starts the machine every 2 hours (a start on a running machine is a no-op).
# Cost: only while the machine runs (~2 min per idle check, ~1.5 h per match on CPU).
set -euo pipefail
PROJECT=$(gcloud config get-value project)
ZONE=us-central1-a
VM=research-cpu
SA_NAME=research-scheduler
SA="$SA_NAME@$PROJECT.iam.gserviceaccount.com"

gcloud services enable cloudscheduler.googleapis.com

if ! gcloud iam service-accounts describe "$SA" >/dev/null 2>&1; then
  gcloud iam service-accounts create "$SA_NAME" --display-name="Starts the research pipeline machine"
fi
gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$SA" \
  --role=roles/compute.instanceAdmin.v1 --condition=None --quiet >/dev/null

gcloud compute instances add-metadata "$VM" --zone="$ZONE" --metadata=startup-script='#!/bin/bash
U=$(stat -c %U /home/*/opensport-website | head -1)
sudo -u "$U" -H bash -c "\$HOME/opensport-website/research-pipeline/autorun.sh >> \$HOME/run.log 2>&1"
shutdown -h now'

START_URI="https://compute.googleapis.com/compute/v1/projects/$PROJECT/zones/$ZONE/instances/$VM/start"
JOB_ARGS=(--location=us-central1 --schedule="0 */2 * * *" --time-zone="Asia/Almaty"
          --uri="$START_URI" --http-method=POST
          --oauth-service-account-email="$SA" --oauth-token-scope="https://www.googleapis.com/auth/cloud-platform")
if gcloud scheduler jobs describe research-autorun --location=us-central1 >/dev/null 2>&1; then
  gcloud scheduler jobs update http research-autorun "${JOB_ARGS[@]}"
else
  gcloud scheduler jobs create http research-autorun "${JOB_ARGS[@]}"
fi
gcloud scheduler jobs describe research-autorun --location=us-central1 --format="value(schedule,timeZone,state)"
