// 棋研室前端主程式：棋盤編輯、FEN / PGN 提交、Job 狀態輪詢、結果顯示。
import { MOCK, API_BASE, POLL_INTERVAL_MS, MAX_POLL_FAILURES, PGN_MAX_BYTES } from "./config.js";
import { createRealApi } from "./api.js";
import {
  START_FEN, EMPTY_BOARD_FEN, parseFen, toFen, squareName,
  possibleCastling, pruneCastling, basicProblems,
} from "./fen.js";
import { parseResult, renderFenResult, renderPgnResult, escapeHtml } from "./render.js";

const $ = (id) => document.getElementById(id);

// ---------- Mock / 正式模式選擇 ----------
const mockParam = new URLSearchParams(location.search).get("mock");
const useMock = mockParam === null ? MOCK : mockParam === "1" || mockParam === "true";

let api;
if (useMock) {
  // 只有 Mock Mode 才載入 mock.js，正式模式完全不會碰到假資料。
  const { createMockApi, SCENARIOS } = await import("./mock.js");
  const select = $("scenario");
  for (const [value, label] of Object.entries(SCENARIOS)) select.add(new Option(label, value));
  api = createMockApi(() => select.value);
  $("mockBar").hidden = false;
  $("mockNotice").hidden = false;
  document.body.classList.add("is-mock");
} else {
  api = createRealApi(API_BASE);
}

// ---------- 狀態 ----------
const GLYPH = { k: "♚", q: "♛", r: "♜", b: "♝", n: "♞", p: "♟" };
const NAMES = { k: "國王", q: "皇后", r: "城堡", b: "主教", n: "騎士", p: "兵" };
const TEXT_STYLE = "︎"; // 強制以文字（非 emoji）顯示棋子符號

const state = {
  pos: parseFen(START_FEN),
  selected: null,      // 已選取的棋盤格 index
  tool: null,          // 擺放中的棋子字母，或 "erase"
  flipped: false,
  mode: "FEN",
  pgnSide: "white",
  busy: false,         // POST 進行中或 Job 追蹤中，防止重複提交
  job: null,           // { id, mode, timer, failures, token }
};

// ---------- 棋盤 ----------
function pieceHtml(piece) {
  const color = piece === piece.toUpperCase() ? "w" : "b";
  return `<span class="piece ${color}">${GLYPH[piece.toLowerCase()]}${TEXT_STYLE}</span>`;
}

function renderBoard() {
  const board = $("board");
  board.innerHTML = "";
  for (let d = 0; d < 64; d++) {
    const index = state.flipped ? 63 - d : d;
    const file = index % 8;
    const rank = Math.floor(index / 8);
    const piece = state.pos.board[index];
    const sq = document.createElement("button");
    sq.type = "button";
    sq.className = "sq " + ((file + rank) % 2 ? "dark" : "light");
    if (state.selected === index) sq.classList.add("selected");
    sq.dataset.index = index;
    sq.dataset.square = squareName(index);
    sq.setAttribute("aria-label", squareName(index) + (piece ? " " + piece : ""));
    sq.draggable = Boolean(piece);
    sq.innerHTML = piece ? pieceHtml(piece) : "";
    const displayRow = Math.floor(d / 8);
    const displayCol = d % 8;
    if (displayCol === 0) sq.insertAdjacentHTML("beforeend", `<i class="coord rank">${8 - rank}</i>`);
    if (displayRow === 7) sq.insertAdjacentHTML("beforeend", `<i class="coord file">${"abcdefgh"[file]}</i>`);
    board.appendChild(sq);
  }
}

function renderPalette() {
  const palette = $("palette");
  palette.innerHTML = "";
  for (const piece of "KQRBNPkqrbnp") {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "pal" + (state.tool === piece ? " selected" : "");
    b.dataset.piece = piece;
    b.draggable = true;
    b.title = (piece === piece.toUpperCase() ? "白" : "黑") + NAMES[piece.toLowerCase()];
    b.innerHTML = pieceHtml(piece);
    palette.appendChild(b);
  }
  $("eraser").classList.toggle("selected", state.tool === "erase");
}

