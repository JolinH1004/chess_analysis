#!/usr/bin/env bash
# 實驗一：一次跑完全部 12 輪（4 個 timeout × 3 輪），再彙整、畫圖、打包備份（組員 2）。
#
#   mkdir -p results/logs
#   nohup ./infra/scripts/exp1_all.sh > results/logs/all.log 2>&1 &
#   tail -f results/logs/all.log          # 看進度（Ctrl-C 只會停止 tail，不會停實驗）
#
# 可以隨時重跑：已經有『有效』結果的輪次會自動跳過，只補沒跑的。
# 順序是「輪次優先」：先把 4 個 timeout 各跑第 1 輪，再各跑第 2 輪……
#   這樣如果環境隨時間漂移（機器變慢等），影響會平均分到每個 timeout，而不是全壓在最後一個。
#
# 『基礎設施失敗』會自動搬到 results/aborted/ 並重跑（最多 --max-retries 次）：
#   結束碼不是 0、任務送出有 failed/unknown、沒有殺到任何 PGN 任務、殺的時候已分析秒數不合理。
# 『實驗結果不好看』不會被重跑（那是資料，不是故障）：
#   完成率 < 100%、DLQ > 0、重複處理、接手時間比預測多很多，都照實保留，彙整時會標記。
#
# 不會自動 teardown。全部結束後請自己確認結果已下載，再執行 ./infra/scripts/teardown.sh 並 End Lab。
source "$(dirname "$0")/common.sh"

REPO_DIR="$(cd "$INFRA_DIR/.." && pwd)"
RESULTS="$REPO_DIR/results"
TIMEOUTS="30 45 60 120"
ROUNDS=3
MAX_RETRIES=2
while [ $# -gt 0 ]; do
  case "$1" in
    --timeouts)    TIMEOUTS="$2"; shift 2 ;;
    --rounds)      ROUNDS="$2"; shift 2 ;;
    --max-retries) MAX_RETRIES="$2"; shift 2 ;;
    *) echo "usage: $0 [--timeouts \"30 45 60 120\"] [--rounds 3] [--max-retries 2]"; exit 2 ;;
  esac
done
mkdir -p "$RESULTS/logs" "$RESULTS/aborted"

# 檢查某一輪的結果是否『有效』。印出原因；有效回傳 0，基礎設施失敗回傳 1。
check_round() {  # $1=timeout $2=round
  python3 - "$RESULTS" "$1" "$2" <<'PY'
import csv, sys
from pathlib import Path
res, t, r = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
p = res / f"exp1_t{t}_r{r}"
def bad(msg): print("BAD 無效：" + msg); sys.exit(1)
summ = Path(f"{p}_summary.csv")
if not summ.exists(): bad("沒有 summary.csv")
rows = list(csv.DictReader(open(summ, newline="", encoding="utf-8-sig")))
if len(rows) != 1: bad("summary 不是 1 列")
s = rows[0]
log = Path(f"{p}_submit.log")
if not log.exists() or " 0 failed, 0 unknown" not in log.read_text(errors="replace"):
    bad("任務送出有 failed/unknown，樣本不足 20")
if not s.get("killed_job_id"): bad("沒有殺到任何 PGN 任務")
try: el = float(s["elapsed_before_kill_s"])
except Exception: bad("算不出被殺前已分析秒數")
if not (0 <= el < 40): bad(f"被殺前已分析秒數 {el} 不在 0–40 之間（不是在分析途中殺的）")
warn = []
if s.get("done") != s.get("jobs"): warn.append(f"完成 {s.get('done')}/{s.get('jobs')}")
try:
    if abs(float(s["pickup_residual_s"])) > 10: warn.append(f"接手殘差 {s['pickup_residual_s']} 秒（含排隊或等待）")
except Exception: warn.append("沒有接手殘差")
print("OK 有效" + (("（注意：" + "；".join(warn) + "）") if warn else ""))
PY
}

