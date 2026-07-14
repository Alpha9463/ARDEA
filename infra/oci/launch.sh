#!/usr/bin/env bash
# Launch (or re-launch) the ARDEA host on OCI Always-Free Ampere A1.
# Reuses the existing VCN/subnet/security-list from the prior setup; retries on
# the chronic "Out of host capacity" A1 error in ap-sydney-1.
#
#   bash infra/oci/launch.sh
#
# Idempotent-ish: if an instance named $NAME is already RUNNING it just prints it.
set -euo pipefail

NAME="ardea-live"
SHAPE="VM.Standard.A1.Flex"
OCPUS="${OCPUS:-2}"     # free A1 ceiling is 4; smaller shapes provision far more reliably
MEM_GB="${MEM_GB:-12}" # free A1 ceiling is 24; 12 GB still runs the whole stack
SSH_KEY="${HOME}/.ssh/ardea.pub"
CLOUD_INIT="$(cd "$(dirname "$0")" && pwd)/cloud-init.yaml"
RETRY_SLEEP="${RETRY_SLEEP:-180}"  # base seconds between attempts (capacity)
RL_SLEEP="${RL_SLEEP:-300}"        # longer cooldown after a 429 rate-limit
MAX_TRIES="${MAX_TRIES:-40}"

TENANCY=$(grep '^tenancy' ~/.oci/config | cut -d= -f2)
COMPARTMENT="$TENANCY"   # resources live in the root compartment

AD=$(oci iam availability-domain list --compartment-id "$COMPARTMENT" \
      --query 'data[0].name' --raw-output)
SUBNET=$(oci network subnet list --compartment-id "$COMPARTMENT" \
      --query "data[?\"display-name\"=='ardea-subnet'].id | [0]" --raw-output)
IMAGE=$(oci compute image list --compartment-id "$COMPARTMENT" \
      --operating-system "Canonical Ubuntu" --operating-system-version "22.04" \
      --shape "$SHAPE" --sort-by TIMECREATED --sort-order DESC \
      --query 'data[0].id' --raw-output)

echo "AD=$AD"
echo "SUBNET=${SUBNET:0:30}..."
echo "IMAGE=${IMAGE:0:40}..."

# Already running?
EXISTING=$(oci compute instance list --compartment-id "$COMPARTMENT" \
      --query "data[?\"display-name\"=='$NAME' && \"lifecycle-state\"=='RUNNING'].id | [0]" \
      --raw-output 2>/dev/null || true)
if [ -n "${EXISTING:-}" ] && [ "$EXISTING" != "null" ]; then
  echo "Instance $NAME already RUNNING: $EXISTING"
  exit 0
fi

try=0
while : ; do
  try=$((try+1))
  echo "[try $try/$MAX_TRIES] launching $SHAPE ${OCPUS}ocpu/${MEM_GB}GB ..."
  if oci compute instance launch \
      --availability-domain "$AD" \
      --compartment-id "$COMPARTMENT" \
      --shape "$SHAPE" \
      --shape-config "{\"ocpus\": $OCPUS, \"memoryInGBs\": $MEM_GB}" \
      --image-id "$IMAGE" \
      --subnet-id "$SUBNET" \
      --assign-public-ip true \
      --display-name "$NAME" \
      --ssh-authorized-keys-file "$SSH_KEY" \
      --user-data-file "$CLOUD_INIT" \
      --wait-for-state RUNNING 2>/tmp/ardea-launch.err ; then
    echo "LAUNCHED."
    break
  fi
  if grep -qiE "TooManyRequests|429" /tmp/ardea-launch.err; then
    # Free-tier launch rate limit — back off hard so we stop tripping it.
    echo "  429 rate-limited; cooling down ${RL_SLEEP}s"
    [ "$try" -ge "$MAX_TRIES" ] && { echo "gave up after $MAX_TRIES tries"; exit 1; }
    sleep "$RL_SLEEP"
  elif grep -qiE "Out of host capacity|LimitExceeded|InternalError|connection to endpoint timed out|Connection.*timed out|ServiceUnavailable" /tmp/ardea-launch.err; then
    echo "  capacity/transient error; retry in ${RETRY_SLEEP}s"
    # Log the actual code+message (the JSON tail hid them — 128 undiagnosable
    # ticks before 15 Jul); full error stays in /tmp/ardea-launch.err.
    grep -E '"(code|message)":' /tmp/ardea-launch.err | head -2 || tail -2 /tmp/ardea-launch.err
    [ "$try" -ge "$MAX_TRIES" ] && { echo "gave up after $MAX_TRIES tries"; exit 1; }
    sleep "$RETRY_SLEEP"
  else
    echo "non-capacity error:"; cat /tmp/ardea-launch.err; exit 1
  fi
done

IP=$(oci compute instance list-vnics --instance-id \
      "$(oci compute instance list --compartment-id "$COMPARTMENT" \
         --query "data[?\"display-name\"=='$NAME'].id | [0]" --raw-output)" \
      --query 'data[0]."public-ip"' --raw-output)
echo "PUBLIC_IP=$IP"
echo "$IP" > /tmp/ardea-ip.txt