// 棋子位置改變後：移除已不可能的入堡權、清除吃過路兵格，並同步 FEN。
function boardChanged() {
  state.pos.castling = pruneCastling(state.pos.castling, state.pos.board);
  state.pos.ep = "-";
  syncAll();
}

function syncAll() {
  renderBoard();
  renderPalette();
  $("fenText").value = toFen(state.pos);
  for (const b of $("sideToMove").querySelectorAll("button")) {
    b.classList.toggle("active", b.dataset.side === state.pos.side);
  }
  const allowed = possibleCastling(state.pos.board);
  for (const box of $("castling").querySelectorAll("input")) {
    box.disabled = !allowed.includes(box.value);
    box.checked = state.pos.castling.includes(box.value);
  }
  setInputError("");
}

function movePiece(from, to) {
  if (from === to) return;
  state.pos.board[to] = state.pos.board[from];
  state.pos.board[from] = null;
}

$("board").addEventListener("click", (e) => {
  const sq = e.target.closest(".sq");
  if (!sq) return;
  const index = Number(sq.dataset.index);
  const piece = state.pos.board[index];

  if (state.tool === "erase") {
    state.pos.board[index] = null;
  } else if (state.tool) {
    state.pos.board[index] = state.pos.board[index] === state.tool ? null : state.tool;
  } else if (state.selected !== null) {
    movePiece(state.selected, index);
    state.selected = null;
  } else {
    if (piece) state.selected = index;
    renderBoard();
    return;
  }
  boardChanged();
});

$("board").addEventListener("contextmenu", (e) => {
  const sq = e.target.closest(".sq");
  if (!sq) return;
  e.preventDefault();
  state.pos.board[Number(sq.dataset.index)] = null;
  state.selected = null;
  boardChanged();
});

// 拖曳：棋盤上的棋子移動，或從棋子盒拖到棋盤擺放；拖出棋盤則移除。
let drag = null;
$("board").addEventListener("dragstart", (e) => {
  const sq = e.target.closest(".sq");
  if (!sq) return;
  drag = { from: Number(sq.dataset.index) };
  e.dataTransfer.setData("text/plain", sq.dataset.square);
  e.dataTransfer.effectAllowed = "move";
});
$("palette").addEventListener("dragstart", (e) => {
  const b = e.target.closest(".pal");
  if (!b) return;
  drag = { piece: b.dataset.piece };
  e.dataTransfer.setData("text/plain", b.dataset.piece);
  e.dataTransfer.effectAllowed = "copy";
});
$("board").addEventListener("dragover", (e) => {
  if (drag) e.preventDefault();
});
$("board").addEventListener("drop", (e) => {
  e.preventDefault();
  const sq = e.target.closest(".sq");
  if (!sq || !drag) return;
  const to = Number(sq.dataset.index);
  if (drag.piece) state.pos.board[to] = drag.piece;
  else movePiece(drag.from, to);
  drag = null;
  state.selected = null;
  boardChanged();
});
document.addEventListener("dragend", (e) => {
  // 從棋盤拖到棋盤外 → 移除棋子
  if (drag && drag.from !== undefined && e.dataTransfer.dropEffect === "none") {
    const rect = $("board").getBoundingClientRect();
    const outside = e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom;
    if (outside) {
      state.pos.board[drag.from] = null;
      state.selected = null;
      boardChanged();
    }
  }
  drag = null;
});

$("palette").addEventListener("click", (e) => {
  const b = e.target.closest(".pal");
  if (!b) return;
  state.tool = state.tool === b.dataset.piece ? null : b.dataset.piece;
  state.selected = null;
  renderBoard();
  renderPalette();
});

