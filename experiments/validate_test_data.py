"""用 python-chess 驗證 experiments/test_data/ 的測試資料（組員 3）。

檢查項目：
  - 10 個短任務 FEN：可解析、board.is_valid()、行棋方有合法走法、涵蓋開局/中局/殘局、不是初始局面
  - 長任務 PGN：可解析、沒有解析錯誤、每一步合法、白黑雙方各自至少 40 步
  - 非法 FEN：chess.Board() 會拋出 ValueError
  - 非法 PGN：python-chess 解析時會記錄錯誤（game.errors 非空）
  - 所有 *_jobs.json 的格式與檔案參照

用法：.venv/bin/python experiments/validate_test_data.py
全部通過時結束碼為 0。
"""
import io
import json
import sys
from pathlib import Path

import chess
import chess.pgn

DATA = Path(__file__).resolve().parent / "test_data"
MIN_SIDE_MOVES = 40
failures = []


def check(cond, message):
    print(("  PASS  " if cond else "  FAIL  ") + message)
    if not cond:
        failures.append(message)


def validate_fens():
    print("== Short tasks (FEN)")
    entries = json.loads((DATA / "fen_short.json").read_text(encoding="utf-8"))
    check(len(entries) == 10, f"10 FEN entries (found {len(entries)})")
    phases = {e["phase"] for e in entries}
    check(phases == {"opening", "middlegame", "endgame"}, f"phases cover opening/middlegame/endgame: {sorted(phases)}")
    for e in entries:
        try:
            board = chess.Board(e["fen"])
        except ValueError as exc:
            check(False, f"{e['id']} parse error: {exc}")
            continue
        legal = board.legal_moves.count()
        side = "white" if board.turn else "black"
        ok = board.is_valid() and legal > 0 and board.fen() != chess.STARTING_FEN
        check(ok, f"{e['id']} [{e['phase']}] valid={board.is_valid()} to_move={side} legal_moves={legal}")


def side_move_counts(game):
    board = game.board()
    counts = {"white": 0, "black": 0}
    for move in game.mainline_moves():
        if move not in board.legal_moves:
            raise ValueError(f"illegal move {move.uci()} at ply {board.ply() + 1}")
        counts["white" if board.turn else "black"] += 1
        board.push(move)
    return counts, board


def validate_pgns():
    print("== Long tasks (PGN)")
    files = sorted((DATA / "pgn").glob("*.pgn"))
    check(len(files) >= 5, f"at least 5 PGN files (found {len(files)})")
    for path in files:
        text = path.read_text(encoding="utf-8")
        size = len(text.encode("utf-8"))
        games = []
        stream = io.StringIO(text)
        while (g := chess.pgn.read_game(stream)) is not None:
            games.append(g)
        if len(games) != 1:
            check(False, f"{path.name}: expected exactly 1 game, found {len(games)}")
            continue
        game = games[0]
        try:
            counts, board = side_move_counts(game)
        except ValueError as exc:
            check(False, f"{path.name}: {exc}")
            continue
        result = game.headers.get("Result")
        ok = (not game.errors and counts["white"] >= MIN_SIDE_MOVES and counts["black"] >= MIN_SIDE_MOVES
              and size <= 100 * 1024)
        check(ok, f"{path.name}: errors={len(game.errors)} plies={board.ply()} "
                  f"white_moves={counts['white']} black_moves={counts['black']} "
                  f"result={result} final_game_over={board.is_game_over()} size={size}B")


def validate_invalid():
    print("== Invalid inputs")
    fen = (DATA / "invalid" / "invalid_fen.txt").read_text(encoding="utf-8").strip()
    try:
        chess.Board(fen)
        check(False, "invalid_fen.txt should raise ValueError")
    except ValueError as exc:
        check(True, f"invalid_fen.txt rejected by chess.Board(): {exc}")
    game = chess.pgn.read_game(io.StringIO((DATA / "invalid" / "invalid_game.pgn").read_text(encoding="utf-8")))
    errors = game.errors if game else ["no game"]
    check(bool(errors), f"invalid_game.pgn has parse errors: {[str(e) for e in errors][:2]}")
    check(game is None or not list(game.mainline_moves()), "invalid_game.pgn has no legal mainline moves")


def validate_job_files():
    print("== Job lists")
    expected = {"exp1_jobs.json": (10, 10), "mixed_jobs.json": (10, 10), "exp2_jobs.json": (0, 10),
                "invalid_jobs.json": (1, 1), "demo_jobs.json": (2, 1)}
    for name, (n_fen, n_pgn) in expected.items():
        jobs = json.loads((DATA / name).read_text(encoding="utf-8"))
        fen = [j for j in jobs if j["mode"] == "FEN"]
        pgn = [j for j in jobs if j["mode"] == "PGN"]
        refs_ok = all((DATA / j["file"]).is_file() for j in jobs if "file" in j)
        sides_ok = all(j.get("side") in ("white", "black") for j in pgn)
        no_side_on_fen = all("side" not in j for j in fen)
        check(len(fen) == n_fen and len(pgn) == n_pgn and refs_ok and sides_ok and no_side_on_fen,
              f"{name}: FEN={len(fen)} PGN={len(pgn)} files_exist={refs_ok} pgn_side_ok={sides_ok}")


def main():
    validate_fens()
    validate_pgns()
    validate_invalid()
    validate_job_files()
    print(f"\n{'ALL PASSED' if not failures else f'{len(failures)} FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