archive_round() {  # 把這一輪的檔案搬到 aborted/，不刪除
  local name="$1" k=1
  while compgen -G "$RESULTS/aborted/${name}_attempt${k}*" >/dev/null; do k=$((k+1)); done
  local f
  for f in "$RESULTS/${name}"*; do
    [ -e "$f" ] || continue
    mv "$f" "$RESULTS/aborted/${name}_attempt${k}_$(basename "$f" | sed "s/^${name}//")"
  done
  log "已把 ${name}* 搬到 results/aborted/（第 $k 次嘗試）"
}

START=$(date +%s)
FAILED_ROUNDS=""
log "計畫：timeout = $TIMEOUTS ；每個 $ROUNDS 輪；最多重試 $MAX_RETRIES 次"
for R in $(seq 1 "$ROUNDS"); do
  for T in $TIMEOUTS; do
    NAME="exp1_t${T}_r${R}"
    if [ -f "$RESULTS/${NAME}_summary.csv" ] && check_round "$T" "$R" >/dev/null; then
      log "略過 $NAME（已有有效結果）"; continue
    fi
    compgen -G "$RESULTS/${NAME}*" >/dev/null && archive_round "$NAME"

    ATTEMPT=0
    while :; do
      ATTEMPT=$((ATTEMPT+1))
      echo; echo "################ $NAME  第 $ATTEMPT 次嘗試  ($(date '+%F %T')) ################"
      RC=0
      "$SCRIPT_DIR/exp1_round.sh" "$T" "$R" --yes 2>&1 | tee "$RESULTS/logs/${NAME}_attempt${ATTEMPT}.log" \
        || true
      RC="${PIPESTATUS[0]}"
      if [ "$RC" -eq 0 ]; then VERDICT="$(check_round "$T" "$R" || true)"; else VERDICT="BAD 無效：exp1_round.sh 結束碼 $RC"; fi
      log "$NAME → $VERDICT"
      case "$VERDICT" in OK*) break ;; esac
      archive_round "$NAME"
      if [ "$ATTEMPT" -gt "$MAX_RETRIES" ]; then
        log "$NAME 重試 $MAX_RETRIES 次仍失敗，放棄這一輪，繼續下一輪（請事後檢查原因）"
        FAILED_ROUNDS="$FAILED_ROUNDS $NAME"; break
      fi
      log "等 30 秒後重跑 $NAME"; sleep 30
    done
  done
done

echo; echo "################ 全部輪次結束，花了 $(( ($(date +%s) - START) / 60 )) 分鐘 ################"
[ -z "$FAILED_ROUNDS" ] || log "放棄的輪次：$FAILED_ROUNDS"

# ------------------------------------------------------------- 彙整
OUTDIR="$RESULTS/exp1_final"
[ -d "$OUTDIR" ] && [ -n "$(ls -A "$OUTDIR" 2>/dev/null)" ] && OUTDIR="$RESULTS/exp1_final_$(date +%Y%m%d_%H%M%S)"
log "彙整 → $OUTDIR"
python3 "$REPO_DIR/experiments/aggregate_exp1.py" --results "$RESULTS" --out "$OUTDIR" || log "彙整失敗，請看上面訊息"

# ------------------------------------------------------------- 畫圖（CloudShell 沒有中文字型時圖會用英文標籤）
if python3 -c "import matplotlib" 2>/dev/null; then
  python3 "$REPO_DIR/experiments/plot_exp1.py" --data "$OUTDIR" --out "$OUTDIR/figures" || log "畫圖失敗"
else
  log "沒有 matplotlib；圖請下載資料後在自己電腦執行：python experiments/plot_exp1.py --data $OUTDIR"
fi

# ------------------------------------------------------------- 備份
TAR="$HOME/exp1_backup.tar.gz"
( cd "$REPO_DIR" && tar -czf "$TAR" results infra/logs/failures.csv 2>/dev/null ) && log "已打包備份：$TAR（CloudShell → Actions → Download file）"
echo
echo "下一步：1) 下載 $TAR  2) 把彙整結果貼給 Claude 審視  3) 確認不再需要 AWS 後 ./infra/scripts/teardown.sh 並 End Lab"
