"""web/validation.py 對組員 3 測試資料的檢查。"""
import json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
# 路徑可用環境變數指定（預設為 repo 內的位置）：WEB_DIR、WORKER_DIR、TEST_DATA_DIR、FRONTEND_DIR
def _dir(env, default):
    return Path(os.environ.get(env) or default).resolve()
WEB_DIR, WORKER_DIR = _dir("WEB_DIR", ROOT / "web"), _dir("WORKER_DIR", ROOT / "worker")
TD = _dir("TEST_DATA_DIR", ROOT / "experiments" / "test_data")
sys.path.insert(0, str(WEB_DIR))
from validation import validate_job, PGN_MAX_BYTES


def load(job):
    body = {"mode": job["mode"]}
    body["input"] = job["input"] if "input" in job else (TD / job["file"]).read_text(encoding="utf-8")
    if "side" in job: body["side"] = job["side"]
    return body

def test_valid_jobs():
    for name in ("exp1_jobs", "exp2_jobs", "mixed_jobs", "demo_jobs"):
        for job in json.loads((TD / f"{name}.json").read_text(encoding="utf-8")):
            assert validate_job(load(job)) is None, (name, job["id"])

def test_invalid_jobs():
    for job in json.loads((TD / "invalid_jobs.json").read_text(encoding="utf-8")):
        assert validate_job(load(job)), job["id"]

def test_edges():
    fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    assert validate_job({"mode": "FEN", "input": fen, "side": "white"}) is None  # side 被忽略
    assert validate_job({"mode": "PGN", "input": "1. e4 e5", "side": "x"})
    assert validate_job({"mode": "PGN", "input": "1. e4 e5", "side": "white"}) is None
    assert validate_job({"mode": "PGN", "input": "1. e4 e5\n\n[Event \"b\"]\n\n1. d4 d5", "side": "white"})  # 多盤
    assert validate_job({"mode": "PGN", "input": "1. e4 e5 " + " " * PGN_MAX_BYTES, "side": "white"})
    assert validate_job([]) and validate_job({"mode": "FEN", "input": ""})
