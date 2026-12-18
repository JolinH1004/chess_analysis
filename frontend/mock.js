// 模擬 API：完全在瀏覽器內執行，不發出任何網路請求。
// 只在 Mock Mode 載入；正式模式不會用到這個檔案的任何資料。
// 所有結果都是固定的假資料，不是 Stockfish 分析結果。

import { ApiError } from "./api.js";

export const SCENARIOS = {
  normal: "正常完成 DONE",
  mate: "完成（含將死評分 mate）",
  failed: "任務失敗 FAILED",
  http400: "提交錯誤 HTTP 400",
  http404: "查詢錯誤 HTTP 404",
  http500: "伺服器錯誤 HTTP 500",
  offline: "網路連線失敗",
};

// 狀態推進時間（毫秒）：PENDING → RUNNING → DONE/FAILED
const PENDING_MS = 2500;
const RUNNING_MS = 4500;

const FEN_RESULT = {
  best_moves: [
    { rank: 1, move: "e2e4", san: "e4", score_cp: 32, pv: ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5"] },
    { rank: 2, move: "d2d4", san: "d4", score_cp: 27, pv: ["d2d4", "g8f6", "c2c4", "e7e6"] },
    { rank: 3, move: "g1f3", san: "Nf3", score_cp: -15, pv: ["g1f3", "d7d5", "d2d4"] },
  ],
};

const FEN_MATE_RESULT = {
  best_moves: [
    { rank: 1, move: "d1d8", san: "Rd8#", mate: 1, pv: ["d1d8"] },
    { rank: 2, move: "d1d7", san: "Rd7", score_cp: 450, pv: ["d1d7", "g8f8", "d7a7"] },
    { rank: 3, move: "g1f1", san: "Kf1", mate: -3, pv: ["g1f1", "a2a1", "f1e2"] },
  ],
};

function pgnResult(side, withMate) {
  const white = side === "white";
  const rows = [
    ["e2e4", "e2e4", 31], ["g1f3", "g1f3", 28], ["f1c4", "f1b5", 12],
    ["d2d3", "c2c3", 5], ["e1g1", "e1g1", 8], ["c1g5", "h2h3", -22],
    ["b1d2", "b1d2", -30], ["d1e2", "g5h4", -64],
  ];
  const blackRows = [
    ["e7e5", "e7e5", -29], ["b8c6", "b8c6", -24], ["f8c5", "g8f6", -40],
    ["g8f6", "g8f6", -18], ["d7d6", "d7d6", -12], ["h7h6", "c8g4", -55],
    ["e8g8", "e8g8", -20], ["c8e6", "c6d4", 15],
  ];
  const moves = (white ? rows : blackRows).map(([played, best, cp], i) => ({
    ply: white ? i * 2 + 1 : i * 2 + 2,
    played,
    best,
    score_cp: cp,
  }));
  if (withMate) {
    const last = moves[moves.length - 1];
    delete last.score_cp;
    last.mate = 4;
    moves.push({ ply: last.ply + 2, played: "a2a3", best: "d1h5", mate: 3 });
  }
  return { moves };
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function nowIso(offsetMs = 0) {
  return new Date(Date.now() + offsetMs).toISOString();
}

export function createMockApi(getScenario) {
  const jobs = new Map();

  return {
    isMock: true,

    async submitJob(payload) {
      await delay(400);
      const scenario = getScenario();
      if (scenario === "offline") throw new ApiError(0, "無法連線到伺服器，請確認網路或稍後再試（模擬）");
      if (scenario === "http500") throw new ApiError(500, "Internal Server Error（模擬）");
      if (scenario === "http400") {
        const what = payload.mode === "FEN" ? "Invalid FEN" : "Invalid PGN";
        throw new ApiError(400, `${what}: rejected by backend validation（模擬）`);
      }
      if (!payload.input || !String(payload.input).trim()) throw new ApiError(400, "Empty input（模擬）");

      const jobId = crypto.randomUUID();
      jobs.set(jobId, { payload, scenario, created: Date.now(), createdAt: nowIso() });
      return { job_id: jobId };
    },

    async getJob(jobId) {
      await delay(200);
      const job = jobs.get(jobId);
      if (!job || job.scenario === "http404") throw new ApiError(404, "Job not found（模擬）");

      const elapsed = Date.now() - job.created;
      const base = { job_id: jobId, created_at: job.createdAt };
      if (elapsed < PENDING_MS) return { ...base, status: "PENDING" };
      if (elapsed < PENDING_MS + RUNNING_MS) return { ...base, status: "RUNNING" };

      const finished_at = new Date(job.created + PENDING_MS + RUNNING_MS).toISOString();
      if (job.scenario === "failed") {
        return { ...base, status: "FAILED", finished_at, error: "Stockfish reported no legal moves（模擬）" };
      }
      const mate = job.scenario === "mate";
      const result =
        job.payload.mode === "FEN"
          ? (mate ? FEN_MATE_RESULT : FEN_RESULT)
          : pgnResult(job.payload.side, mate);
      // 依執行計畫 3.4，DynamoDB 的 result 為 JSON 字串；這裡模擬成字串回傳。
      return { ...base, status: "DONE", finished_at, result: JSON.stringify(result) };
    },
  };
}
