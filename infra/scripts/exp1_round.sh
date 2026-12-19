#!/usr/bin/env bash
# 實驗一：跑「一輪」。把手動的 10 幾個步驟串起來，每一步都先印出它在做什麼。
#   ./infra/scripts/exp1_round.sh <timeout 秒> <輪次> [--yes]
#   例：./infra/scripts/exp1_round.sh 30 1        # timeout 30 秒的第 1 輪
#
# 一輪的流程：
#   0 檢查    參數、輸出檔名還沒用過、Worker 配置是 C、兩台 Worker 都正常
#   1 確認    reset 會刪光資料表：提醒上一輪要已匯出（--yes 可略過）
#   2 設定    set_visibility.sh：把 SQS timeout 改成 <timeout>，並讀回確認
#   3 清空    reset_data.sh -y：清佇列與 jobs 表（內含等 60 秒）
#   4 送任務  submit_batch.py：20 個任務（10 FEN + 10 長 PGN），背景執行
#   5 殺機器  先等任務都送完、佇列裡沒有「等待中」的訊息（否則恢復延遲會混進排隊時間），
#             再用 kill_worker.sh --mode PGN 終止正在分析 PGN 的 Worker（記下 T0）
#   6 等結束  status.sh --wait 15：等到所有任務完成、佇列清空（最多 20 分鐘），
#             再多等 60 秒：timeout 短時，被誤判重複處理的第二台 Worker 還在分析，
#             它做完被擋下才會寫入 dup_rejected，太早匯出會低估
#   7 匯出    collect_exp1.py（恢復延遲與摘要）+ collect.py（全組統一格式原始資料）
#   8 等補機  等 ASG 把被殺的 Worker 補回來，下一輪才是公平的起跑線
#
# 在 repo 根目錄或任何位置執行都可以。輸出放在 <repo>/results/exp1_t<timeout>_r<輪次>*。
source "$(dirname "$0")/common.sh"

REPO_DIR="$(cd "$INFRA_DIR/.." && pwd)"
JOBS_JSON="$REPO_DIR/experiments/test_data/exp1_jobs.json"

usage() { echo "usage: $0 <timeout seconds> <round number> [--yes]"; exit 2; }
[ $# -ge 2 ] || usage
T="$1"; R="$2"; shift 2
YES=false
for a in "$@"; do
  case "$a" in
    -y|--yes) YES=true ;;
    *) usage ;;
  esac
done
[[ "$T" =~ ^[0-9]+$ ]] || die "timeout must be a number of seconds, got '$T'"
[[ "$R" =~ ^[0-9]+$ ]] || die "round must be a number, got '$R'"

NAME="exp1_t${T}_r${R}"
LABEL="exp1-vt${T}-r${R}"
OUT="$REPO_DIR/results/$NAME"
mkdir -p "$REPO_DIR/results"
[ -f "$JOBS_JSON" ] || die "找不到 $JOBS_JSON"

step() { echo; echo "==== [$1] $2"; }

# ---------------------------------------------------------------- 0 檢查
step 0 "檢查（不會改動任何東西）"
if compgen -G "${OUT}*" >/dev/null; then
  die "results/ 已經有 ${NAME}* 的檔案。同一輪不要重跑（會覆蓋證據）；若要重做請換輪次編號或先自己搬走舊檔。"
fi
CONFIG="$(stack_param "$APP_STACK" WorkerConfig)"
[ "$CONFIG" = "C" ] || die "Worker 配置是 '$CONFIG'，實驗一要用 C（./infra/scripts/apply_config.sh C）"
API="$(stack_output "$APP_STACK" AlbUrl)"
[ -n "$API" ] || die "查不到 ALB 網址，環境是不是已經 teardown 了？"
log "ALB: $API  配置: $CONFIG  輸出前綴: results/$NAME"
log "確認兩台 Worker 都 InService（若剛殺過機器，這裡會等它補好）"
wait_asg_ready
list_workers | sed 's/^/  /'

# ---------------------------------------------------------------- 1 確認
step 1 "確認"
echo "下一步 reset_data 會『刪光』jobs 資料表與佇列。"
echo "請確定上一輪（或預演）的資料已經匯出，並且已下載備份。"
if ! $YES; then
  read -r -p "已匯出、可以清空，繼續？ [y/N] " ans
  [ "$ans" = "y" ] || [ "$ans" = "Y" ] || die "cancelled"
fi

