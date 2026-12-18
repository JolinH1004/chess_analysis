// FEN 解析、產生與基本檢查。純函式，不碰 DOM。
//
// board 為 64 格陣列，index 0 = a8、7 = h8、56 = a1、63 = h1；
// 每格為 FEN 棋子字母（"K"、"q" …）或 null。

export const START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
export const EMPTY_BOARD_FEN = "8/8/8/8/8/8/8/8 w - - 0 1";

const PIECES = "KQRBNPkqrbnp";
const FILES = "abcdefgh";

export function squareName(index) {
  return FILES[index % 8] + (8 - Math.floor(index / 8));
}

export function squareIndex(name) {
  return (8 - Number(name[1])) * 8 + FILES.indexOf(name[0]);
}

// 解析 FEN。成功回傳 position 物件；失敗丟出 Error（中文訊息）。
// 只檢查格式與基本棋子數量，局面是否合法由 Backend（python-chess）最終判斷。
export function parseFen(text) {
  const fen = String(text ?? "").trim().replace(/\s+/g, " ");
  if (!fen) throw new Error("FEN 不可為空白");
  const fields = fen.split(" ");
  if (fields.length !== 6) {
    throw new Error(`FEN 必須有 6 個欄位（目前 ${fields.length} 個）`);
  }
  const [placement, side, castling, ep, half, full] = fields;

  const ranks = placement.split("/");
  if (ranks.length !== 8) throw new Error("FEN 棋盤欄位必須有 8 列（以 / 分隔）");
  const board = [];
  ranks.forEach((rank, r) => {
    let width = 0;
    for (const ch of rank) {
      if (/[1-8]/.test(ch)) {
        width += Number(ch);
        for (let i = 0; i < Number(ch); i++) board.push(null);
      } else if (PIECES.includes(ch)) {
        width += 1;
        board.push(ch);
      } else {
        throw new Error(`FEN 第 ${8 - r} 橫列含有無效字元「${ch}」`);
      }
    }
    if (width !== 8) throw new Error(`FEN 第 ${8 - r} 橫列不是 8 格（目前 ${width} 格）`);
  });

  if (side !== "w" && side !== "b") throw new Error("FEN 第二欄（行棋方）必須是 w 或 b");
  if (!/^(-|K?Q?k?q?)$/.test(castling) || castling === "") {
    throw new Error("FEN 第三欄（入堡權）必須是 - 或 KQkq 的子集合");
  }
  if (!/^(-|[a-h][36])$/.test(ep)) throw new Error("FEN 第四欄（吃過路兵）格式錯誤");
  if (!/^\d+$/.test(half)) throw new Error("FEN 第五欄（半回合計數）必須是非負整數");
  if (!/^[1-9]\d*$/.test(full)) throw new Error("FEN 第六欄（回合數）必須是正整數");

  return {
    board,
    side,
    castling,
    ep,
    halfmove: Number(half),
    fullmove: Number(full),
  };
}

export function boardToPlacement(board) {
  const rows = [];
  for (let r = 0; r < 8; r++) {
    let row = "";
    let empty = 0;
    for (let f = 0; f < 8; f++) {
      const piece = board[r * 8 + f];
      if (piece) {
        if (empty) row += empty;
        empty = 0;
        row += piece;
      } else {
        empty++;
      }
    }
    if (empty) row += empty;
    rows.push(row);
  }
  return rows.join("/");
}

export function toFen(pos) {
  return [
    boardToPlacement(pos.board),
    pos.side,
    pos.castling || "-",
    pos.ep || "-",
    pos.halfmove,
    pos.fullmove,
  ].join(" ");
}

// 依照棋子位置，回傳目前「可能成立」的入堡權（國王與城堡都在原位）。
export function possibleCastling(board) {
  const at = (sq) => board[squareIndex(sq)];
  let rights = "";
  if (at("e1") === "K" && at("h1") === "R") rights += "K";
  if (at("e1") === "K" && at("a1") === "R") rights += "Q";
  if (at("e8") === "k" && at("h8") === "r") rights += "k";
  if (at("e8") === "k" && at("a8") === "r") rights += "q";
  return rights;
}

// 移除棋子位置已經不允許的入堡權，保持 KQkq 順序。
export function pruneCastling(castling, board) {
  const allowed = possibleCastling(board);
  const kept = [..."KQkq"].filter((c) => castling.includes(c) && allowed.includes(c)).join("");
  return kept || "-";
}

// 送出前的基本檢查。回傳錯誤訊息陣列（空陣列代表通過）。
// 這裡只擋「Stockfish 一定無法分析」的明顯錯誤；其餘由 Backend 驗證並回 400。
export function basicProblems(pos) {
  const problems = [];
  const count = (p) => pos.board.filter((x) => x === p).length;
  if (count("K") !== 1) problems.push("白方必須剛好有 1 個國王");
  if (count("k") !== 1) problems.push("黑方必須剛好有 1 個國王");
  const edgePawn = pos.board.some(
    (p, i) => (p === "P" || p === "p") && (i < 8 || i >= 56),
  );
  if (edgePawn) problems.push("兵不可以位於第 1 或第 8 橫列");
  return problems;
}
