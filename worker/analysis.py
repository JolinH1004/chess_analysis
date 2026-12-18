"""Stockfish 分析（執行計畫 3.6）。時間參數可用環境變數縮短，供本機快速測試；預設值即規格值。

- score 一律用 score.relative（行棋方視角）。mate > 0：行棋方將死對方；< 0：被將死。
- 有 mate 時只輸出 mate，不輸出 score_cp。
- PGN：只分析 side 那方，最多前 PGN_MAX_MOVES 步（該方的走法），每步 PGN_TIME 秒。
"""
import io
import os

import chess
import chess.engine
import chess.pgn

FEN_TIME = float(os.environ.get("FEN_TIME", "3.0"))
PGN_TIME = float(os.environ.get("PGN_TIME", "1.0"))
PGN_MAX_MOVES = int(os.environ.get("PGN_MAX_MOVES", "40"))
MULTIPV = 3


class AnalysisError(Exception):
    """可預期的錯誤：Worker 寫 FAILED 並刪除訊息。"""


def open_engine(path):
    engine = chess.engine.SimpleEngine.popen_uci(path)
    engine.configure({"Threads": 1, "Hash": 16})
    return engine


def _score_fields(score):
    rel = score.relative
    if rel.is_mate():
        return {"mate": rel.mate()}
    return {"score_cp": rel.score()}


def analyze_fen(engine, fen):
    board = chess.Board(fen)
    if not any(board.legal_moves):
        raise AnalysisError("no legal moves in this position")
    infos = engine.analyse(board, chess.engine.Limit(time=FEN_TIME), multipv=MULTIPV)
    best = []
    for rank, info in enumerate(infos, 1):
        pv = info["pv"]
        entry = {"rank": rank, "move": pv[0].uci(), "san": board.san(pv[0])}
        entry.update(_score_fields(info["score"]))
        entry["pv"] = [m.uci() for m in pv]
        best.append(entry)
    return {"best_moves": best}


def analyze_pgn(engine, pgn_text, side):
    game = chess.pgn.read_game(io.StringIO(pgn_text))
    if game is None or game.errors:
        raise AnalysisError("PGN could not be parsed")
    want_white = side == "white"
    board = game.board()
    out = []
    for move in game.mainline_moves():
        if board.turn == want_white:
            info = engine.analyse(board, chess.engine.Limit(time=PGN_TIME))
            entry = {"ply": board.ply() + 1, "played": move.uci(), "best": info["pv"][0].uci()}
            entry.update(_score_fields(info["score"]))
            out.append(entry)
            if len(out) >= PGN_MAX_MOVES:
                break
        board.push(move)
    if not out:
        raise AnalysisError(f"no moves by {side} to analyse")
    return {"moves": out}
