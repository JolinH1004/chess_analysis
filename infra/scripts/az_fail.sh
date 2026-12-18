#!/usr/bin/env bash
# S2 / experiment 2: simulated AZ failure (plan 5.3.1 fallback; FIS is not available in Learner Lab).
#
# At T0, in one step:
#   1. stop the ASG from launching into the victim AZ
#        config B/C: remove the victim AZ's private subnet from the ASG
#        config A  : the ASG has only one subnet and it cannot be empty, so the Launch process
#                    is suspended instead (same meaning: AWS can no longer launch in that AZ)
#   2. terminate every worker in the victim AZ
#
#   ./az_fail.sh                      # victim AZ = AZ of the worker holding the newest RUNNING job
#   ./az_fail.sh us-east-1a           # explicit AZ
#   ./az_fail.sh --label exp2-B-S2-r1 [--mode PGN]
# Always run ./az_restore.sh afterwards.
source "$(dirname "$0")/common.sh"

LABEL="${LABEL:-}"
VICTIM_AZ=""
JOB=""
MODE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --label) LABEL="$2"; shift ;;
    --mode) MODE="$2"; shift ;;
    *-*[0-9][a-z]) VICTIM_AZ="$1" ;;
    *) die "unknown argument: $1" ;;
  esac
  shift
done

ASG="$(asg_name)"
CONFIG="$(stack_param "$APP_STACK" WorkerConfig)"

if [ -z "$VICTIM_AZ" ]; then
  log "waiting for a RUNNING job to pick the victim AZ"
  for i in $(seq 1 300); do
    line="$(running_job_and_worker "$MODE" || true)"
    if [ -n "$line" ]; then
      JOB="$(cut -f1 <<<"$line")"; holder="$(cut -f2 <<<"$line")"
      VICTIM_AZ="$(aws ec2 describe-instances --instance-ids "$holder" \
        --query 'Reservations[0].Instances[0].Placement.AvailabilityZone' --output text)"
      break
    fi
    sleep 1
  done
  [ -n "$VICTIM_AZ" ] || die "no RUNNING job within 5 minutes"
fi

VICTIMS="$(list_workers | awk -v az="$VICTIM_AZ" '$2==az && $3!="Terminating"{print $1}' | xargs)"
[ -n "$VICTIMS" ] || die "no worker in $VICTIM_AZ"

AZA="$(stack_output "$APP_STACK" AzA)"
if [ "$VICTIM_AZ" = "$AZA" ]; then KEEP="$(stack_output "$APP_STACK" PrivateSubnetB)"
else KEEP="$(stack_output "$APP_STACK" PrivateSubnetA)"; fi

T0="$(now_iso)"
if [ "$CONFIG" = "A" ]; then
  aws autoscaling suspend-processes --auto-scaling-group-name "$ASG" --scaling-processes Launch
  NOTE="config A: Launch suspended (no other AZ)"
else
  aws autoscaling update-auto-scaling-group --auto-scaling-group-name "$ASG" --vpc-zone-identifier "$KEEP"
  NOTE="ASG subnets -> $KEEP only"
fi
# shellcheck disable=SC2086
aws ec2 terminate-instances --instance-ids $VICTIMS >/dev/null
log "AZ failure in $VICTIM_AZ at $T0: terminated $VICTIMS; $NOTE"

CSV="$LOG_DIR/failures.csv"
[ -f "$CSV" ] || echo "label,scenario,config,t0_local,victim_az,instances,job_id,note" > "$CSV"
echo "$LABEL,S2,$CONFIG,$T0,$VICTIM_AZ,$VICTIMS,$JOB,$NOTE" >> "$CSV"
echo "T0=$T0 az=$VICTIM_AZ instances=$VICTIMS"
echo "When the round is over: ./az_restore.sh"
