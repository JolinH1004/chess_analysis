#!/usr/bin/env bash
# End-to-end check through the ALB: health, 400 on bad input, one FEN job and one PGN job to DONE.
#   ./smoke_test.sh            # FEN + PGN (the PGN takes ~40 s with the placeholder worker)
#   ./smoke_test.sh --fen-only
source "$(dirname "$0")/common.sh"

URL="$(stack_output "$APP_STACK" AlbUrl)"
FEN_ONLY=false; [ "${1:-}" = "--fen-only" ] && FEN_ONLY=true
fail=0
check() { if [ "$1" = "$2" ]; then echo "  PASS $3"; else echo "  FAIL $3 (got $1, want $2)"; fail=1; fi; }

echo "ALB: $URL"
echo "1. health (several calls, should hit both AZs)"
for i in 1 2 3 4 5 6; do curl -s "$URL/health"; echo; done | sort | uniq -c | sed 's/^/  /'
check "$(curl -s -o /dev/null -w '%{http_code}' "$URL/health")" 200 "GET /health"

echo "2. bad input -> 400"
check "$(curl -s -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' \
  -d '{"mode":"FEN","input":"not a fen"}' "$URL/jobs")" 400 "invalid FEN"
check "$(curl -s -o /dev/null -w '%{http_code}' "$URL/jobs/does-not-exist")" 404 "unknown job"

submit() { curl -s -H 'Content-Type: application/json' -d "$1" "$URL/jobs" \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["job_id"])'; }
wait_done() {
  local id=$1 limit=$2 st=""
  for i in $(seq 1 "$limit"); do
    st=$(curl -s "$URL/jobs/$id" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("status",""))')
    [ "$st" = "DONE" ] || [ "$st" = "FAILED" ] && break
    sleep 2
  done
  echo "$st"
}

echo "3. FEN job"
FEN='{"mode":"FEN","input":"rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"}'
id=$(submit "$FEN"); echo "  job $id"
check "$(wait_done "$id" 60)" DONE "FEN job finished"
curl -s "$URL/jobs/$id"; echo

if ! $FEN_ONLY; then
  echo "4. PGN job (about 40 s)"
  PGN='{"mode":"PGN","side":"white","input":"1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 *"}'
  id=$(submit "$PGN"); echo "  job $id"
  check "$(wait_done "$id" 90)" DONE "PGN job finished (S3 + SQS + DynamoDB path)"
  curl -s "$URL/jobs/$id"; echo
fi

[ $fail -eq 0 ] && echo "ALL PASSED" || { echo "SOME CHECKS FAILED"; exit 1; }
