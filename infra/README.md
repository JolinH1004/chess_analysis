# infra/：組員 1（架構）交付物

Stockfish × AWS 期末專案的基礎架構，全部用 CloudFormation 寫成。
**每個組員都在自己的 Learner Lab 帳號部署一份**：權限不用共用，實驗一、二也不會互相干擾。

```
infra/
├── templates/
│   ├── data.yaml        S3、DynamoDB（jobs）、SQS + DLQ。長期保留，閒置時幾乎不花錢
│   └── app.yaml         VPC（雙 AZ）、Endpoints、ALB、Web EC2 ×2、Worker Launch Template + ASG
├── placeholder/
│   ├── worker.py        暫代 Worker：完全照規格 3.3–3.5 寫入，只是用 sleep 代替 Stockfish
│   └── web.py           暫代 Web API：實作規格 3.2
├── scripts/             所有操作腳本（見第 4 節）
├── logs/                腳本產生的紀錄（failures.csv、amis.txt、AMI 打包 log）
└── resources.md         make_resources.sh 產生的資源清單（規格 3.1）
```

---

## 1. Learner Lab 限制與對應做法

來源：課程 Learner Lab 的 Readme（2025-06-24 版）。

| 限制 | 做法 |
|---|---|
| 只能用 us-east-1 / us-west-2 | 全部用 us-east-1 |
| EC2 只能用 nano～large、On-Demand；同時最多 9 台、32 vCPU；**同時 20 台以上會直接停用帳號** | 最多約 5 台（Web 2、Worker 2、打包 AMI 的暫時機 1）。Worker 預設 t3.small、Web 用 t3.micro |
| 不能建 IAM Role | 所有 EC2 掛 `LabInstanceProfile`（LabRole）。規格 3.8 的權限拆分改寫成「正式環境的設計」放進簡報 |
| 沒有 FIS、zonal shift、AWS Budgets | AZ 故障一律用 5.3.1 的替代做法（`az_fail.sh`）；費用看 lab 面板 |
| lab 面板的預算 8～12 小時才更新；超過預算帳號停用、資料全失 | **每次 session 結束都要跑 `teardown.sh`** |
| Session 結束時 EC2 會被停止，下次開 lab 時自動啟動 | 刪掉 app stack，就不會有機器被自動叫醒 |

---

## 2. 第一次部署（約 10 分鐘）

1. 在 Learner Lab 按 **Start Lab**，燈號變綠後點 **AWS** 進入 Console，右上角區域確認是 **N. Virginia (us-east-1)**。
2. 開啟 **CloudShell**（Console 上方工具列的終端機圖示）。
3. CloudShell 右上 **Actions → Upload file**，上傳 `stockfish-infra.zip`，再執行：
   ```bash
   unzip -o stockfish-infra.zip && cd stockfish-infra
   chmod +x infra/scripts/*.sh
   ./infra/scripts/deploy.sh          # 預設配置 C、暫代 Worker、暫代 Web
   ./infra/scripts/smoke_test.sh      # 健康檢查、400/404、FEN 與 PGN 各跑到 DONE
   ```
   以後放進 GitHub repo 的話，改成 `git clone` 即可。
4. 看到 `ALL PASSED` 就代表整條路徑都通了：ALB → Web → S3 / DynamoDB / SQS（經 Endpoint）→ private subnet 的 Worker → DynamoDB。
5. 把 `infra/resources.md` 推到 repo 給大家看。每個人帳號不同，所以 ALB 網址和 bucket 名稱會不一樣，但其他名稱都相同。

> CloudShell 的家目錄（1 GB）會保留，下次 session 不用重新上傳。

## 3. 每次 session 的流程

```bash
./infra/scripts/deploy.sh        # 開工：重建 app stack（5～8 分鐘），沿用上次的參數
# ……做事……
./infra/scripts/teardown.sh      # 收工：刪除 app stack（ALB、Endpoint、EC2 都在裡面）
```

- `data` stack（S3、DynamoDB、SQS）會保留，實驗資料不會因為 teardown 消失。
- 專案結束、資料都匯出之後，才執行 `teardown.sh --all`，連資料和 AMI 一起刪除。

---

## 4. 腳本一覽

