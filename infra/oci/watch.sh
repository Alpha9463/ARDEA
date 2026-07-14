#!/usr/bin/env bash
# One watcher tick: make a single A1 launch attempt; if an instance is up,
# deploy the stack and stop. Run every ~5 min by the LaunchAgent (com.ardea.oci-watch).
# Single attempt per tick keeps us well under OCI's free-tier launch rate limit.
set -uo pipefail
export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
LOG=/tmp/ardea-watch.log
MARKER=/tmp/ardea-deployed
LOCK=/tmp/ardea-watch.lock
NAME=ardea-live

# Prevent overlapping ticks (a deploy can outlast the 5-min interval).
if ! mkdir "$LOCK" 2>/dev/null; then echo "$(date) tick skipped (locked)" >>"$LOG"; exit 0; fi
trap 'rmdir "$LOCK" 2>/dev/null || true' EXIT

{
  echo "=== $(date) tick ==="
  [ -f "$MARKER" ] && { echo "already deployed; watcher idle"; exit 0; }

  # Alternate the ask between ticks: the full 2 OCPU/12 GB, then a 1 OCPU/6 GB
  # FOOTHOLD. Small A1 asks clear "Out of host capacity" far more often, and
  # A1.Flex resizes in place afterwards — landing anything beats waiting for
  # the full shape (verified 14-15 Jul: 128 consecutive 2/12 refusals while
  # tenancy limits showed 41 free cores, i.e. pure host starvation).
  # An explicit OCPUS/MEM_GB in the environment disables the alternation
  # entirely (a partial override must not pair with the alternating half).
  if [ -n "${OCPUS:-}" ] || [ -n "${MEM_GB:-}" ]; then
    ASK_OCPUS="${OCPUS:-2}"; ASK_MEM="${MEM_GB:-12}"
  else
    ALT=/tmp/ardea-watch-alt
    if [ -f "$ALT" ]; then rm -f "$ALT"; ASK_OCPUS=1; ASK_MEM=6
    else touch "$ALT"; ASK_OCPUS=2; ASK_MEM=12; fi
  fi

  # One spaced launch attempt (exits 0 + writes /tmp/ardea-ip.txt on success or
  # if the instance already exists; exits 1 on capacity-out / transient errors).
  if OCPUS="$ASK_OCPUS" MEM_GB="$ASK_MEM" MAX_TRIES=1 bash infra/oci/launch.sh; then
    TENANCY=$(grep '^tenancy' ~/.oci/config | cut -d= -f2)
    IID=$(oci compute instance list --compartment-id "$TENANCY" \
          --query "data[?\"display-name\"=='$NAME' && \"lifecycle-state\"=='RUNNING'].id | [0]" --raw-output)
    IP=$(oci compute instance list-vnics --instance-id "$IID" \
          --query 'data[0]."public-ip"' --raw-output)
    echo "instance RUNNING at $IP — deploying"
    [ -f .env ] && { set -a; . ./.env; set +a; }
    if bash infra/oci/deploy.sh "$IP"; then
      touch "$MARKER"
      echo "DEPLOYED: http://$IP:5173 (UI)  http://$IP:8000/docs (API)"
      # Foothold check keys off the instance's ACTUAL shape (deploy often
      # succeeds ticks after the launch, when the ask parity has flipped),
      # and only prints a resize command with a well-formed instance id.
      ACTUAL_OCPUS=""
      case "$IID" in ocid1.instance.*)
        ACTUAL_OCPUS=$(oci compute instance get --instance-id "$IID" \
            --query 'data."shape-config".ocpus' --raw-output 2>/dev/null || true) ;;
      esac
      if [ "${ACTUAL_OCPUS%%.*}" = "1" ]; then
        echo "NOTE: running on a 1 OCPU foothold — grow it in place with:"
        echo "  oci compute instance update --instance-id $IID --shape-config '{\"ocpus\": 2, \"memoryInGBs\": 12}'"
      fi
    else
      echo "deploy failed; will retry next tick"
    fi
  else
    echo "no A1 capacity this tick; will retry in ~5 min"
  fi
} >>"$LOG" 2>&1
