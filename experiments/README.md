# experiments/（組員 3 負責部分）

| 檔案 | 用途 |
|---|---|
| `submit_batch.py` | 批次送件腳本（給組員 2、4 執行實驗用） |
| `build_test_data.py` | 產生測試資料（固定種子，可重現） |
| `validate_test_data.py` | 用 python-chess 驗證測試資料 |
| `test_data/` | 測試資料，說明見 `test_data/README.md` |

`collect.py` 由組員 4 負責，不在此實作。

## 環境

```bash
python3 -m venv .venv                      # 已存在可略過
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m playwright install chromium   # 只有跑前端瀏覽器測試才需要
```

`submit_batch.py` **只用 Python 標準函式庫**，在任何有 Python 3.8+ 的機器（含 EC2 / CloudShell）都能直接執行。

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
  - `UNKNOWN`：請求已送出但沒有收到可讀的回應（timeout、斷線、202 但缺 `job_id`），**後端可能已建立 Job**，請用 `collect.py` 比對，不要直接重送。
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
