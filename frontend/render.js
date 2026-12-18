// 分析結果的解析與顯示。結果格式依執行計畫 3.6。

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

// result 可能是 JSON 字串（DynamoDB 以 String 儲存）或已解析的物件，兩者都接受。
export function parseResult(raw) {
  if (raw === undefined || raw === null || raw === "") return null;
  if (typeof raw === "object") return raw;
  if (typeof raw === "string") {
    try {
      return JSON.parse(raw);
    } catch {
      throw new Error("分析結果不是有效的 JSON");
    }
  }
  throw new Error("分析結果格式無法辨識");
}

// 評分顯示：score_cp 為行棋方角度的百分之一兵；mate 為幾步將死（負數代表行棋方被將死）。
export function formatScore(entry) {
  if (entry && typeof entry.mate === "number") {
    const n = entry.mate;
    if (n === 0) return { text: "#0", title: "已被將死", cls: "neg" };
    return n > 0
      ? { text: `#${n}`, title: `${n} 步內將死對手`, cls: "mate" }
      : { text: `#-${Math.abs(n)}`, title: `${Math.abs(n)} 步內被將死`, cls: "neg" };
  }
  if (entry && typeof entry.score_cp === "number") {
    const pawns = entry.score_cp / 100;
    const text = (pawns > 0 ? "+" : pawns < 0 ? "−" : "") + Math.abs(pawns).toFixed(2);
    return { text, title: `${entry.score_cp} centipawns`, cls: pawns < 0 ? "neg" : "" };
  }
  return { text: "—", title: "無評分", cls: "" };
}

function scoreCell(entry) {
  const s = formatScore(entry);
  return `<td class="score ${s.cls}" title="${escapeHtml(s.title)}">${escapeHtml(s.text)}</td>`;
}

export function renderFenResult(result) {
  const list = Array.isArray(result?.best_moves) ? result.best_moves.slice(0, 3) : null;
  if (!list) throw new Error("FEN 結果缺少 best_moves");
  if (!list.length) return `<p>引擎沒有回傳任何建議走法。</p>`;
  const rows = list.map((m, i) => `
    <tr>
      <td class="rank">${escapeHtml(m.rank ?? i + 1)}</td>
      <td class="san">${escapeHtml(m.san ?? "—")}</td>
      <td>${escapeHtml(m.move ?? "—")}</td>
      ${scoreCell(m)}
    </tr>
    <tr class="pv-row"><td></td><td colspan="3" class="pv">後續變化 PV：${
      Array.isArray(m.pv) && m.pv.length ? m.pv.map(escapeHtml).join(" → ") : "—"
    }</td></tr>`).join("");
  return `
    <table class="fen-table">
      <thead><tr><th>Rank</th><th>建議走法 SAN</th><th>UCI</th><th>評分 Eval</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <p class="note">評分以行棋方角度表示：+1.00 約等於多一個兵；#N 表示 N 步內將死，#-N 表示 N 步內被將死。</p>`;
}

export function renderPgnResult(result) {
  const list = Array.isArray(result?.moves) ? result.moves : null;
  if (!list) throw new Error("PGN 結果缺少 moves");
  if (!list.length) return `<p>沒有可分析的走法。</p>`;
  const rows = list.map((m) => {
    const ply = Number(m.ply);
    const label = Number.isFinite(ply) ? `${Math.ceil(ply / 2)}${ply % 2 ? "." : "..."}` : "";
    const same = m.played && m.best && m.played === m.best;
    return `
      <tr class="${same ? "same" : ""}">
        <td>${escapeHtml(m.ply ?? "—")}</td>
        <td class="moveno">${escapeHtml(label)}</td>
        <td>${escapeHtml(m.played ?? "—")}</td>
        <td>${escapeHtml(m.best ?? "—")}${same ? ' <span class="ok" title="與最佳走法相同">✓</span>' : ""}</td>
        ${scoreCell(m)}
      </tr>`;
  }).join("");
  const matches = list.filter((m) => m.played && m.played === m.best).length;
  return `
    <p class="summary">共分析 ${list.length} 步，其中 ${matches} 步與引擎最佳走法相同。</p>
    <table class="pgn-table">
      <thead><tr><th>Ply</th><th>回合</th><th>實際走法 Played</th><th>最佳走法 Best</th><th>評分 Eval</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <p class="note">評分以被分析方（行棋方）角度表示，單位為兵（centipawn ÷ 100）。</p>`;
}

export { escapeHtml };
