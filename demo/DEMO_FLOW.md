# 簡報 / 影片展示流程（組員 3）

截圖位於 `demo/screenshots/`，由 `tests/test_frontend.py` 自動產生（1440×960，2× 解析度）。
**目前所有截圖的分析結果都是模擬資料**（Mock Mode 或本機 Mock API），不是 Stockfish 實際分析；
畫面上已標示「模擬資料」。正式 Backend 串接後，請重新截取正式結果畫面再放入期末簡報。

| 截圖 | 內容 |
|---|---|
| `01_fen_board_start.png` | 首頁：棋盤、FEN、行棋方、入堡權 |
| `02_fen_job_pending.png` | 提交後顯示 Job ID 與 PENDING |
| `03_fen_job_running.png` | RUNNING 分析中 |
| `04_fen_result_mock.png` | FEN 結果：3 個建議走法、評分、PV |
| `05_fen_result_mate_mock.png` | mate 評分顯示（#1、#-3） |
| `06_job_failed_mock.png` | FAILED 與錯誤原因 |
| `07_http400_mock.png` | 非法輸入（HTTP 400）提示 |
| `08_pgn_input.png` | PGN 上傳與選擇分析方 |
| `09_pgn_result_mock.png` | PGN 逐步分析表格 |
| `10_real_api_mode_local_mock_server.png` | 正式 API 模式對本機 Mock API 的結果（mate in 1） |

## 建議展示流程（約 2～3 分鐘）

1. **介紹畫面**：左側棋盤是主要操作區，右側是提交與任務狀態。
2. **擺局面**：按「清空棋盤」，從棋子盒擺出白王 g1、白車 d1、白兵 f2 g2 h2，黑王 g8、黑兵 f7 g7 h7；
   右側 FEN 即時更新。或直接貼上 `6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1` 按「載入棋盤」。
3. **行棋方**：切換白方 / 黑方，指出 FEN 第二欄 `w` / `b` 同步變化。
4. **提交**：按「開始分析」→ 取得 Job ID → 狀態 PENDING → RUNNING → DONE（每 2 秒查詢一次）。
   說明這是**非同步批次處理**：Web 只負責收件與查詢，分析由 SQS 後面的 Worker 完成。
5. **看結果**：Rd8# 顯示為 `#1`（一步將死），其餘走法顯示兵單位評分與後續變化。
6. **PGN 模式**：切換「棋譜 PGN」→ 選擇 `experiments/test_data/pgn/long_game_01.pgn` → 選白方 → 分析，
   展示逐步表格（實際走法 vs 最佳走法）。PGN 任務約 40 秒，可用來說明實驗一的長任務設計。
7. **錯誤處理**（可選）：貼上非法 FEN（`experiments/test_data/invalid/invalid_fen.txt`）→ 顯示錯誤。

## 對應雲端架構的說明重點

- 前端與 API 同網域，由 ALB 後面的兩台 Web EC2 提供（任一台故障，ALB 切換到另一台，頁面仍可使用）。
- 提交後立即取得 Job ID（HTTP 202），不必等待分析；即使 Worker 當機，任務仍在 SQS 中，前端持續輪詢直到完成。
- 前端不直接存取 SQS / DynamoDB / S3，所有操作都透過 `POST /jobs` 與 `GET /jobs/{id}`。

## 現場展示前檢查

- 正式環境：開啟 `http://<ALB-DNS>/`，頁首**不應**出現「模擬資料」標籤。
- 若後端尚未就緒：開啟 `?mock=1`，並在口頭與畫面上說明為模擬資料。
