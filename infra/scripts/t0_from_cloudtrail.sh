#!/usr/bin/env bash
# AWS-side time of a failure (plan 5.5: T0 from CloudTrail, not the local clock) plus the ASG
# activity times (T_detect = StartTime of the replacement launch).
# CloudTrail event history can lag 5-15 minutes; run this after the round, not during it.
#   ./t0_from_cloudtrail.sh i-0abc...          # TerminateInstances event for that instance
source "$(dirname "$0")/common.sh"
[ $# -ge 1 ] || die "usage: $0 <instance-id>"

echo "CloudTrail TerminateInstances for $1:"
aws cloudtrail lookup-events \
  --lookup-attributes "AttributeKey=ResourceName,AttributeValue=$1" \
  --query "Events[?EventName=='TerminateInstances'].[EventTime,EventName,Username]" --output text

echo
echo "Recent ASG activities (StartTime / EndTime / StatusCode / Description):"
aws autoscaling describe-scaling-activities --auto-scaling-group-name "$(asg_name)" --max-items 10 \
  --query 'Activities[].[StartTime,EndTime,StatusCode,Description]' --output text
