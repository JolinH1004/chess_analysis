#!/usr/bin/env bash
# Progress of the current round: job counts by status, queue depth, DLQ depth, workers.
#   ./status.sh              # print once
#   ./status.sh --wait 15    # repeat every 15 s until nothing is PENDING/RUNNING and the queue is empty
#                            # (gives up after 20 minutes = the plan's "未恢復" timeout)
source "$(dirname "$0")/common.sh"

T="$(stack_output "$DATA_STACK" TableName)"
Q="$(stack_output "$DATA_STACK" QueueUrl)"
D="$(stack_output "$DATA_STACK" DlqUrl)"

once() {
  local counts q dlq
  counts="$(aws dynamodb scan --table-name "$T" \
    --filter-expression 'NOT begins_with(job_id, :w)' \
    --expression-attribute-values '{":w":{"S":"WORKER#"}}' \
    --projection-expression '#s' --expression-attribute-names '{"#s":"status"}' \
    --query 'Items[].status.S' --output text | tr '\t' '\n' | grep -v '^$' | sort | uniq -c | xargs)"
  q="$(aws sqs get-queue-attributes --queue-url "$Q" \
    --attribute-names ApproximateNumberOfMessages ApproximateNumberOfMessagesNotVisible \
    --query 'Attributes.[ApproximateNumberOfMessages,ApproximateNumberOfMessagesNotVisible]' --output text)"
  dlq="$(aws sqs get-queue-attributes --queue-url "$D" --attribute-names ApproximateNumberOfMessages \
    --query 'Attributes.ApproximateNumberOfMessages' --output text)"
  echo "[$(now_iso)] jobs: ${counts:-none} | queue visible/in-flight: $(echo "$q" | tr '\t' '/') | DLQ: $dlq"
  STATE_COUNTS="$counts"; STATE_Q="$q"
}

if [ "${1:-}" = "--wait" ]; then
  every="${2:-15}"
  end=$(( $(date +%s) + 1200 ))
  while true; do
    once
    read -r visible inflight <<<"$STATE_Q"
    if ! grep -qE 'PENDING|RUNNING' <<<"$STATE_COUNTS" && [ $((visible + inflight)) -eq 0 ]; then
      echo "round finished"; break
    fi
    if [ "$(date +%s)" -ge "$end" ]; then
      echo "20 minutes passed: record unfinished jobs as 未恢復"; break
    fi
    sleep "$every"
  done
else
  once
fi
echo "workers:"
list_workers | sed 's/^/  /'