$("eraser").addEventListener("click", () => {
  state.tool = state.tool === "erase" ? null : "erase";
  state.selected = null;
  renderBoard();
  renderPalette();
});

function loadPosition(fen) {
  state.pos = parseFen(fen);
  state.selected = null;
  syncAll();
}

$("clearBoard").addEventListener("click", () => {
  const { side } = state.pos;
  loadPosition(EMPTY_BOARD_FEN);
  state.pos.side = side;
  syncAll();
});
$("resetBoard").addEventListener("click", () => loadPosition(START_FEN));
$("flipBoard").addEventListener("click", () => {
  state.flipped = !state.flipped;
  renderBoard();
});

$("sideToMove").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  state.pos.side = b.dataset.side;
  state.pos.ep = "-"; // 吃過路兵格與行棋方綁定，換邊時清除
  syncAll();
});

$("castling").addEventListener("change", () => {
  const checked = [...$("castling").querySelectorAll("input:checked")].map((x) => x.value).join("");
  state.pos.castling = [..."KQkq"].filter((c) => checked.includes(c)).join("") || "-";
  syncAll();
});

// 從文字框載入 FEN。成功回傳 true。
function loadFenFromText() {
  try {
    loadPosition($("fenText").value);
    return true;
  } catch (err) {
    setInputError("非法 FEN：" + err.message);
    return false;
  }
}

$("loadFen").addEventListener("click", loadFenFromText);
$("fenText").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    loadFenFromText();
  }
});
$("copyFen").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("fenText").value);
    $("copyFen").textContent = "已複製";
  } catch {
    $("fenText").select();
    $("copyFen").textContent = "請按 ⌘C";
  }
  setTimeout(() => ($("copyFen").textContent = "複製"), 1500);
});

// ---------- 模式切換 ----------
function setMode(mode) {
  state.mode = mode;
  const fen = mode === "FEN";
  $("tabFen").classList.toggle("active", fen);
  $("tabPgn").classList.toggle("active", !fen);
  $("tabFen").setAttribute("aria-selected", fen);
  $("tabPgn").setAttribute("aria-selected", !fen);
  $("fenPanel").hidden = !fen;
  $("fenControls").hidden = !fen;
  $("pgnPanel").hidden = fen;
  $("pgnControls").hidden = fen;
  setInputError("");
}
$("tabFen").addEventListener("click", () => setMode("FEN"));
$("tabPgn").addEventListener("click", () => setMode("PGN"));

// ---------- PGN ----------
const encoder = new TextEncoder();
function byteSize(text) {
  return encoder.encode(text).length;
}
function formatBytes(n) {
  return n < 1024 ? `${n} B` : `${(n / 1024).toFixed(1)} KB`;
}
function updatePgnSize() {
  const size = byteSize($("pgnText").value);
  const over = size > PGN_MAX_BYTES;
  $("pgnSize").textContent = `${formatBytes(size)} / ${PGN_MAX_BYTES / 1024} KB` + (over ? "（超過上限）" : "");
  $("pgnSize").classList.toggle("over", over);
  return size;
}
$("pgnText").addEventListener("input", () => {
  updatePgnSize();
  setInputError("");
});
$("pgnClear").addEventListener("click", () => {
  $("pgnText").value = "";
  $("pgnFile").value = "";
  updatePgnSize();
  setInputError("");
});
$("pgnFile").addEventListener("change", async () => {
  const file = $("pgnFile").files[0];
  if (!file) return;
  if (!/\.pgn$/i.test(file.name)) {
    setInputError("請選擇副檔名為 .pgn 的檔案");
    $("pgnFile").value = "";
    return;
  }
  if (file.size > PGN_MAX_BYTES) {
    setInputError(`檔案過大：${formatBytes(file.size)}，PGN 上限為 ${PGN_MAX_BYTES / 1024} KB`);
    $("pgnFile").value = "";
    return;
  }
  try {
    $("pgnText").value = await file.text();
    updatePgnSize();
    setInputError("");
  } catch {
    setInputError("無法讀取檔案");
  }
});
$("pgnSide").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  state.pgnSide = b.dataset.side;
  for (const x of $("pgnSide").querySelectorAll("button")) x.classList.toggle("active", x === b);
});

