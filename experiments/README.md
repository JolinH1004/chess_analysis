# experiments/（組員 3、4）

| 檔案 | 用途 |
|---|---|
| `submit_batch.py` | 批次送件腳本（給組員 2、4 執行實驗用） |
| `build_test_data.py` | 產生測試資料（固定種子，可重現） |
| `validate_test_data.py` | 用 python-chess 驗證測試資料 |
| `test_data/` | 測試資料，說明見 `test_data/README.md` |
| `collect.py` | 從 DynamoDB 匯出任務與 Worker 紀錄（組員 4），唯讀 |
| `collect_exp1.py` | 實驗一專用匯出，另外算出被殺任務的恢復延遲 |

## 環境

```bash
python3 -m venv .venv                      # 已存在可略過
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m playwright install chromium   # 只有跑前端瀏覽器測試才需要
```

`submit_batch.py` **只用 Python 標準函式庫**，在任何有 Python 3.8+ 的機器（含 EC2 / CloudShell）都能直接執行。

## collect.py

唯讀匯出 `jobs` 資料表，不會修改任何資料。需要 Python 3.9+ 與 boto3，並且有 AWS 憑證（EC2 / CloudShell 上直接可用）。

```bash
python experiments/collect.py --out results/exp2_B_S2_r1 \
  --submitted-csv results/exp2_B_S2_r1.csv \
  --asg stockfish-worker-asg
```

| 參數 | 必填 | 說明 |
|---|---|---|
| `--out` | ✓ | 輸出資料夾；**必須是新的或空的**，否則拒絕執行，避免蓋掉實驗資料。每一輪用不同資料夾 |
| `--submitted-csv` | | `submit_batch.py` 的輸出 CSV（要有 `job_id` 欄）。有給就只匯出這一批任務，沒找到的標成 `MISSING`；沒給就匯出整張表 |
| `--asg` | | Worker ASG 名稱，有給就另外匯出 Scaling activities（實驗二用）。名稱是 `stockfish-worker-asg` |
| `--table` | | DynamoDB 資料表，預設 `jobs` |
| `--region` | | 預設 `us-east-1` |

輸出：

| 檔案 | 內容 |
|---|---|
| `jobs.csv` | 每個任務一列：`job_id,status,created_at,finished_at,worker_id,attempts,dup_rejected`。`attempts` 是 JSON 字串 |
| `workers.csv` | Worker 啟動紀錄（資料表中 `WORKER#` 開頭的列）：`job_id,worker_id,started_at,az,worker_kind` |
| `asg_activities.json` | 只有加 `--asg` 才有 |
| `metadata.json` | 匯出時間、region、資料表、任務數、`MISSING` 數 |

注意：

- **每輪結束後、執行 `reset_data.sh` 之前先匯出**，reset 之後資料就沒了。
- `--submitted-csv` 的 `job_id` 不可重複或為空，否則會報錯。
- 殺 Worker 的 T0 不在這裡匯出，在 `infra/logs/failures.csv`。實驗一若要直接得到恢復延遲，改用 `collect_exp1.py`（輸出格式不同，會加上 `_summary.csv`）。

## submit_batch.py

```bash
python experiments/submit_batch.py --help
```

| 參數 | 必填 | 說明 |
|---|---|---|
| `--api-url` | ✓ | API 基底網址，不含 `/jobs`，例如 `http://<ALB-DNS>` |
| `--input` | ✓ | 任務清單 JSON（例如 `experiments/test_data/exp1_jobs.json`） |
| `--count` | | 送出幾個任務；超過清單長度時循環使用。預設 = 清單長度 |
| `--interval` | | 每次送件間隔秒數，預設 0 |
| `--output` | ✓ | 輸出 CSV；**已存在會拒絕覆寫**，避免蓋掉實驗資料 |
| `--errors` | | 失敗紀錄 CSV，預設 `<output>_errors.csv`（有失敗才建立） |
| `--timeout` | | 每個請求的 HTTP timeout 秒數，預設 15 |

輸出 CSV（只含成功建立的 Job）：

```csv
job_id,submit_time
1187e9c6-bfca-4c71-9d22-bbe5a4ee7e46,2026-12-18T07:23:21.005Z
```

`submit_time` 為送出 POST 前一刻的時間，ISO 8601、UTC、毫秒。

行為規則：

- 每個任務只送一次，**不會自動重送**。
- 失敗分兩類，寫入 `_errors.csv` 並印到 stderr，批次繼續：
  - `FAILED`：確定沒有建立 Job（連線失敗、HTTP 400 / 500 等非 202 回應）。
  - `UNKNOWN`：請求已送出但沒有收到可讀的回應（timeout、斷線、202 但缺 `job_id`），**後端可能已建立 Job**，請用 `collect.py --submitted-csv` 比對，不要直接重送。
- 只呼叫 `POST /jobs`，不碰 SQS / DynamoDB。
- 結束碼：全部成功 0，有任何失敗或不明 1。

### 實驗用指令（由組員 2、4 對正式環境執行）

```bash
# 實驗一：10 短 FEN + 10 長 PGN
python experiments/submit_batch.py --api-url http://<ALB-DNS> \
  --input experiments/test_data/exp1_jobs.json --interval 0.5 --output results/exp1_t30_run1.csv

# 實驗二：10 長 PGN
python experiments/submit_batch.py --api-url http://<ALB-DNS> \
  --input experiments/test_data/exp2_jobs.json --interval 0.5 --output results/exp2_A_S1_run1.csv

# 冒煙測試：確認 400
python experiments/submit_batch.py --api-url http://<ALB-DNS> \
  --input experiments/test_data/invalid_jobs.json --output results/invalid_check.csv
```

`--interval` 的實驗值屬於實驗設計，由組員 2、4 決定（上面的 0.5 只是範例）。

### 本機測試（不連 AWS）

```bash
.venv/bin/python tests/mock_api_server.py --port 8000 &
.venv/bin/python experiments/submit_batch.py --api-url http://127.0.0.1:8000 \
  --input experiments/test_data/mixed_jobs.json --count 20 --interval 0.5 --output /tmp/submissions.csv
# 注入錯誤：每第 4 個 POST 回 500、每第 7 個 POST 不回應（測 UNKNOWN）
.venv/bin/python tests/mock_api_server.py --port 8001 --error-every 4 --drop-every 7
```
