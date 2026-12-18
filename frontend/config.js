// 前端設定檔：交接時只需要看這個檔案。
//
// MOCK = false：正式模式，所有請求送到 Backend（POST /jobs、GET /jobs/{id}）。
// MOCK = true ：模擬模式，不發出任何網路請求，結果為假資料，畫面會標示「模擬資料」。
// 不改檔案也可以在網址加上 ?mock=1 暫時開啟模擬模式（?mock=0 強制關閉）。
export const MOCK = false;

// API 位址前綴。正式環境前後端同網域，保持空字串即可（請求會送到 /jobs）。
export const API_BASE = "";

// Job 狀態輪詢間隔（毫秒）。
export const POLL_INTERVAL_MS = 2000;

// 輪詢時連續失敗（網路錯誤或 HTTP 5xx）幾次後停止，改為顯示「重新查詢」按鈕。
export const MAX_POLL_FAILURES = 5;

// PGN 大小上限（UTF-8 位元組）。執行計畫 3.2：100 KB。
// 【待組員 2 確認】Backend 以 100 × 1024 或 100 × 1000 計算；前端先採 102400。
export const PGN_MAX_BYTES = 100 * 1024;