// ---------- 提交與輪詢 ----------
function setInputError(message) {
  $("inputError").textContent = message;
}

function describeError(err, phase) {
  const status = err.status ?? -1;
  if (status === 0) return `網路連線失敗：${err.message}`;
  if (status === 400) return `輸入不合法（HTTP 400）：${err.message}`;
  if (status === 404) return `找不到此 Job（HTTP 404）：${err.message}`;
  if (status >= 500) return `伺服器錯誤（HTTP ${status}）：${err.message}`;
  if (status > 0) return `${phase}失敗（HTTP ${status}）：${err.message}`;
  return `${phase}失敗：${err.message}`;
}

const STATUS_TEXT = {
  IDLE: "尚未提交",
  SUBMITTING: "提交中…",
  PENDING: "PENDING 排隊中",
  RUNNING: "RUNNING 分析中",
  DONE: "DONE 已完成",
  FAILED: "FAILED 失敗",
  ERROR: "查詢中斷",
};

function setStatus(code, label) {
  $("status").dataset.state = code;
  $("status").textContent = label ?? STATUS_TEXT[code] ?? code;
}

function setBusy(busy) {
  state.busy = busy;
  $("analyze").disabled = busy;
  $("analyze").textContent = busy ? "分析進行中…" : "開始分析 Analyze →";
}

function buildPayload() {
  if (state.mode === "FEN") {
    // 文字框若被手動修改但尚未載入，先載入，確保送出的就是畫面上的局面。
    if ($("fenText").value.trim() !== toFen(state.pos) && !loadFenFromText()) return null;
    const problems = basicProblems(state.pos);
    if (problems.length) {
      setInputError("非法 FEN：" + problems.join("；"));
      return null;
    }
    return { mode: "FEN", input: toFen(state.pos) };
  }
  const text = $("pgnText").value;
  if (!text.trim()) {
    setInputError("請貼上 PGN 棋譜或選擇 .pgn 檔案");
    return null;
  }
  const size = byteSize(text);
  if (size > PGN_MAX_BYTES) {
    setInputError(`PGN 過大：${formatBytes(size)}，上限為 ${PGN_MAX_BYTES / 1024} KB`);
    return null;
  }
  return { mode: "PGN", input: text, side: state.pgnSide };
}

function stopPolling() {
  if (state.job?.timer) clearTimeout(state.job.timer);
  if (state.job) {
    state.job.timer = null;
    state.job.token++; // 讓進行中的請求回來後被忽略
  }
}

function resetJobView() {
  $("jobInfo").hidden = true;
  $("jobError").textContent = "";
  $("retryPolling").hidden = true;
  $("stopPolling").hidden = true;
  $("resultTag").hidden = true;
  $("result").innerHTML = `<p class="hint">完成後，這裡會列出建議走法、評分與後續變化。</p>`;
}

async function analyze() {
  if (state.busy) return; // 防止連點重複提交
  setInputError("");
  const payload = buildPayload();
  if (!payload) return;

  stopPolling();
  resetJobView();
  setBusy(true);
  setStatus("SUBMITTING");
  $("jobHint").textContent = "正在提交任務…";
  try {
    const { job_id } = await api.submitJob(payload);
    startTracking(job_id, payload);
  } catch (err) {
    setBusy(false);
    setStatus("IDLE", "提交失敗");
    $("jobHint").textContent = "任務未建立，請修正後再提交。";
    setInputError(describeError(err, "提交"));
  }
}

