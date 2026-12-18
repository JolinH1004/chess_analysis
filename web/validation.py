"""POST /jobs 的輸入驗證（執行計畫 3.2、3.5）。

規格決定（組員 2）：
- PGN 上限 100 KB = 102,400 bytes（UTF-8），與前端一致。
- PGN 含多盤棋 → 400（不默默只取第一盤）。
- FEN 模式若帶 side → 忽略（計畫書「API 不另收 side」；前端不會送，忽略比拒絕更寬容）。
- PGN 解析要檢查 game.errors（python-chess 遇到非法走法不會丟例外）。
"""
import io

import chess
import chess.pgn

PGN_MAX_BYTES = 100 * 1024


def validate_job(body):
    """回傳 (error 訊息或 None)。合法時 error 為 None。"""
    if not isinstance(body, dict):
        return "request body must be a JSON object"
    mode, text = body.get("mode"), body.get("input")
    if mode not in ("FEN", "PGN"):
        return "mode must be FEN or PGN"
    if not isinstance(text, str) or not text.strip():
        return "input must not be empty"
    if mode == "FEN":
        try:
            board = chess.Board(text.strip())
        except ValueError as exc:
            return f"Invalid FEN: {exc}"
        if not board.is_valid():
            return f"Invalid FEN: {board.status()!r}"
        return None
    if body.get("side") not in ("white", "black"):
        return "side must be white or black"
    if len(text.encode("utf-8")) > PGN_MAX_BYTES:
        return "PGN exceeds 100 KB"
    stream = io.StringIO(text)
    game = chess.pgn.read_game(stream)
    if game is None:
        return "Invalid PGN: no game found"
    if game.errors:
        return f"Invalid PGN: {game.errors[0]}"
    if not list(game.mainline_moves()):
        return "Invalid PGN: no moves"
    if chess.pgn.read_game(stream) is not None:
        return "PGN must contain exactly one game"
    return None
