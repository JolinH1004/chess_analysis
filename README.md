# chess_analysis：基於西洋棋引擎分析棋局（Stockfish × AWS）

給西洋棋初學者的網站：提交 FEN 或 PGN，系統以 Stockfish 非同步分析並顯示建議步。
雲端設計重點是**可靠性與高可用**（SQS、雙 AZ、固定台數的 Worker ASG），兩個實驗驗證任務可靠性與 AZ 配置的恢復時間／成本。

| 資料夾 | 內容 | 負責 |
|---|---|---|
| `infra/` | CloudFormation、部署與實驗操作腳本（見 `infra/HANDOFF.md`） | 組員 1 |
| `web/` | Web API（Flask）與 `install_web.sh` | 組員 2 |
| `worker/` | Worker（SQS → Stockfish → DynamoDB）與 `install_worker.sh` | 組員 2 |
| `frontend/` | 純 HTML/JS 前端，由 Web 一併提供（見 `frontend/README.md`） | 組員 3 |
| `experiments/` | `submit_batch.py`、測試資料；`collect.py`（組員 4） | 組員 3、4 |
| `tests/` | 前端測試、Mock API、驗證與本機端對端測試 | 組員 2、3 |
| `demo/`、`docs/` | 展示流程與截圖、架構圖 | 組員 3、1 |

## 重要：Web 開機時會 clone 這個 repo
`infra/scripts/deploy.sh --repo <網址>` 讓每台 Web EC2 開機時 `git clone` 本 repo 並執行 `bash web/install_web.sh`，
所以 repo 必須**公開**，且根目錄要有 `web/`、`frontend/`。**不要提交任何金鑰或 `infra/deploy.env`**。

## 本機測試（不需要 AWS）
```bash
pip install -r web/requirements.txt -r worker/requirements.txt -r tests/requirements-test.txt
pytest tests/test_validation.py
python tests/e2e_local.py <stockfish 路徑>      # moto 模擬 AWS + 真的 Web / Worker / Stockfish
python tests/measure_timing.py <stockfish 路徑> # 以規格參數量測 FEN / PGN 耗時
```

## 規格重點（組員 2 的決定）
- PGN 上限 102,400 bytes；含多盤棋回 400；FEN 模式帶 `side` 會被忽略。
- `score_cp` 為行棋方視角；有 `mate` 時只輸出 `mate`（正數＝行棋方將死對方）。
- Worker 寫入條件：`attribute_exists(job_id) AND status <> DONE`。