function startTracking(jobId, payload) {
  const { mode } = payload;
  state.job = { id: jobId, mode, timer: null, failures: 0, token: 0 };
  $("jobInfo").hidden = false;
  $("jobId").textContent = jobId;
  $("jobMode").textContent = mode === "FEN" ? "FEN 局面分析" : `PGN 棋譜分析（${payload.side === "white" ? "白方" : "黑方"}）`;
  $("jobCreated").textContent = "—";
  $("jobFinished").textContent = "—";
  setStatus("PENDING", "已提交");
  resumePolling();
}

function resumePolling() {
  if (!state.job) return;
  stopPolling();
  state.job.failures = 0;
  setBusy(true);
  $("jobError").textContent = "";
  $("retryPolling").hidden = true;
  $("stopPolling").hidden = false;
  $("jobHint").textContent = `每 ${POLL_INTERVAL_MS / 1000} 秒自動查詢一次狀態。`;
  poll();
}

function endTracking(hint) {
  stopPolling();
  setBusy(false);
  $("stopPolling").hidden = true;
  if (hint !== undefined) $("jobHint").textContent = hint;
}

async function poll() {
  const job = state.job;
  if (!job) return;
  const token = job.token;
  let data;
  try {
    data = await api.getJob(job.id);
  } catch (err) {
    if (token !== job.token) return;
    const transient = err.status === 0 || err.status >= 500;
    if (transient && ++job.failures < MAX_POLL_FAILURES) {
      $("jobError").textContent = `${describeError(err, "查詢")}（第 ${job.failures} 次，將自動重試）`;
      job.timer = setTimeout(poll, POLL_INTERVAL_MS);
      return;
    }
    setStatus("ERROR");
    $("jobError").textContent = describeError(err, "查詢") + (transient ? `（已連續失敗 ${job.failures} 次，停止自動查詢）` : "");
    $("retryPolling").hidden = false;
    endTracking("已停止自動查詢，可按「重新查詢」再試一次。");
    return;
  }
  if (token !== job.token) return;

  job.failures = 0;
  $("jobError").textContent = "";
  if (data.created_at) $("jobCreated").textContent = data.created_at;
  if (data.finished_at) $("jobFinished").textContent = data.finished_at;
  const status = String(data.status ?? "UNKNOWN").toUpperCase();
  setStatus(status);

  if (status === "DONE") {
    endTracking("任務完成。");
    showResult(data.result, job.mode);
  } else if (status === "FAILED") {
    endTracking("任務失敗。");
    $("jobError").textContent = "失敗原因：" + (data.error || "後端未提供錯誤訊息");
    $("result").innerHTML = `<p class="hint">任務失敗，沒有分析結果。</p>`;
  } else {
    job.timer = setTimeout(poll, POLL_INTERVAL_MS);
  }
}

function showResult(raw, mode) {
  $("resultTag").hidden = !api.isMock;
  try {
    const result = parseResult(raw);
    if (!result) {
      $("result").innerHTML = `<p class="hint">任務已完成，但後端沒有回傳 result。</p>`;
      return;
    }
    const isFen = mode === "FEN" || (mode !== "PGN" && "best_moves" in result);
    $("result").innerHTML =
      (api.isMock ? `<p class="mock-inline">⚠ 以下為模擬資料，並非 Stockfish 分析結果。</p>` : "") +
      (isFen ? renderFenResult(result) : renderPgnResult(result));
  } catch (err) {
    $("result").innerHTML = `<p class="error">無法顯示分析結果：${escapeHtml(err.message)}</p>`;
  }
}

$("analyze").addEventListener("click", analyze);
$("stopPolling").addEventListener("click", () => {
  setStatus("ERROR", "已停止追蹤");
  $("retryPolling").hidden = false;
  endTracking("已停止自動查詢，Job 仍在後端執行，可按「重新查詢」繼續追蹤。");
});
$("retryPolling").addEventListener("click", resumePolling);

// ---------- 初始化 ----------
syncAll();
updatePgnSize();
setMode("FEN");
