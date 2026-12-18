"""以規格參數（FEN 3s×multipv3、PGN 每步 1s、最多 40 步）量測 analysis 實際耗時。
用法：python tests/measure_timing.py [stockfish 路徑]   （或設 STOCKFISH_PATH）
路徑環境變數：WORKER_DIR、TEST_DATA_DIR"""
import json, os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
# 路徑可用環境變數指定（預設為 repo 內的位置）：WEB_DIR、WORKER_DIR、TEST_DATA_DIR、FRONTEND_DIR
def _dir(env, default):
    return Path(os.environ.get(env) or default).resolve()
WEB_DIR, WORKER_DIR = _dir("WEB_DIR", ROOT / "web"), _dir("WORKER_DIR", ROOT / "worker")
TD = _dir("TEST_DATA_DIR", ROOT / "experiments" / "test_data")
sys.path.insert(0, str(WORKER_DIR))
import analysis
eng = analysis.open_engine(sys.argv[1] if len(sys.argv) > 1 else os.environ["STOCKFISH_PATH"])
print("FEN_TIME", analysis.FEN_TIME, "PGN_TIME", analysis.PGN_TIME, "MAX", analysis.PGN_MAX_MOVES)
jobs = json.loads((TD / "exp1_jobs.json").read_text(encoding="utf-8"))
fens = [j for j in jobs if j["mode"] == "FEN"][:3]
pgns = [j for j in jobs if j["mode"] == "PGN"][:3]
for j in fens:
    t = time.monotonic(); analysis.analyze_fen(eng, j["input"]); print(j["id"], f"{time.monotonic()-t:.2f}s")
for j in pgns:
    t = time.monotonic(); r = analysis.analyze_pgn(eng, (TD / j["file"]).read_text(encoding="utf-8"), j["side"])
    print(j["id"], f"{time.monotonic()-t:.2f}s", len(r["moves"]), "moves")
eng.quit()
