# 組員 1 交接：基礎架構（infra/）

架構已完成，並在組員 1 的 Learner Lab 驗證過：端對端測試全部通過、單台 Worker 故障（S1）與 AZ 故障（S2）預演成功、任務零遺失。
目前 Worker 是**暫代版**（照共同規格 3.3–3.5 寫入資料表，用 sleep 代替 Stockfish：FEN 約 3 秒、PGN 約 40 秒），等組員 2 的 `install_worker.sh` 到了再打包正式 AMI。
完整的腳本參數說明在 `infra/README.md`；這份只列各組員會用到的部分。

## 1. 交付內容

| 路徑 | 內容 |
|---|---|
| `infra/templates/data.yaml` | S3、DynamoDB `jobs`、SQS `stockfish-jobs` + DLQ（長期保留） |
| `infra/templates/app.yaml` | VPC（雙 AZ）、Endpoint、ALB、Web EC2 ×2、Worker Launch Template + ASG（每次收工刪除） |
| `infra/scripts/` | 部署、收工、測試、實驗用腳本（見第 5、6 節） |
| `infra/placeholder/` | 暫代 Web 與 Worker（正式版上線後就不會用到） |
| `infra/README.md` | 完整說明（腳本參數、費用、疑難排解） |
| `docs/architecture_v2.png` / `.svg` | 修正後的架構圖（ASG 固定台數、CloudWatch Logs、LabRole） |

## 2. 每個人在自己的 Learner Lab 部署一份

每個人的 Learner Lab 是不同帳號，所以**各自部署**：權限不用共用，實驗一、二也不會互相干擾。名稱都一樣，只有帳號 ID、bucket 名稱、ALB 網址不同。

**第一次（約 10 分鐘）**
1. Learner Lab → Start Lab → 點 **AWS** 進 Console → 右上角區域選 **N. Virginia（us-east-1）**。
2. 開啟 **CloudShell**（上方工具列的 `>_`）。
3. 取得程式碼（repo 或 zip 擇一），然後部署：
   ```bash
   git clone <repo 網址> stockfish && cd stockfish
   # 或：Actions → Upload file 上傳 zip，再 unzip -o <檔名>.zip && cd <資料夾>
   chmod +x infra/scripts/*.sh          # 從 Windows push 的檔案會沒有執行權限
   ./infra/scripts/deploy.sh            # 5～8 分鐘
   ./infra/scripts/smoke_test.sh        # 看到 ALL PASSED 才算完成
   ```
4. `infra/resources.md` 會自動產生，裡面有你自己帳號的 ALB 網址、佇列網址、bucket 名稱。

**每次開工 / 收工**
```bash
./infra/scripts/deploy.sh            # 開工：重建，沿用上次的設定
./infra/scripts/teardown.sh          # 收工：一定要做，再到 Learner Lab 按 End Lab
```

`deploy.sh` 的設定（配置 A/B/C、Worker AMI、repo 網址、機型）記在 `infra/deploy.env`，teardown 之後再 deploy 會自動沿用。這個檔案每個帳號不同，已列在 `.gitignore`，不要 commit。

**費用**：每人額度 50 美元。全開每小時約 0.15 美元，跑 30 小時約 4.5 美元；**忘了 teardown 放一週約 25 美元**。
S3、DynamoDB、SQS 在 teardown 後會保留，實驗資料不會消失。
CloudFormation 裡名稱像 `c…t1w<帳號ID>` 的 stack 是 Learner Lab 自己的，**不要刪**。

## 3. 資源與設定

