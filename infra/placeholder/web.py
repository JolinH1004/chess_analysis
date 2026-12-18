#!/usr/bin/env python3
"""
Placeholder web API for infrastructure testing (組員 1).

Not the real web app (that is 組員 2's web/). It exists so the ALB, the endpoints and the
whole "submit -> queue -> worker -> query" path can be tested before the real code is ready.
It implements spec 3.2 with light validation only (no python-chess):

  GET  /health          200 + instance id and AZ (also handy for the ALB failover test)
  GET  /                tiny status page
  POST /jobs            {"mode":"FEN","input":"<fen>"} or {"mode":"PGN","input":"...","side":"white|black"}
                        -> 202 {"job_id": ...}; bad input -> 400 {"error": ...}
  GET  /jobs/<job_id>   job record, 404 if missing

Uses only the Python standard library and the AWS CLI (preinstalled on Amazon Linux 2023).
Settings from /etc/web.env: QUEUE_URL, TABLE_NAME, BUCKET, AWS_REGION.
"""
import datetime
import json
import os
import subprocess
import tempfile
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

QUEUE_URL = os.environ["QUEUE_URL"]
TABLE = os.environ.get("TABLE_NAME", "jobs")
BUCKET = os.environ["BUCKET"]
REGION = os.environ.get("AWS_REGION", "us-east-1")
PORT = int(os.environ.get("PORT", "80"))
MAX_PGN_BYTES = 100 * 1024


def now():
    t = datetime.datetime.now(datetime.timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def imds(path):
    override = os.environ.get("FAKE_IMDS_" + path.replace("/", "_").replace("-", "_").upper())
    if override:  # local testing only
        return override
    try:
        req = urllib.request.Request(
            "http://169.254.169.254/latest/api/token", method="PUT",
            headers={"X-aws-ec2-metadata-token-ttl-seconds": "300"})
        token = urllib.request.urlopen(req, timeout=2).read().decode()
        req = urllib.request.Request(
            "http://169.254.169.254/latest/meta-data/" + path,
            headers={"X-aws-ec2-metadata-token": token})
        return urllib.request.urlopen(req, timeout=2).read().decode()
    except Exception:
        return "unknown"


INSTANCE_ID = imds("instance-id")
AZ = imds("placement/availability-zone")


class AwsError(Exception):
    pass


def aws(*args):
    proc = subprocess.run(["aws", *args, "--region", REGION, "--output", "json"],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise AwsError(proc.stderr.strip())
    out = proc.stdout.strip()
    return json.loads(out) if out else {}


def from_ddb(v):
    if "S" in v:
        return v["S"]
    if "N" in v:
        n = v["N"]
        return int(n) if n.lstrip("-").isdigit() else float(n)
    if "L" in v:
        return [from_ddb(x) for x in v["L"]]
    if "M" in v:
        return {k: from_ddb(x) for k, x in v["M"].items()}
    if "BOOL" in v:
        return v["BOOL"]
    return None


def validate(req):
    """Returns (mode, text, side) or raises ValueError with a message for the 400 body."""
    if not isinstance(req, dict):
        raise ValueError("body must be a JSON object")
    mode = req.get("mode")
    text = req.get("input")
    if mode not in ("FEN", "PGN"):
        raise ValueError("mode must be FEN or PGN")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("input is required")
    if mode == "FEN":
        fields = text.split()
        if len(fields) != 6 or fields[1] not in ("w", "b") or fields[0].count("/") != 7:
            raise ValueError("invalid FEN")
        return mode, text.strip(), None
    if len(text.encode()) > MAX_PGN_BYTES:
        raise ValueError("PGN larger than 100 KB")
    side = req.get("side")
    if side not in ("white", "black"):
        raise ValueError("side must be white or black for PGN")
    if "1." not in text:
        raise ValueError("invalid PGN")
    return mode, text, side


def create_job(mode, text, side):
    job_id = str(uuid.uuid4())
    if mode == "PGN":
        s3_key = f"pgn/{job_id}.pgn"
        with tempfile.NamedTemporaryFile("w", suffix=".pgn", delete=False) as f:
            f.write(text)
            path = f.name
        try:
            aws("s3api", "put-object", "--bucket", BUCKET, "--key", s3_key, "--body", path)
        finally:
            os.unlink(path)
        message = {"job_id": job_id, "mode": "PGN", "side": side, "s3_key": s3_key}
    else:
        message = {"job_id": job_id, "mode": "FEN", "fen": text}

    item = {"job_id": {"S": job_id}, "status": {"S": "PENDING"},
            "mode": {"S": mode}, "created_at": {"S": now()}}
    if side:
        item["side"] = {"S": side}
    aws("dynamodb", "put-item", "--table-name", TABLE, "--item", json.dumps(item),
        "--condition-expression", "attribute_not_exists(job_id)")
    aws("sqs", "send-message", "--queue-url", QUEUE_URL, "--message-body", json.dumps(message))
    return job_id


def get_job(job_id):
    resp = aws("dynamodb", "get-item", "--table-name", TABLE,
               "--key", json.dumps({"job_id": {"S": job_id}}), "--consistent-read")
    if "Item" not in resp:
        return None
    raw = {k: from_ddb(v) for k, v in resp["Item"].items()}
    out = {k: raw[k] for k in ("job_id", "status", "created_at", "finished_at", "error") if k in raw}
    if "result" in raw:
        try:
            out["result"] = json.loads(raw["result"])
        except (TypeError, ValueError):
            out["result"] = raw["result"]
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "stockfish-placeholder/1.0"

    def send_json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            return self.send_json(200, {"status": "ok", "instance_id": INSTANCE_ID, "az": AZ})
        if self.path == "/":
            html = (f"<html><body><h1>Stockfish placeholder web</h1>"
                    f"<p>instance {INSTANCE_ID} in {AZ}</p>"
                    f"<p>POST /jobs, GET /jobs/&lt;id&gt;</p></body></html>").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            return self.wfile.write(html)
        if self.path.startswith("/jobs/"):
            job_id = self.path[len("/jobs/"):]
            try:
                job = get_job(job_id)
            except AwsError as e:
                return self.send_json(500, {"error": str(e)[:300]})
            if job is None:
                return self.send_json(404, {"error": "job not found"})
            return self.send_json(200, job)
        return self.send_json(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/jobs":
            return self.send_json(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_PGN_BYTES + 4096:
            return self.send_json(400, {"error": "request too large"})
        try:
            req = json.loads(self.rfile.read(length) or b"null")
            mode, text, side = validate(req)
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})
        try:
            job_id = create_job(mode, text, side)
        except AwsError as e:
            return self.send_json(500, {"error": str(e)[:300]})
        return self.send_json(202, {"job_id": job_id})

    def log_message(self, fmt, *args):
        if self.path != "/health":  # keep journald readable; ALB checks every 10 s
            super().log_message(fmt, *args)


if __name__ == "__main__":
    print(f"placeholder web on :{PORT} ({INSTANCE_ID}, {AZ})", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
