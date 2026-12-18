#!/usr/bin/env bash
# Set the queue's default visibility timeout (experiment 1: 30 or 120; experiment 2: fixed 60).
# Workers never pass VisibilityTimeout on ReceiveMessage (spec 3.3), so this is all that is needed.
#   ./set_visibility.sh 30
source "$(dirname "$0")/common.sh"
[ $# -eq 1 ] || die "usage: $0 <seconds>"
Q="$(stack_output "$DATA_STACK" QueueUrl)"
aws sqs set-queue-attributes --queue-url "$Q" --attributes "VisibilityTimeout=$1"
aws sqs get-queue-attributes --queue-url "$Q" \
  --attribute-names VisibilityTimeout ReceiveMessageWaitTimeSeconds RedrivePolicy --output table
