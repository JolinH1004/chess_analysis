#!/usr/bin/env bash
# Switch the worker layout between experiment-2 configurations (plan 5.2) and show where workers run.
#
#   ./apply_config.sh A    # 1 worker, ASG + Interface Endpoints in AZ A only
#   ./apply_config.sh B    # 1 worker, ASG + Interface Endpoints in AZ A and B
#   ./apply_config.sh C    # 2 workers (one per AZ), endpoints in both AZs (also experiment 1)
#   ./apply_config.sh      # no argument: just print the current config and worker AZs
#
# A change of ASG subnets (A <-> B/C) replaces the workers through a rolling update;
# B <-> C only changes the size, so the existing worker stays and one is added or removed.
source "$(dirname "$0")/common.sh"

stack_exists "$APP_STACK" || die "app stack $APP_STACK not found; run ./deploy.sh first"

if [ $# -ge 1 ]; then
  case "$1" in A|B|C) ;; *) die "usage: $0 A|B|C" ;; esac
  current="$(stack_param "$APP_STACK" WorkerConfig)"
  if [ "$current" = "$1" ]; then
    log "already config $1"
  else
    log "switching config $current -> $1 (about 3-5 minutes)"
    aws cloudformation deploy --stack-name "$APP_STACK" \
      --template-file "$TEMPLATE_DIR/app.yaml" \
      --parameter-overrides "WorkerConfig=$1" --no-fail-on-empty-changeset
  fi
  # remember it, so deploy.sh after the next teardown comes back in the same config
  if [ -f "$INFRA_DIR/deploy.env" ]; then sed -i "s/^WorkerConfig=.*/WorkerConfig=$1/" "$INFRA_DIR/deploy.env"; fi
  wait_asg_ready
fi

AZA="$(stack_output "$APP_STACK" AzA)"; AZB="$(stack_output "$APP_STACK" AzB)"
echo "Config: $(stack_param "$APP_STACK" WorkerConfig)   (AZ A = $AZA, AZ B = $AZB)"
echo "ASG subnets: $(aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names "$(asg_name)" \
  --query 'AutoScalingGroups[0].VPCZoneIdentifier' --output text)"
echo "Interface endpoint subnets (SQS): $(aws ec2 describe-vpc-endpoints \
  --vpc-endpoint-ids "$(stack_output "$APP_STACK" SqsEndpointId)" \
  --query 'VpcEndpoints[0].SubnetIds' --output text)"
echo "Workers (instance / AZ / state / health):"
list_workers | sed 's/^/  /'

if [ "$(stack_param "$APP_STACK" WorkerConfig)" = "C" ]; then
  n=$(list_workers | awk '$3=="InService"{print $2}' | sort -u | wc -l)
  [ "$n" -eq 2 ] && echo "OK: one worker in each AZ" || echo "WARNING: config C but workers are not spread over 2 AZs"
fi
