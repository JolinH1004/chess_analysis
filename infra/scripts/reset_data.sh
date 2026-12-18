#!/usr/bin/env bash
# Start an experiment round from a clean state: purge the queue (and optionally the DLQ),
# then delete every item in the jobs table, WORKER# rows included.
# Export your data with collect.py BEFORE running this.
#   ./reset_data.sh           # queue + table
#   ./reset_data.sh --dlq     # also purge the DLQ
#   ./reset_data.sh -y        # no confirmation prompt (for scripted rounds)
source "$(dirname "$0")/common.sh"

Q="$(stack_output "$DATA_STACK" QueueUrl)"
T="$(stack_output "$DATA_STACK" TableName)"

YES=false; DLQ=false
for a in "$@"; do
  case "$a" in
    -y|--yes) YES=true ;;
    --dlq) DLQ=true ;;
    *) die "unknown argument: $a" ;;
  esac
done
if ! $YES; then
  read -r -p "Delete ALL items in table '$T' and purge the queue? [y/N] " ans
  [ "$ans" = "y" ] || [ "$ans" = "Y" ] || die "cancelled"
fi

log "purging queue (SQS allows one purge per 60 s)"
aws sqs purge-queue --queue-url "$Q" || log "purge refused (probably purged <60 s ago); waiting"
if $DLQ; then
  aws sqs purge-queue --queue-url "$(stack_output "$DATA_STACK" DlqUrl)" || true
fi

log "waiting 60 s so jobs already being analysed finish before their rows are deleted"
sleep 60

log "deleting items from $T"
aws dynamodb scan --table-name "$T" --projection-expression job_id --output json \
| python3 -c '
import json, sys, subprocess
items = json.load(sys.stdin).get("Items", [])
table = sys.argv[1]
for i in range(0, len(items), 25):
    batch = [{"DeleteRequest": {"Key": {"job_id": it["job_id"]}}} for it in items[i:i+25]]
    req = {table: batch}
    while req:
        out = subprocess.run(["aws", "dynamodb", "batch-write-item", "--request-items",
                              json.dumps(req), "--output", "json"],
                             capture_output=True, text=True, check=True).stdout
        req = json.loads(out or "{}").get("UnprocessedItems") or None
print(f"deleted {len(items)} items", file=sys.stderr)
' "$T"
log "done"
