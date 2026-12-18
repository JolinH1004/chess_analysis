# 前端（組員 3）：棋研室 · Stockfish 雲端棋局分析

給西洋棋初學者使用的棋局分析網頁：擺棋局或輸入 FEN、貼上或上傳 PGN，提交分析任務後自動追蹤狀態並顯示 Stockfish 結果。
API 依執行計畫 3.2、結果格式依 3.6，前端**沒有**更改任何共同規格。

## 1. 技術與套件

| 項目 | 選擇 |
|---|---|
| 技術 | 純 HTML + CSS + JavaScript（ES Modules），**無建置步驟、無框架、無外部套件、無 CDN** |
| 棋盤 | 自製的輕量棋盤編輯器（`app.js` + `fen.js`），只負責擺子與 FEN，不檢查走法規則；合法性由 Backend 的 python-chess 判斷 |
| 棋子 | Unicode 西洋棋符號（不需圖檔） |
| 瀏覽器 | 近期版本的 Chrome / Edge / Safari / Firefox（需支援 ES Modules 與 top-level await） |

選擇理由：Web EC2 只需提供靜態檔即可，無 npm / CDN 相依，不會因外部網路或版本變動而失效，最容易交接。

## 2. 檔案

| 檔案 | 用途 |
|---|---|
| `index.html` | 頁面結構 |
| `style.css` | 樣式 |
| `config.js` | **唯一需要調整的設定**：`MOCK`、`API_BASE`、輪詢間隔、PGN 上限 |
| `app.js` | 主程式：棋盤操作、FEN/PGN 提交、輪詢、錯誤處理 |
| `fen.js` | FEN 解析 / 產生 / 入堡權同步 / 基本檢查（純函式） |
| `api.js` | 正式 API 用戶端（`POST /jobs`、`GET /jobs/{id}`） |
| `mock.js` | Mock API（只有 Mock Mode 才會載入） |
| `render.js` | 解析 `result`（JSON 字串或物件皆可）並畫出結果表格 |

## 3. 本機啟動

任何靜態伺服器都可以（ES Modules 不能用 `file://` 直接開啟）：

```bash
cd "AWS-final project"
python3 -m http.server 8080 --directory frontend
# 瀏覽器開啟 http://127.0.0.1:8080/?mock=1   ← Mock Mode
```

或使用本機 Mock HTTP API（同時提供前端與假的 `/jobs`，可測試「正式 API 模式」的程式路徑）：

```bash
.venv/bin/python tests/mock_api_server.py --port 8000
# 開啟 http://127.0.0.1:8000/          ← 正式模式，打本機 Mock API（不是正式 Backend）
# 開啟 http://127.0.0.1:8000/?mock=1   ← Mock Mode
```

## 4. Mock Mode 與正式模式切換

| 方式 | 說明 |
|---|---|
| `config.js` 的 `export const MOCK = false;` | **交付預設值為 `false`（正式模式）**，避免正式環境誤用假資料 |
| 改成 `MOCK = true` | 整個網站固定為 Mock Mode |
| 網址加 `?mock=1` / `?mock=0` | 不改檔案，暫時開啟 / 關閉 Mock Mode（覆蓋 `config.js`） |

Mock Mode 的特性：

- 不發出任何網路請求；`mock.js` 只有在 Mock Mode 才會被動態載入，正式模式不會載入任何假資料。
- 頁首顯示黃色「模擬資料 MOCK MODE」標籤與提示橫幅，結果區另有「模擬資料」標籤與警示文字。
- 右上角「模擬情境」可切換：正常完成、含 mate 評分、FAILED、HTTP 400、HTTP 404、HTTP 500、網路連線失敗。
- 狀態依時間推進：PENDING（約 2.5 秒）→ RUNNING（約 4.5 秒）→ DONE / FAILED。

## 5. 功能說明

**FEN 局面分析**
- 點選棋子再點目的格移動，或直接拖曳；拖出棋盤外即移除。
- 下方棋子盒選擇棋子後點格子擺放（再點一次同一格同一子可移除）；「移除」工具或右鍵刪除棋子。
- 清空棋盤、重設開局、翻轉棋盤。
- 輸入 FEN 後按「載入棋盤」（或 Enter）；棋盤任何變動都會即時產生 FEN。
- 「輪到哪方行棋」直接寫入 FEN 第二欄（`w` / `b`）；API 不另傳 `side`。
- 入堡權：國王或城堡離開原位時自動移除對應權利；也可手動勾選。擺子或換邊時清除吃過路兵欄位（避免產生不一致的 FEN）；半回合數與回合數保留。
- 送出前只擋 Stockfish 一定無法分析的明顯錯誤（FEN 格式、國王數量、兵在第 1/8 橫列），其餘由 Backend 驗證並回 400。

