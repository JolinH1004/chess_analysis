#!/usr/bin/env bash
# Undo az_fail.sh: resume all ASG processes and put back the normal subnet list for the current config.
source "$(dirname "$0")/common.sh"

ASG="$(asg_name)"
aws autoscaling resume-processes --auto-scaling-group-name "$ASG"
aws autoscaling update-auto-scaling-group --auto-scaling-group-name "$ASG" \
  --vpc-zone-identifier "$(stack_output "$APP_STACK" AsgSubnets)"
log "ASG restored; waiting for capacity"
wait_asg_ready
# In config C the ASG may now launch into the restored AZ and terminate one extra worker
# (AZ rebalancing). Wait until apply_config.sh prints "OK: one worker in each AZ" before the next round.
"$SCRIPT_DIR/apply_config.sh"
