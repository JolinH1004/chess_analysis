#!/usr/bin/env bash
# S1 / experiment 1: terminate the worker that is analysing a job right now.
#   ./kill_worker.sh                 # wait for a RUNNING job, kill the worker holding it
#   ./kill_worker.sh i-0abc...       # kill a specific instance
#   ./kill_worker.sh --label exp1-vt30-r1 --mode PGN   # only kill while a PGN job is running
# Appends a line to infra/logs/failures.csv (local T_kill; use t0_from_cloudtrail.sh for the AWS-side time).
source "$(dirname "$0")/common.sh"

LABEL="${LABEL:-}"
TARGET=""
JOB=""
MODE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --label) LABEL="$2"; shift ;;
    --mode) MODE="$2"; shift ;;
    i-*) TARGET="$1" ;;
    *) die "unknown argument: $1" ;;
  esac
  shift
done

if [ -z "$TARGET" ]; then
  log "waiting for a RUNNING job (Ctrl-C to stop)"
  for i in $(seq 1 300); do
    line="$(running_job_and_worker "$MODE" || true)"
    if [ -n "$line" ]; then
      JOB="$(cut -f1 <<<"$line")"; TARGET="$(cut -f2 <<<"$line")"
      break
    fi
    sleep 1
  done
  [ -n "$TARGET" ] || die "no RUNNING job within 5 minutes"
fi

AZ="$(aws ec2 describe-instances --instance-ids "$TARGET" \
  --query 'Reservations[0].Instances[0].Placement.AvailabilityZone' --output text)"
T0="$(now_iso)"
aws ec2 terminate-instances --instance-ids "$TARGET" >/dev/null
log "terminated $TARGET ($AZ) at $T0, job ${JOB:-?}"

CSV="$LOG_DIR/failures.csv"
[ -f "$CSV" ] || echo "label,scenario,config,t0_local,victim_az,instances,job_id,note" > "$CSV"
echo "$LABEL,S1,$(stack_param "$APP_STACK" WorkerConfig),$T0,$AZ,$TARGET,$JOB," >> "$CSV"
echo "T0=$T0 instance=$TARGET az=$AZ job=${JOB:-}"