| 腳本 | 用途 | 主要使用者 |
|---|---|---|
| `deploy.sh [A\|B\|C] [--worker-ami ami-…] [--placeholder-worker] [--repo URL] [--recreate-web] [--worker-type …] [--ssm-endpoints true]` | 部署或更新整個環境；設定記在 `infra/deploy.env`，teardown 後沿用 | 全員 |
| `teardown.sh [--all]` | 收工 / 專案結束 | 全員 |
| `smoke_test.sh [--fen-only]` | 端對端檢查 | 全員 |
| `make_resources.sh` | 重新產生 `resources.md` | 組員 1 |
| `build_worker_ami.sh <repo 根目錄> [--deploy]` | 用組員 2 的 `install_worker.sh` 打包 Worker AMI | 組員 1 |
| `apply_config.sh [A\|B\|C]` | 切換實驗二的配置，並列出各 Worker 所在 AZ | 組員 4 |
| `set_visibility.sh <秒>` | 改佇列預設 visibility timeout（實驗一用 30 / 120） | 組員 2 |
| `reset_data.sh [--dlq] [-y]` | 清空佇列和 `jobs` 資料表（**先匯出資料！**）；`-y` 不詢問 | 組員 2、4 |
| `status.sh [--wait 15]` | 各狀態任務數、佇列與 DLQ 深度、Worker；`--wait` 等到這一輪全部結束（最多 20 分鐘） | 組員 2、4 |
| `kill_worker.sh [i-…] [--label …] [--mode PGN]` | S1：等到有 RUNNING 任務，終止正在處理它的 Worker；`--mode PGN` 只挑 PGN 任務（實驗一必用） | 組員 2、4 |
| `az_fail.sh [AZ] [--label …] [--mode PGN]` / `az_restore.sh` | S2：模擬 AZ 故障 / 還原 | 組員 4 |
| `t0_from_cloudtrail.sh <instance-id>` | 查 AWS 端的終止時間（T0）與 ASG 活動時間（T_detect） | 組員 4 |
| `alb_failover_test.sh [A\|B]` | 選做 5.8：Web 層 ALB 切換 | 組員 4 |

`kill_worker.sh` 與 `az_fail.sh` 每執行一次，就會在 `infra/logs/failures.csv` 追加一行（label、情境、配置、本機 T0、受害 AZ、instance、job_id）。

### `az_fail.sh` 怎麼模擬 AZ 故障（照 5.3.1 的替代做法）

在 T0 一次完成以下兩件事：
1. **配置 B / C**：把受害 AZ 的 private subnet 從 ASG 移除，ASG 只能在另一個 AZ 補機器。
   **配置 A**：ASG 只有一個 subnet，而 subnet 清單不能是空的，所以改成暫停 ASG 的 `Launch` 程序。意思相同：這個 AZ 再也開不了機器，結果就是「未恢復」。
2. 終止受害 AZ 內所有 Worker。

做完一輪一定要執行 `az_restore.sh`。配置 C 還原後，ASG 會自動把兩台重新分散到兩個 AZ；等到腳本印出 `OK: one worker in each AZ` 再開始下一輪。

**報告「限制」一節要寫進去**：這是模擬，不是真實的 AZ 故障。subnet 是在 T0 由實驗者移除的，所以會略為低估真實的偵測時間。Interface Endpoint 本身也沒有真的故障。

---

## 5. 給組員 2 的交接規格

### Worker AMI（`worker/install_worker.sh`）

`build_worker_ami.sh` 會用一台**有網路的**暫時 EC2（Amazon Linux 2023 x86_64、root、工作目錄是 repo 根目錄）執行你的腳本，所以腳本要：

1. 安裝 Python 套件、Stockfish、Worker 程式。**正式的 Worker 在 private subnet、沒有網路，開機時不能再下載任何東西。**
2. 安裝並 enable `/etc/systemd/system/stockfish-worker.service`，裡面要有 `EnvironmentFile=/etc/worker.env`。
   開機時 Launch Template 會寫入 `/etc/worker.env`（`QUEUE_URL`、`TABLE_NAME`、`BUCKET`、`AWS_REGION`），然後 `systemctl restart stockfish-worker`。
3. 任何步驟失敗都要回傳非 0（腳本開頭寫 `set -euo pipefail`）。失敗時 log 會存到 `infra/logs/ami-build-*.log`，我再轉給你。

Worker 程式本身可以直接參考 `placeholder/worker.py`：條件式寫入、`attempts`、`dup_rejected`、毒藥訊息不刪除、`WORKER#` 啟動紀錄都已經在本機用模擬的 AWS 測過。只要把 `time.sleep` 換成 Stockfish 分析，再把 AWS CLI 呼叫換成 boto3 即可。

**建議補進規格 3.4**：Worker 的條件除了 `status <> DONE`，再加上 `attribute_exists(job_id)`。否則 `reset_data.sh` 清表之後，還在跑的任務完成時會用 UpdateItem 把資料列重新建出來，汙染下一輪的資料。

### Web（`web/install_web.sh`）

Web EC2 在 public subnet，有網路。部署時加上 `--repo <公開 git 網址>`，開機時會 clone repo 並執行 `bash web/install_web.sh`。你的腳本要：

- 讀取 `/etc/web.env`（內容與 worker.env 相同），在 **port 80** 提供服務，並回應 `GET /health`。
- 用 systemd 管理服務，設成開機自動啟動。

repo 如果是 private，跟我說，我改成和 Worker 一樣從 S3 抓程式碼。

---

## 6. 給組員 3、4

