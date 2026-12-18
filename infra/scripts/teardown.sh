#!/usr/bin/env bash
# End of every lab session: delete the app stack (ALB, Interface Endpoints, EC2 = the hourly costs).
# The data stack (S3, DynamoDB, SQS) is kept; it costs almost nothing when idle.
#
#   ./teardown.sh          # delete app stack only (do this every day)
#   ./teardown.sh --all    # end of project: also empty + delete the data stack and baked AMIs
source "$(dirname "$0")/common.sh"

ALL=false; [ "${1:-}" = "--all" ] && ALL=true

# leftover AMI build instances
LEFT="$(aws ec2 describe-instances \
  --filters Name=tag:Name,Values=stockfish-ami-build Name=instance-state-name,Values=pending,running,stopping,stopped \
  --query 'Reservations[].Instances[].InstanceId' --output text)"
[ -n "$LEFT" ] && { log "terminating leftover build instances: $LEFT"; aws ec2 terminate-instances --instance-ids $LEFT >/dev/null; }

if stack_exists "$APP_STACK"; then
  log "deleting $APP_STACK (about 3-5 minutes)"
  aws autoscaling resume-processes --auto-scaling-group-name "$(asg_name)" 2>/dev/null || true
  aws cloudformation delete-stack --stack-name "$APP_STACK"
  aws cloudformation wait stack-delete-complete --stack-name "$APP_STACK"
  log "app stack deleted"
else
  log "app stack not deployed"
fi

if $ALL; then
  read -r -p "Delete the data stack, ALL jobs/PGN data and baked AMIs? Export results first. [y/N] " ans
  [ "$ans" = "y" ] || [ "$ans" = "Y" ] || die "cancelled"
  if stack_exists "$DATA_STACK"; then
    B="$(stack_output "$DATA_STACK" BucketName)"
    aws s3 rm "s3://$B" --recursive --only-show-errors || true
    aws cloudformation delete-stack --stack-name "$DATA_STACK"
    aws cloudformation wait stack-delete-complete --stack-name "$DATA_STACK"
    log "data stack deleted"
  fi
  for ami in $(aws ec2 describe-images --owners self --filters Name=tag:Project,Values=stockfish \
                 --query 'Images[].ImageId' --output text); do
    snaps="$(aws ec2 describe-images --image-ids "$ami" \
      --query 'Images[0].BlockDeviceMappings[].Ebs.SnapshotId' --output text)"
    aws ec2 deregister-image --image-id "$ami"
    for s in $snaps; do aws ec2 delete-snapshot --snapshot-id "$s" || true; done
    log "deregistered $ami"
  done
fi

log "remaining running/stopped instances in this region (should be none, or only your own extras):"
aws ec2 describe-instances --filters Name=instance-state-name,Values=pending,running,stopping,stopped \
  --query 'Reservations[].Instances[].[InstanceId,InstanceType,Tags[?Key==`Name`]|[0].Value]' --output text