# ---------------------------------------------------------------- 2 設定
step 2 "把 visibility timeout 設成 ${T} 秒"
"$SCRIPT_DIR/set_visibility.sh" "$T"
QURL="$(stack_output "$DATA_STACK" QueueUrl)"
GOT="$(aws sqs get-queue-attributes --queue-url "$QURL" --attribute-names VisibilityTimeout \
        --query 'Attributes.VisibilityTimeout' --output text)"
[ "$GOT" = "$T" ] || die "讀回的 VisibilityTimeout 是 $GOT，不是 $T"
log "確認：VisibilityTimeout = $GOT"

# ---------------------------------------------------------------- 3 清空
step 3 "清空佇列與資料表（含等 60 秒）"
"$SCRIPT_DIR/reset_data.sh" -y

# ---------------------------------------------------------------- 4 送任務
step 4 "送出 20 個任務（背景執行，同時準備殺 Worker）"
SUBMIT_CSV="${OUT}_submit.csv"
SUBMIT_LOG="${OUT}_submit.log"
python3 "$REPO_DIR/experiments/submit_batch.py" \
  --api-url "$API" --input "$JOBS_JSON" --interval 0.5 --output "$SUBMIT_CSV" \
  >"$SUBMIT_LOG" 2>&1 &
SUBMIT_PID=$!

# ---------------------------------------------------------------- 5 殺機器
step 5 "等任務送完、佇列排空，再終止正在分析 PGN 的 Worker"
wait "$SUBMIT_PID" || log "submit_batch 結束碼不是 0，請看 $SUBMIT_LOG"
tail -n 1 "$SUBMIT_LOG"
log "等每個任務都至少被領過一次（資料表裡沒有 PENDING，最多 10 分鐘）。這樣被殺任務的恢復時間才不含排隊。"
# 注意：不能用 SQS 可見訊息數 = 0 判斷。timeout 比分析時間短時，分析中的訊息會重新變成可見，
# 可見數要到全部做完才會歸零，那時已經沒有 RUNNING 的任務可殺。
TABLE="$(stack_output "$DATA_STACK" TableName)"
DRAINED=false
for i in $(seq 1 300); do
  PENDING="$(aws dynamodb scan --table-name "$TABLE" \
              --filter-expression '#s = :p' --expression-attribute-names '{"#s":"status"}' \
              --expression-attribute-values '{":p":{"S":"PENDING"}}' \
              --select COUNT --query 'Count' --output text)"
  if [ "$PENDING" = "0" ]; then DRAINED=true; break; fi
  sleep 2
done
$DRAINED || log "警告：10 分鐘內仍有 PENDING 任務，仍然繼續殺 Worker，這一輪的恢復延遲會含排隊時間，請在報告中註記。"
"$SCRIPT_DIR/kill_worker.sh" --label "$LABEL" --mode PGN

if ! tail -n 1 "$SUBMIT_LOG" | grep -q ' 0 failed, 0 unknown'; then
  log "警告：有任務送出失敗或結果不明（failed/unknown 不是 0），這一輪的樣本數不足 20，請在報告中註記或重跑。"
fi

# ---------------------------------------------------------------- 6 等結束
step 6 "等所有任務結束（最多 20 分鐘）"
"$SCRIPT_DIR/status.sh" --wait 15 | tee "${OUT}_status.txt"
log "再等 60 秒，讓被誤判重複處理的第二台 Worker 做完並寫入 dup_rejected"
sleep 60

# ---------------------------------------------------------------- 7 匯出
step 7 "匯出資料"
cd "$REPO_DIR"
python3 experiments/collect_exp1.py --output "results/$NAME" --timeout "$T" \
  --label "$LABEL" --submitted-csv "$SUBMIT_CSV"
python3 experiments/collect.py --out "results/${NAME}_raw" --submitted-csv "$SUBMIT_CSV"
cp "$LOG_DIR/failures.csv" "results/${NAME}_failures_copy.csv" 2>/dev/null || true

# ---------------------------------------------------------------- 8 等補機
step 8 "等 ASG 補回被殺的 Worker（下一輪的起跑線）"
wait_asg_ready
list_workers | sed 's/^/  /'

echo
echo "==== 本輪完成：$NAME"
echo "摘要："; cat "${OUT}_summary.csv"
echo
echo "DLQ 數量請看上面 status 最後一行（${NAME}_status.txt）。"
echo "提醒：把 results/ 與 infra/logs/failures.csv 下載備份。下一輪：./infra/scripts/exp1_round.sh $T $((R + 1))"
