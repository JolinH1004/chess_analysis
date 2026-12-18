#!/usr/bin/env bash
# Optional (plan 5.8): web-tier ALB failover. Stops the Web EC2 in one AZ while calling /health
# every 0.5 s, then reports how many requests failed and how long until only the healthy AZ answered.
#   ./alb_failover_test.sh            # stops web A
#   ./alb_failover_test.sh B
# The stopped instance is started again at the end.
source "$(dirname "$0")/common.sh"

SIDE="${1:-A}"
URL="$(stack_output "$APP_STACK" AlbUrl)/health"
VICTIM="$(stack_output "$APP_STACK" "WebInstance$SIDE")"
OUT="$LOG_DIR/alb-failover-$(date -u +%Y%m%d-%H%M%S).csv"
echo "time,http_code,body" > "$OUT"

probe() { for i in $(seq 1 "$1"); do
  r="$(curl -s -m 2 -w ' %{http_code}' "$URL" || echo ' 000')"
  echo "$(now_iso),${r##* },${r% *}" >> "$OUT"; sleep 0.5; done; }

log "baseline 10 s"; probe 20
T0="$(now_iso)"; aws ec2 stop-instances --instance-ids "$VICTIM" >/dev/null
log "stopped web $SIDE ($VICTIM) at $T0; probing 90 s"; probe 180
aws ec2 start-instances --instance-ids "$VICTIM" >/dev/null
log "restarted $VICTIM"

echo "T0=$T0  results: $OUT"
awk -F, -v t0="$T0" 'NR>1 && $1>=t0 {n++; if ($2!="200") f++; if ($3 ~ /'"$VICTIM"'/) last=$1}
  END {printf "after T0: %d requests, %d failed, last answer from stopped instance at %s\n", n, f, (last?last:"none")}' "$OUT"