- **組員 3**：`submit_batch.py` 的 API 網址填 `resources.md` 裡的 `AlbUrl`。現在的暫代 Web 已經會照 3.2 回 202 / 400 / 404，可以先串接。
- **組員 4**：暫代 Worker 的 FEN 約 3 秒、PGN 約 40 秒，和真實的 Stockfish 時間相同，所以**現在就可以預演實驗二全部 18 輪的流程**，正式 AMI 到了再跑正式數據。`collect.py` 讀的欄位跟正式版完全一樣。

---

## 7. 費用

### Lab 額度（每人 50 美元）

Worker 用 **t3.small**。Stockfish 是「固定分析時間」（FEN 3 秒、PGN 每步 1 秒），CPU 慢只會算得比較淺，**每個任務花的時間不變**，所以不影響實驗一、二的時間量測。t3 設成 unlimited 模式：T3 開機時沒有 CPU 額度，standard 模式下 ASG 補上的新 Worker 會一開機就被降速，拉長實驗二的 T_boot。unlimited 只在 CPU 長時間超過基準時才額外收費，以本專案的負載只有幾美分。**整個實驗固定用同一種機型，並在報告中註明。**

配置 C 全部開著時：

| 項目 | 數量 | 每小時（美元） |
|---|---|---|
| Worker t3.small | 2 | 0.042 |
| Web t3.micro | 2 | 0.021 |
| ALB（不含 LCU） | 1 | 0.023 |
| Interface Endpoint（SQS、Logs × 2 AZ） | 4 | 0.040 |
| 公有 IPv4（Web 2 + ALB 2） | 4 | 0.020 |
| **合計** | | **約 0.15** |

開 30 小時約 4.5 美元。真正的風險是**忘了 teardown**：放一週約 25 美元，等於額度的一半。

### 實驗二的月成本比較（5.6，每月 730 小時，只比較有差異的項目）

| 配置 | Worker EC2 | Interface Endpoint | 月成本 |
|---|---|---|---|
| A | 1 × t3.small = 15.18 | 2 × 7.30 = 14.60 | **29.78** |
| B | 1 × t3.small = 15.18 | 4 × 7.30 = 29.20 | **44.38** |
| C | 2 × t3.small = 30.37 | 4 × 7.30 = 29.20 | **59.57** |

觀察：用小機型時，Interface Endpoint 的費用和 Worker 差不多，所以 A → B（只多了跨 AZ 的 Endpoint）漲了將近 50%。這可以放進實驗二的成本討論。

Interface Endpoint 是每個 AZ 每小時 0.01 美元（AWS PrivateLink 官方價格頁）。t3.small 的 0.0208 美元／小時是 us-east-1 Linux On-Demand 的參考價，**組員 4 要用 Pricing Calculator 當日價格確認後再放進報告**。資料處理費（每 GB 0.01 美元）在本專案的流量下趨近於 0。

---

## 8. 疑難排解

| 症狀 | 檢查 |
|---|---|
| `deploy.sh` 卡在 ASG 不 ready | EC2 Console → 該 Worker → Actions → Monitor → **Get system log**，看 `stockfish-bootstrap` 的輸出 |
| Web target unhealthy | Web EC2 → **Connect → Session Manager**，執行 `sudo tail -50 /var/log/stockfish-bootstrap.log` 和 `sudo journalctl -u stockfish-web -n 50` |
| 想進 private 的 Worker 看 log | `./infra/scripts/deploy.sh --ssm-endpoints true`，之後就能用 Session Manager 連進去，再執行 `journalctl -u stockfish-worker -f`。**做實驗二之前要改回 `false`**，否則成本比較會多出這些 Endpoint |
| 配置 C 兩台都在同一個 AZ | 執行 `./infra/scripts/apply_config.sh`，等 ASG 的 AZ rebalance 完成 |
| 想換 Worker 機型 | `./infra/scripts/deploy.sh --worker-type t3.medium`（要在正式實驗開始前決定，之後不要再換） |

---

## 9. 計畫文件 v2 → v3 建議修改

| 位置 | 改成 |
|---|---|
| 3.3、5.2、5.6 | 「CloudWatch」Interface Endpoint 改為 **CloudWatch Logs（`logs`）** |
| 3.4 | Worker 條件加上 `attribute_exists(job_id)`（理由見第 5 節） |
| 3.7 | Web 不另外做 AMI：開機時 clone repo，執行 `install_web.sh`。Worker AMI 用 `build_worker_ami.sh` 打包 |
| 3.8 | 註明 Learner Lab 不能建 Role，實作上全部用 LabRole；表格保留，作為「正式環境的設計」 |
| 5.3.1 | 刪掉 FIS 與 zonal shift，直接採用替代做法。配置 A 用「暫停 Launch」 |
| 6（組員 1） | 「設定預算警示」改為「每日 teardown，並看 lab 面板的額度」 |
| 8 | 「帳號權限不足」與「實驗互相干擾」：改成每人各自部署，已解決 |