| 項目 | 名稱 / 值 |
|---|---|
| 區域 | us-east-1 |
| SQS | `stockfish-jobs`（Standard、visibility timeout 預設 60 秒、長輪詢 20 秒） |
| DLQ | `stockfish-jobs-dlq`（maxReceiveCount = 3，保留 14 天） |
| DynamoDB | `jobs`，主鍵 `job_id`（String），On-demand |
| S3 | `stockfish-pgn-g3-<帳號ID>` |
| Worker ASG | `stockfish-worker-asg`，min = max（配置 C 為 2 台，每個 AZ 1 台） |
| Worker 機型 | **t3.small**（unlimited 模式），整個實驗固定 |
| Web 機型 | t3.micro ×2，兩個 AZ 各一台，不在 ASG 裡 |
| IAM | 全部 EC2 用 `LabInstanceProfile`（LabRole）。Learner Lab 不能自建 Role，計畫 3.8 的權限拆分改為「正式環境的設計」 |
| Worker 設定檔 | `/etc/worker.env`：`QUEUE_URL`、`TABLE_NAME`、`BUCKET`、`AWS_REGION`（開機時由 Launch Template 寫入） |
| Web 設定檔 | `/etc/web.env`：內容同上 |

## 4. 給組員 2：正式 Worker 與 Web 的規格

### Worker（`worker/install_worker.sh`）

組員 1 用 `infra/scripts/build_worker_ami.sh` 打包：開一台**有網路的**暫時 EC2（Amazon Linux 2023 x86_64、root、工作目錄 = repo 根目錄），執行你的腳本，成功後做成 AMI。腳本要：

| # | 要求 |
|---|---|
| 1 | 安裝 Python 套件（boto3、python-chess）、Stockfish 執行檔、Worker 程式。正式 Worker 在 private subnet、**沒有網路**，開機時不能再下載任何東西 |
| 2 | 安裝並 enable `/etc/systemd/system/stockfish-worker.service`，內含 `EnvironmentFile=/etc/worker.env`（開機時 Launch Template 會寫入此檔再 restart 服務） |
| 3 | 開頭寫 `set -euo pipefail`，任何步驟失敗都回傳非 0。失敗時組員 1 會把 log 傳給你 |
| 4 | Amazon Linux 2023 套件庫沒有 Stockfish，請在腳本中下載官方 Linux x86-64 執行檔（或編譯） |

`infra/placeholder/worker.py` 已經照 3.3–3.5 實作並測過，可以直接參考：條件式寫入、`attempts`、`dup_rejected`、毒藥訊息不刪除、`WORKER#` 啟動紀錄。把 `time.sleep` 換成 Stockfish 分析、把 AWS CLI 換成 boto3 即可。

**建議補進規格 3.4**：Worker 寫入的條件除了 `status <> DONE`，再加 `attribute_exists(job_id)`。否則實驗清空資料表後，還在跑的任務完成時會把資料列重新建出來，汙染下一輪。

### Web（`web/install_web.sh`）

Web EC2 在 public subnet，有網路。部署時加 `--repo <git 網址>`，開機會 clone repo 並在 repo 根目錄執行 `bash web/install_web.sh`。腳本要：

| # | 要求 |
|---|---|
| 1 | 讀 `/etc/web.env`，在 **port 80** 提供服務，用 systemd 管理並設成開機啟動 |
| 2 | `GET /health` 回 200（ALB 每 10 秒檢查，連續 2 次失敗就把這台移出） |
| 3 | 提供組員 3 的前端：`GET /` 回 `frontend/index.html`，其他檔案用根路徑提供，`.js` 用 JavaScript MIME type（細節見 `frontend/README.md` 第 6 節） |
| 4 | 輸入驗證用 python-chess，PGN 要檢查 `game.errors`、FEN 建議加 `board.is_valid()`（組員 3 已提醒） |

**repo 必須是公開的**，開機時才能 clone。如果是私人 repo，請告訴組員 1，改成從 S3 抓程式碼。

### 實驗一（6 輪）的指令

在 CloudShell、repo 根目錄執行。實驗一用配置 C（預設）。

