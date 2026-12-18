# 測試資料清單（組員 3，對應執行計畫 3.9）

所有資料由 `experiments/build_test_data.py` 產生（固定種子，可重現），並由
`experiments/validate_test_data.py` 以 python-chess 驗證。

```bash
.venv/bin/python experiments/build_test_data.py      # 重新產生（結果相同）
.venv/bin/python experiments/validate_test_data.py   # 驗證，全部通過結束碼為 0
```

## 1. 短任務：10 個 FEN（`fen_short.json`）

每個 FEN 都通過 `chess.Board(fen).is_valid()`，行棋方有合法走法，且沒有使用初始局面。
依執行計畫 3.6，每個預計分析約 3 秒（`Limit(time=3.0)`，**尚未實測**）。

| id | 階段 | 行棋方 | 說明 |
|---|---|---|---|
| fen01 | opening | 黑 | Ruy Lopez，3.Bb5 之後 |
| fen02 | opening | 白 | Sicilian Najdorf，5...a6 之後 |
| fen03 | opening | 白 | Queen's Gambit Declined，3...Nf6 之後 |
| fen04 | opening | 白 | Italian Game，3...Bc5 之後 |
| fen05 | middlegame | 白 | QGD 型中局，雙方已入堡 |
| fen06 | middlegame | 白 | Sicilian 型中局 |
| fen07 | middlegame | 黑 | 封閉型中局 |
| fen08 | endgame | 白 | Lucena 型城堡殘局 |
| fen09 | endgame | 白 | 王兵對王 |
| fen10 | endgame | 白 | 底線一步將死（Rd8#），可用來確認 `mate` 評分 |

## 2. 長任務：5 盤 PGN（`pgn/long_game_01.pgn` ～ `long_game_05.pgn`）

- **這些是測試資料，不是真實對局**：以 python-chess 從初始局面依固定亂數種子下「合法隨機走法」
  （35% 機率偏好吃子或將軍），直到對局自然結束。PGN 標頭的 `Site`、`Annotator` 也標明了這點。
- 每盤都完整、可解析、無解析錯誤，每一步都合法，結果標頭與終局一致。
- **白方與黑方各自都有 ≥ 40 步**（不是只有 40 ply），所以 `side=white` 或 `side=black` 都能分析滿
  Worker 上限的 40 步，預計約 40 秒（每步 `Limit(time=1.0)`，**尚未實測**），符合實驗一「長任務 > 30 秒」。

| 檔案 | ply | 白方步數 | 黑方步數 | 結果 | 大小 |
|---|---|---|---|---|---|
| long_game_01.pgn | 199 | 100 | 99 | 1/2-1/2 | 1.5 KB |
| long_game_02.pgn | 223 | 112 | 111 | 1/2-1/2 | 1.6 KB |
| long_game_03.pgn | 134 | 67 | 67 | 1/2-1/2 | 1.1 KB |
| long_game_04.pgn | 375 | 188 | 187 | 1/2-1/2 | 2.6 KB |
| long_game_05.pgn | 217 | 109 | 108 | 1/2-1/2 | 1.6 KB |

5 盤 × 白黑兩方 = **10 個長任務**。

## 3. 錯誤輸入（`invalid/`）

| 檔案 | 內容 | 預期 |
|---|---|---|
| `invalid/invalid_fen.txt` | 第 1 橫列只有 7 格：`.../RNBQKBN w KQkq - 0 1` | `chess.Board()` 拋 ValueError → Backend 回 **400** |
| `invalid/invalid_game.pgn` | 第一步 `1. e5`（白方非法走法） | python-chess `read_game()` **不會拋例外**，但 `game.errors` 非空且沒有合法主線 → Backend 應回 **400** |

> 注意：python-chess 解析 PGN 時遇到非法走法只會記錄在 `game.errors`，不會丟例外。
> 若 Backend 只檢查 `read_game()` 是否為 `None`，這個檔案會被接受。請組員 2 確認驗證邏輯有檢查 `game.errors`。

## 4. 批次送件清單（給 `submit_batch.py`）

| 檔案 | 內容 | 用途 |
|---|---|---|
| `exp1_jobs.json` | 10 FEN + 10 PGN，交錯排列 | 實驗一（20 個任務） |
| `mixed_jobs.json` | 與 `exp1_jobs.json` 相同 | README 範例 |
| `exp2_jobs.json` | 10 PGN（5 盤 × 白/黑） | 實驗二（10 個長任務） |
| `invalid_jobs.json` | 非法 FEN + 非法 PGN | 驗證 Backend 回 400 |
| `demo_jobs.json` | fen01、fen10、long_game_01 白方 | 串接冒煙測試 / 展示 |

格式：

```json
[
  {"id": "fen01", "mode": "FEN", "input": "<fen>"},
  {"id": "long_game_01_white", "mode": "PGN", "file": "pgn/long_game_01.pgn", "side": "white"}
]
```

`file` 是相對於該 JSON 檔的路徑；`id` 只是標籤，不會送到 API。FEN 任務不帶 `side`。
