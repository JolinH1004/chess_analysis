"""本機 Mock HTTP API（組員 3 測試用，不是正式 Backend，不連線 AWS）。

模擬執行計畫 3.2 的端點，讓前端「正式 API 模式」與 submit_batch.py 可以在本機測試：
  GET  /health            → 200
  GET  /                  → frontend/index.html（同網域提供靜態檔，與正式部署方式相同）
  POST /jobs              → 202 {"job_id"} / 400 {"error"}
  GET  /jobs/{id}         → {job_id,status,created_at,finished_at,result,error} / 404

狀態依時間推進：PENDING → RUNNING → DONE。分析結果是假的（只列出 python-chess 算出的合法走法，
評分固定為假值），result 以 JSON 字串回傳，並附 "mock": true 欄位。只監聽 127.0.0.1。

用法：
  .venv/bin/python tests/mock_api_server.py --port 8000
  選項：--error-every N（每第 N 個 POST 回 500）、--drop-every N（每第 N 個 POST 不回應直接斷線，
        用來測 submit_batch 的 UNKNOWN 處理）、--fail-fen <fen>（該 FEN 的 Job 會變成 FAILED）
"""
import argparse
import io
import json
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    import chess
    import chess.pgn
except ImportError:  # 沒有 python-chess 時只做最基本檢查
    chess = None

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
PGN_MAX_BYTES = 100 * 1024
PENDING_S, RUNNING_S = 2.0, 3.0

jobs = {}
lock = threading.Lock()
post_counter = 0


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def validate(body):
    """回傳 (error 訊息或 None, 解析後資訊)。模仿 Backend 以 python-chess 驗證。"""
    if not isinstance(body, dict):
        return "request body must be a JSON object", None
    mode, text = body.get("mode"), body.get("input")
    if mode not in ("FEN", "PGN"):
        return "mode must be FEN or PGN", None
    if not isinstance(text, str) or not text.strip():
        return "input must not be empty", None
    if mode == "FEN":
        if "side" in body:
            return "FEN mode does not accept side", None
        if chess:
            try:
                board = chess.Board(text)
            except ValueError as exc:
                return f"Invalid FEN: {exc}", None
            if not board.is_valid():
                return f"Invalid FEN: {board.status()!r}", None
        return None, None
    if body.get("side") not in ("white", "black"):
        return "side must be white or black", None
    if len(text.encode("utf-8")) > PGN_MAX_BYTES:
        return "PGN exceeds 100 KB", None
    if chess:
        game = chess.pgn.read_game(io.StringIO(text))
        if game is None or game.errors or not list(game.mainline_moves()):
            detail = str(game.errors[0]) if game and game.errors else "no moves"
            return f"Invalid PGN: {detail}", None
        return None, game
    return None, None


def fake_result(job):
    body = job["body"]
    if body["mode"] == "FEN":
        board = chess.Board(body["input"]) if chess else None
        moves = list(board.legal_moves)[:3] if board else []
        best = []
        for rank, move in enumerate(moves, 1):
            entry = {"rank": rank, "move": move.uci(), "san": board.san(move), "pv": [move.uci()]}
            board.push(move)
            if board.is_checkmate():
                entry["mate"] = 1
            else:
                entry["score_cp"] = 40 - rank * 25
            board.pop()
            best.append(entry)
        return {"best_moves": best, "mock": True}
    game = job["game"]
    want_white = body["side"] == "white"
    out, board = [], game.board() if game else None
    if game:
        for move in game.mainline_moves():
            if board.turn == want_white and len(out) < 40:
                out.append({"ply": board.ply() + 1, "played": move.uci(),
                            "best": move.uci(), "score_cp": 0})
            board.push(move)
    return {"moves": out, "mock": True}


class Handler(SimpleHTTPRequestHandler):
    server_version = "MockChessAPI/1.0"

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(FRONTEND), **kw)

    def log_message(self, fmt, *args):
        if not self.server.quiet:
            super().log_message(fmt, *args)

    def send_json(self, status, data):
        raw = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def end_headers(self):
        if not self.path.startswith("/jobs"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        if self.path == "/health":
            return self.send_json(200, {"status": "ok"})
        m = re.fullmatch(r"/jobs/([^/?#]+)", self.path)
        if m:
            with lock:
                job = jobs.get(m.group(1))
            if not job:
                return self.send_json(404, {"error": "job not found"})
            elapsed = time.time() - job["created"]
            data = {"job_id": job["id"], "created_at": iso(job["created"])}
            if elapsed < PENDING_S:
                data["status"] = "PENDING"
            elif elapsed < PENDING_S + RUNNING_S:
                data["status"] = "RUNNING"
            else:
                data["finished_at"] = iso(job["created"] + PENDING_S + RUNNING_S)
                if self.server.fail_fen and job["body"].get("input", "").strip() == self.server.fail_fen:
                    data.update(status="FAILED", error="Stockfish reported no legal moves (mock)")
                else:
                    data.update(status="DONE", result=json.dumps(fake_result(job)))
            return self.send_json(200, data)
        if self.path.startswith("/jobs"):
            return self.send_json(404, {"error": "not found"})
        return super().do_GET()

    def do_POST(self):
        global post_counter
        if self.path != "/jobs":
            return self.send_json(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        with lock:
            post_counter += 1
            n = post_counter
        if self.server.drop_every and n % self.server.drop_every == 0:
            self.close_connection = True
            self.connection.shutdown(2)  # 已收到請求但不回應 → 用戶端無法確認結果
            return
        if self.server.error_every and n % self.server.error_every == 0:
            return self.send_json(500, {"error": "simulated internal error"})
        try:
            body = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return self.send_json(400, {"error": "request body is not valid JSON"})
        error, game = validate(body)
        if error:
            return self.send_json(400, {"error": error})
        job_id = str(uuid.uuid4())
        with lock:
            jobs[job_id] = {"id": job_id, "body": body, "game": game, "created": time.time()}
        return self.send_json(202, {"job_id": job_id})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--error-every", type=int, default=0)
    parser.add_argument("--drop-every", type=int, default=0)
    parser.add_argument("--fail-fen", default="",
                        help="jobs with exactly this FEN end as FAILED (default: none)")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.error_every, server.drop_every = args.error_every, args.drop_every
    server.fail_fen, server.quiet = args.fail_fen.strip(), args.quiet
    print(f"Mock API (NOT the real backend) on http://127.0.0.1:{args.port}  "
          f"python-chess={'yes' if chess else 'no'}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
