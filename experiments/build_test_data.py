"""產生實驗用測試資料（組員 3）。

輸出到 experiments/test_data/：
  fen_short.json          10 個短任務 FEN（開局 / 中局 / 殘局）
  pgn/long_game_0N.pgn    5 盤長任務 PGN（python-chess 以固定亂數種子產生的合法對局，屬於「測試資料」，非真實棋譜）
  invalid/invalid_fen.txt 非法 FEN（應得 HTTP 400）
  invalid/invalid_game.pgn 含非法走法的 PGN（應得 HTTP 400）
  exp1_jobs.json          實驗一：10 短 FEN + 10 長 PGN（交錯排列）
  exp2_jobs.json          實驗二：10 長 PGN
  mixed_jobs.json         同 exp1（README 範例使用的名稱）
  invalid_jobs.json       2 筆錯誤輸入
  demo_jobs.json          3 筆小型展示任務

產生結果是確定性的（固定種子），重複執行會得到相同檔案。
用法：.venv/bin/python experiments/build_test_data.py
"""
import json
import random
from pathlib import Path

import chess
import chess.pgn

OUT = Path(__file__).resolve().parent / "test_data"

# 10 個短任務：id, 階段, FEN, 說明
SHORT_FENS = [
    ("fen01", "opening", "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3",
     "Ruy Lopez after 3.Bb5, Black to move"),
    ("fen02", "opening", "rnbqkb1r/1p2pppp/p2p1n2/8/3NP3/2N5/PPP2PPP/R1BQKB1R w KQkq - 0 6",
     "Sicilian Najdorf after 5...a6, White to move"),
    ("fen03", "opening", "rnbqkb1r/ppp2ppp/4pn2/3p4/2PP4/2N5/PP2PPPP/R1BQKBNR w KQkq - 2 4",
     "Queen's Gambit Declined after 3...Nf6, White to move"),
    ("fen04", "opening", "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4",
     "Italian Game after 3...Bc5, White to move"),
    ("fen05", "middlegame", "r1bq1rk1/pp1nbppp/2p1pn2/3p4/2PP4/2NBPN2/PP3PPP/R1BQ1RK1 w - - 2 8",
     "Queen's Gambit middlegame, both sides castled, White to move"),
    ("fen06", "middlegame", "r2q1rk1/1b2bppp/p2ppn2/1p6/3NP3/1BN1B3/PPP2PPP/R2Q1RK1 w - - 0 12",
     "Sicilian-type middlegame, White to move"),
    ("fen07", "middlegame", "2r2rk1/pp1bqppp/2n1pn2/3p4/3P4/2PBPN2/P1Q2PPP/R1B2RK1 b - - 3 13",
     "Closed middlegame, Black to move"),
    ("fen08", "endgame", "1K1k4/1P6/8/8/8/8/r7/2R5 w - - 0 1",
     "Lucena-type rook endgame, White to move"),
    ("fen09", "endgame", "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1",
     "King and pawn vs king, White to move"),
    ("fen10", "endgame", "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1",
     "Back-rank mate in 1 (Rd8#), shows mate score, White to move"),
]

INVALID_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBN w KQkq - 0 1"  # 第 1 橫列只有 7 格

INVALID_PGN = """[Event "Invalid PGN test"]
[Site "Generated test data"]
[Date "2026.12.18"]
[Round "-"]
[White "Test"]
[Black "Test"]
[Result "*"]

1. e5 e4 2. Ke3 Qxf7 *
"""

GAME_COUNT = 5
MIN_MOVES_PER_SIDE = 50  # 每一方至少 50 步（> Worker 分析上限 40 步）
MAX_PLIES = 400


def generate_game(seed):
    """以固定種子下合法隨機棋，直到對局自然結束；太早結束則回傳 None。"""
    rng = random.Random(seed)
    board = chess.Board()
    while not board.is_game_over(claim_draw=False) and board.ply() < MAX_PLIES:
        moves = list(board.legal_moves)
        # 稍微偏好吃子與將軍，讓對局不至於完全無意義；仍保證每步合法。
        weighted = [m for m in moves if board.is_capture(m) or board.gives_check(m)]
        pool = weighted if weighted and rng.random() < 0.35 else moves
        board.push(rng.choice(pool))
    if board.ply() < MIN_MOVES_PER_SIDE * 2 + 1:
        return None
    return board


def build_long_games():
    games = []
    seed = 2026
    while len(games) < GAME_COUNT:
        board = generate_game(seed)
        seed += 1
        if board is None:
            continue
        n = len(games) + 1
        game = chess.pgn.Game.from_board(board)
        outcome = board.outcome(claim_draw=False)
        game.headers["Event"] = f"AWS Final Project long test game {n:02d}"
        game.headers["Site"] = "Generated test data (python-chess, legal random moves)"
        game.headers["Date"] = "2026.12.18"
        game.headers["Round"] = str(n)
        game.headers["White"] = "Generator White"
        game.headers["Black"] = "Generator Black"
        game.headers["Result"] = board.result() if outcome else "*"
        game.headers["Annotator"] = f"seed={seed - 1}; NOT a real game, for load testing only"
        text = str(game) + "\n"
        name = f"long_game_{n:02d}.pgn"
        (OUT / "pgn" / name).write_text(text, encoding="utf-8")
        games.append(name)
    return games


def write_json(name, data):
    (OUT / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    (OUT / "pgn").mkdir(parents=True, exist_ok=True)
    (OUT / "invalid").mkdir(parents=True, exist_ok=True)

    write_json("fen_short.json", [
        {"id": i, "phase": phase, "fen": fen, "description": desc}
        for i, phase, fen, desc in SHORT_FENS
    ])
    (OUT / "invalid" / "invalid_fen.txt").write_text(INVALID_FEN + "\n", encoding="utf-8")
    (OUT / "invalid" / "invalid_game.pgn").write_text(INVALID_PGN, encoding="utf-8")

    games = build_long_games()
    short_jobs = [{"id": i, "mode": "FEN", "input": fen} for i, _, fen, _ in SHORT_FENS]
    # 5 盤棋 × 白/黑兩方 = 10 個長任務（每一方都至少 50 步）
    long_jobs = [
        {"id": f"{Path(g).stem}_{side}", "mode": "PGN", "file": f"pgn/{g}", "side": side}
        for side in ("white", "black") for g in games
    ]
    exp1 = [job for pair in zip(short_jobs, long_jobs) for job in pair]
    write_json("exp1_jobs.json", exp1)
    write_json("mixed_jobs.json", exp1)
    write_json("exp2_jobs.json", long_jobs)
    write_json("invalid_jobs.json", [
        {"id": "invalid_fen", "mode": "FEN", "file": "invalid/invalid_fen.txt"},
        {"id": "invalid_pgn", "mode": "PGN", "file": "invalid/invalid_game.pgn", "side": "white"},
    ])
    write_json("demo_jobs.json", [short_jobs[0], short_jobs[9], long_jobs[0]])
    print(f"Wrote test data to {OUT}")


if __name__ == "__main__":
    main()