**PGN 棋譜分析**
- 貼上文字或選擇 `.pgn` 檔；即時顯示大小，超過 100 KB 不送出。
- 選擇分析白方或黑方（`side`）。前端不檢查 PGN 合法性，由 Backend 判斷。

**任務狀態**
- 提交成功顯示 Job ID、建立 / 完成時間，每 2 秒輪詢 `GET /jobs/{id}`；收到 DONE 或 FAILED 即停止。
- 同一時間只有一個輪詢 timer；提交中與追蹤中「開始分析」按鈕會停用，連點不會重複建立 Job。
- 「停止追蹤」可中止輪詢（Job 仍在後端執行），「重新查詢」可恢復。
- 錯誤處理：HTTP 400（顯示 Backend 的 `error`）、404、5xx、網路失敗；輪詢時網路錯誤或 5xx 會自動重試，連續 5 次後停止並顯示「重新查詢」。FAILED 時顯示 Backend 的 `error` 訊息。

**結果顯示**
- FEN：Rank、SAN、UCI、評分、後續變化 PV（最多 3 筆）。
- PGN：Ply、回合、實際走法、最佳走法、評分；與最佳走法相同的步數以 ✓ 標示並統計。
- 評分：`score_cp` 顯示為兵單位（`+0.30`），以行棋方角度；`mate` 顯示為 `#3` / `#-3`，不會被當成 centipawn。

## 6. 給組員 2：如何提供前端

Web 程式需要：

1. `GET /` 回傳 `frontend/index.html`。
2. 同一目錄的其他檔案以根路徑提供：`/style.css`、`/config.js`、`/app.js`、`/fen.js`、`/api.js`、`/mock.js`、`/render.js`。
3. `.js` 必須以 JavaScript MIME type（`text/javascript` 或 `application/javascript`）回傳，否則瀏覽器不會執行 ES Module。
4. 確認 `config.js` 為 `MOCK = false`、`API_BASE = ""`（同網域）。

Flask 範例（僅供參考，實作由組員 2 決定）：

```python
from flask import Flask, send_from_directory
app = Flask(__name__, static_folder="../frontend", static_url_path="")

@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")
```

FastAPI：`app.mount("/", StaticFiles(directory="frontend", html=True))`（須在 API 路由之後掛載，避免蓋掉 `/jobs`、`/health`）。

## 7. 尚待組員 2 確認的 API 細節

| # | 項目 | 前端目前作法 |
|---|---|---|
| 1 | `GET /jobs/{id}` 的 `result` 是 JSON 字串（DynamoDB String）還是已解析的物件 | 兩者都支援 |
| 2 | 100 KB 是 102,400 還是 100,000 bytes（UTF-8） | 前端用 102,400；若 Backend 較嚴格，會顯示 Backend 回的 400 |
| 3 | PGN 結果的 `ply` 是整盤棋的 ply 編號（白第 1 步 = 1、黑第 1 步 = 2） | 依此計算「回合」欄位（`1.`、`1...`） |
| 4 | `mate` 的正負號：正數 = 行棋方將死對手、負數 = 行棋方被將死；有 `mate` 時是否省略 `score_cp` | 依此顯示；優先使用 `mate` |
| 5 | `move` / `played` / `best` / `pv` 為 UCI，`san` 只出現在 FEN 結果 | 依此顯示 |
| 6 | 400 / 404 / 500 的 body 是否都是 `{"error": "..."}` | 有就顯示 `error`，沒有就顯示原文或狀態碼 |
| 7 | PGN 驗證是否檢查 `game.errors`（python-chess 遇非法走法不會丟例外） | 見 `experiments/test_data/README.md` |
| 8 | PGN 含多盤棋時的處理方式（只取第一盤或回 400） | 前端不處理，依 Backend |

## 8. 測試

```bash
.venv/bin/python tests/test_frontend.py     # Playwright + Chromium，63 項檢查，並更新 demo/screenshots/
```

詳見專案根目錄的 `demo/DEMO_FLOW.md`（展示流程）與 `experiments/README.md`（測試資料與批次送件）。