```bash
URL=$(aws cloudformation describe-stacks --stack-name stockfish-app \
  --query "Stacks[0].Outputs[?OutputKey=='AlbUrl'].OutputValue" --output text)

./infra/scripts/apply_config.sh C            # 確認兩台 Worker 各在一個 AZ
./infra/scripts/set_visibility.sh 30         # 或 120
./infra/scripts/reset_data.sh -y             # 清空佇列與資料表（約 1 分鐘）

python3 experiments/submit_batch.py --api-url $URL \
  --input experiments/test_data/exp1_jobs.json --interval 0.5 \
  --output results/exp1_t30_r1.csv &
./infra/scripts/kill_worker.sh --mode PGN --label exp1-t30-r1   # 等到有 PGN 在跑就終止那台 Worker
./infra/scripts/status.sh --wait 15          # 等全部完成（最多 15～20 分鐘）
# 匯出：組員 4 的 collect.py
```

- `--mode PGN` 一定要加：`exp1_jobs.json` 是 FEN、PGN 交錯，不加的話可能終止到只跑 3 秒的 FEN。
- T_kill 記錄在 `infra/logs/failures.csv`。
- **匯出資料之後**才能做下一輪的 `reset_data.sh`。

## 5. 給組員 3：串接測試

組員 2 的正式版上線後，一起照這個流程測一次：

```bash
./infra/scripts/deploy.sh --repo <repo 網址>           # Web 換成正式版（會自動重建 app stack，約 10 分鐘）
./infra/scripts/build_worker_ami.sh . --deploy         # 組員 1 打包正式 Worker AMI（在 repo 根目錄執行）
./infra/scripts/smoke_test.sh

python3 experiments/submit_batch.py --api-url $URL \
  --input experiments/test_data/demo_jobs.json --output results/integration_demo.csv
python3 experiments/submit_batch.py --api-url $URL \
  --input experiments/test_data/invalid_jobs.json --output results/integration_invalid.csv
# invalid 的 2 筆應該都是 FAILED（HTTP 400），這才是正確結果
```

repo 之後有新的 commit 要更新 Web 時：`./infra/scripts/deploy.sh --recreate-web`。

瀏覽器打開 `http://<ALB 網址>/`（**是 http**），頁首不應出現「模擬資料」。重新截取正式結果畫面給簡報用。

注意：**目前的暫代 Web 不提供前端頁面**，輸入檢查也比較寬鬆（`invalid_jobs.json` 會回 202），要等組員 2 的正式 Web。

## 6. 給組員 4：實驗二（18 輪）

### 每一輪的指令

```bash
./infra/scripts/apply_config.sh B            # A / B / C（切換約 3～5 分鐘；A↔B/C 會換掉所有 Worker）
./infra/scripts/set_visibility.sh 60         # 實驗二全程固定
./infra/scripts/reset_data.sh -y

python3 experiments/submit_batch.py --api-url $URL \
  --input experiments/test_data/exp2_jobs.json --interval 0.5 \
  --output results/exp2_B_S2_r1.csv &

./infra/scripts/kill_worker.sh --label exp2-B-S1-r1      # S1
./infra/scripts/az_fail.sh --label exp2-B-S2-r1          # S2（擇一）

./infra/scripts/status.sh --wait 15          # 20 分鐘內沒完成的記為「未恢復」
# 匯出 collect.py 與 ASG 活動紀錄：
aws autoscaling describe-scaling-activities --auto-scaling-group-name stockfish-worker-asg \
  --output json > results/exp2_B_S2_r1_asg.json
./infra/scripts/t0_from_cloudtrail.sh <被終止的 instance-id>   # 5～15 分鐘後才查得到

./infra/scripts/az_restore.sh                # 只有 S2 需要；等到印出 OK 且沒有 Terminating 再開始下一輪
```

### AZ 故障的模擬方式（Learner Lab 沒有 FIS，採用計畫 5.3.1 的替代做法）

`az_fail.sh` 在 T0 同時做兩件事：
1. **配置 B、C**：把受害 AZ 的 private subnet 從 ASG 移除。**配置 A**：ASG 只有一個 subnet、不能清空，所以改成暫停 ASG 的 Launch，意思相同（該 AZ 開不了機器），結果是「未恢復」。
2. 終止受害 AZ 內所有 Worker。

報告「限制」要寫：這是模擬；subnet 是在 T0 由實驗者移除，會略為低估真實的偵測時間；Interface Endpoint 本身沒有真的故障。

