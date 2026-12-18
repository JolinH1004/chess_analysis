# shellcheck shell=bash
# Shared settings and helpers. Sourced by the other scripts; do not run directly.
# Run everything from AWS CloudShell (us-east-1) or a terminal with the Learner Lab credentials.
set -euo pipefail

export AWS_REGION="${AWS_REGION:-us-east-1}"
export AWS_DEFAULT_REGION="$AWS_REGION"
export AWS_PAGER=""

DATA_STACK="${DATA_STACK:-stockfish-data}"
APP_STACK="${APP_STACK:-stockfish-app}"
GROUP_NAME="${GROUP_NAME:-g3}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INFRA_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
TEMPLATE_DIR="$INFRA_DIR/templates"
LOG_DIR="$INFRA_DIR/logs"
mkdir -p "$LOG_DIR"

log() { echo "[$(date -u +%H:%M:%S)] $*" >&2; }
die() { echo "ERROR: $*" >&2; exit 1; }

# UTC ISO 8601 with milliseconds (spec 3.1)
now_iso() { date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }

stack_exists() {
  aws cloudformation describe-stacks --stack-name "$1" >/dev/null 2>&1
}

# stack_output <stack> <OutputKey>
stack_output() {
  aws cloudformation describe-stacks --stack-name "$1" \
    --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue" --output text
}

# stack_param <stack> <ParameterKey>
stack_param() {
  aws cloudformation describe-stacks --stack-name "$1" \
    --query "Stacks[0].Parameters[?ParameterKey=='$2'].ParameterValue" --output text
}

asg_name() { stack_output "$APP_STACK" AsgName; }

# Prints: instance-id  AZ  lifecycle  health  (one line per worker in the ASG)
list_workers() {
  aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names "$(asg_name)" \
    --query 'AutoScalingGroups[0].Instances[].[InstanceId,AvailabilityZone,LifecycleState,HealthStatus]' \
    --output text | sort -k2
}

# Waits until the ASG has <desired> InService+Healthy instances.
wait_asg_ready() {
  local asg desired ready i
  asg="$(asg_name)"
  for i in $(seq 1 90); do
    desired=$(aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names "$asg" \
      --query 'AutoScalingGroups[0].DesiredCapacity' --output text)
    ready=$(aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names "$asg" \
      --query "length(AutoScalingGroups[0].Instances[?LifecycleState=='InService' && HealthStatus=='Healthy'])" \
      --output text)
    if [ "$ready" = "$desired" ]; then
      log "ASG ready: $ready/$desired InService"
      return 0
    fi
    sleep 10
  done
  die "ASG did not become ready in 15 minutes"
}

# Job id of the most recently started RUNNING job and the worker that has it (tab separated).
# Used to pick the victim for S1/S2 failure injection.
#   running_job_and_worker          any mode
#   running_job_and_worker PGN      only PGN jobs (experiment 1 must kill a worker in the middle of a PGN)
running_job_and_worker() {
  local mode="${1:-}"
  local fexpr='#s = :r'
  local names='{"#s":"status"}'
  local values='{":r":{"S":"RUNNING"}}'
  if [ -n "$mode" ]; then
    fexpr='#s = :r AND #m = :m'
    names='{"#s":"status","#m":"mode"}'
    values="{\":r\":{\"S\":\"RUNNING\"},\":m\":{\"S\":\"$mode\"}}"
  fi
  aws dynamodb scan --table-name "$(stack_output "$DATA_STACK" TableName)" \
    --filter-expression "$fexpr" \
    --expression-attribute-names "$names" \
    --expression-attribute-values "$values" \
    --projection-expression 'job_id, attempts' --output json \
  | python3 -c '
import json, sys
items = json.load(sys.stdin).get("Items", [])
best = None
for it in items:
    atts = it.get("attempts", {}).get("L", [])
    if not atts:
        continue
    last = atts[-1]["M"]
    rec = (last["started_at"]["S"], it["job_id"]["S"], last["worker_id"]["S"])
    if best is None or rec > best:
        best = rec
if best:
    print(best[1] + "\t" + best[2])
'
}