### 時間點的資料來源（計畫 5.5）

| 符號 | 來源 |
|---|---|
| T0 | `t0_from_cloudtrail.sh`：CloudTrail `TerminateInstances` 的 EventTime（本機時間另記在 `infra/logs/failures.csv`） |
| T_detect | ASG 活動紀錄中「Launching a new EC2 instance」的 StartTime |
| T_boot | 資料表 `job_id = WORKER#<新 instance-id>` 的 `started_at`（同一列還有 `az`） |
| T_retake | 該任務 `attempts` 最後一筆的 `started_at`（`receive_count` 會是 2 以上） |
| T_done | 該任務的 `finished_at` |

`collect.py` 讀 `jobs` 表時，`job_id` 開頭是 `WORKER#` 的列是 Worker 啟動紀錄，不是任務。

### 成本（計畫 5.6，每月 730 小時，只比較有差異的項目）

| 配置 | Worker EC2 | Interface Endpoint | 月成本（美元） |
|---|---|---|---|
| A | 1 × t3.small = 15.18 | 2 × 7.30 = 14.60 | 29.78 |
| B | 1 × t3.small = 15.18 | 4 × 7.30 = 29.20 | 44.38 |
| C | 2 × t3.small = 30.37 | 4 × 7.30 = 29.20 | 59.57 |

Interface Endpoint：每個 AZ 每小時 0.01 美元（官方價格）。t3.small 0.0208 美元／小時是 us-east-1 參考價，**請用 Pricing Calculator 當日價格確認**。
小機型時 Endpoint 費用和 Worker 差不多，所以 A → B 漲了近 50%，可以放進討論。

## 7. 執行計畫 v2 → v3 需要更新的地方

| 位置 | 改成 |
|---|---|
| 3.3、5.2、5.6 | 「CloudWatch」Interface Endpoint 改為 **CloudWatch Logs（`logs`）** |
| 3.4 | Worker 寫入條件加上 `attribute_exists(job_id)` |
| 3.7 | Web 不做 AMI，開機時 clone repo 執行 `install_web.sh`；Worker AMI 由 `build_worker_ami.sh` 打包 |
| 3.8 | Learner Lab 不能建 Role，實作全部用 LabRole；表格保留為「正式環境的設計」 |
| 5.2 機型 | Worker **t3.small**（unlimited）、Web t3.micro。Stockfish 固定分析時間，CPU 慢只影響深度，不影響任務時間 |
| 5.3.1 | 刪除 FIS、zonal shift（Learner Lab 不支援），直接採用替代做法；配置 A 用「暫停 Launch」 |
| 6（組員 1） | 「設定預算警示」改為「每日 teardown＋看 lab 面板額度」（Learner Lab 沒有 Budgets） |
| 6（組員 4） | 「驗證 FIS」刪除 |
| 8 | 「帳號權限不足」「實驗互相干擾」：改為每人各自部署，已解決 |

## 8. 待確認事項

| # | 項目 | 誰 | 目前作法 |
|---|---|---|---|
| 1 | repo 公開或私人 | 全員 | 預設公開（Web 開機時 clone）；私人的話組員 1 改成從 S3 抓 |
| 2 | 正式實驗在誰的帳號跑 | 全員 | AMI 只存在打包它的帳號。建議組員 2、4 各自用 `build_worker_ami.sh` 在自己帳號打包（約 20～30 分鐘），或約定共用組員 1 的帳號 |
| 3 | `install_worker.sh`、`install_web.sh` 交付時間 | 組員 2 | 拿到後組員 1 當天打包並回報 AMI ID |
| 4 | Worker 寫入條件加 `attribute_exists(job_id)` | 組員 2 | 暫代 Worker 已加 |
| 5 | 日誌是否送到 CloudWatch Logs | 組員 2（選做） | `logs` Endpoint 已建好，需要在 AMI 裝 CloudWatch agent；不裝的話簡報寫「日誌在各機器的 journald」 |
| 6 | Worker 機型 t3.small 定案 | 全員 | 正式實驗開始後不能再換 |
