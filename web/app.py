"""Web API（Flask）。端點見執行計畫 3.2。

環境變數：QUEUE_URL、TABLE_NAME、BUCKET、FRONTEND_DIR（預設 ../frontend）。
本機測試可設 AWS_ENDPOINT_URL 指向 moto server（boto3 會自動套用）。
"""
import json
import mimetypes
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

import boto3
from botocore.exceptions import ClientError
from flask import Flask, jsonify, request

from validation import validate_job

mimetypes.add_type("text/javascript", ".js")  # Windows 登錄檔可能把 .js 對到 text/plain
mimetypes.add_type("text/javascript", ".mjs")

if os.environ.get("AWS_REGION") and not os.environ.get("AWS_DEFAULT_REGION"):
    os.environ["AWS_DEFAULT_REGION"] = os.environ["AWS_REGION"]  # boto3 只讀 AWS_DEFAULT_REGION

_HERE = Path(__file__).resolve().parent
# 部署在 /opt/web/（frontend 在旁邊）或在 repo 裡（frontend 在上一層）都能找到
FRONTEND_DIR = os.environ.get("FRONTEND_DIR") or str(
    _HERE / "frontend" if (_HERE / "frontend").is_dir() else _HERE.parent / "frontend")
PUBLIC_FIELDS = ("job_id", "status", "created_at", "finished_at", "result", "error")

app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path="")
_clients = {}


def cfg(name):
    return os.environ[name]


def aws(service):
    if service not in _clients:
        _clients[service] = boto3.client(service)
    return _clients[service]


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def err(status, message):
    resp = jsonify({"error": message})
    resp.status_code = status
    return resp


@app.after_request
def no_store(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/health")
def health():
    return jsonify({"status": "ok"})


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.post("/jobs")
def create_job():
    body = request.get_json(silent=True, force=True)
    if body is None:
        return err(400, "request body is not valid JSON")
    error = validate_job(body)
    if error:
        return err(400, error)

    job_id = str(uuid.uuid4())
    mode = body["mode"]
    item = {"job_id": job_id, "status": "PENDING", "mode": mode, "created_at": now_iso()}
    if mode == "FEN":
        message = {"job_id": job_id, "mode": "FEN", "fen": body["input"].strip()}
    else:
        key = f"pgn/{job_id}.pgn"
        item["side"] = body["side"]
        message = {"job_id": job_id, "mode": "PGN", "side": body["side"], "s3_key": key}
    try:
        if mode == "PGN":
            aws("s3").put_object(Bucket=cfg("BUCKET"), Key=key, Body=body["input"].encode("utf-8"))
        aws("dynamodb").put_item(
            TableName=cfg("TABLE_NAME"),
            Item={k: {"S": v} for k, v in item.items()},
            ConditionExpression="attribute_not_exists(job_id)",
        )
        try:
            aws("sqs").send_message(QueueUrl=cfg("QUEUE_URL"), MessageBody=json.dumps(message))
        except ClientError:
            # 已建立 Job 但送不進佇列：標記 FAILED，避免永遠停在 PENDING
            aws("dynamodb").update_item(
                TableName=cfg("TABLE_NAME"), Key={"job_id": {"S": job_id}},
                UpdateExpression="SET #s = :f, #e = :m, finished_at = :t",
                ExpressionAttributeNames={"#s": "status", "#e": "error"},
                ExpressionAttributeValues={":f": {"S": "FAILED"}, ":m": {"S": "could not enqueue job"},
                                           ":t": {"S": now_iso()}})
            raise
    except ClientError as exc:
        app.logger.error("create_job failed: %s", exc)
        return err(500, "internal error")
    return jsonify({"job_id": job_id}), 202


@app.get("/jobs/<job_id>")
def get_job(job_id):
    if job_id.startswith("WORKER#"):
        return err(404, "job not found")
    try:
        resp = aws("dynamodb").get_item(TableName=cfg("TABLE_NAME"), Key={"job_id": {"S": job_id}},
                                       ConsistentRead=True)
    except ClientError as exc:
        app.logger.error("get_job failed: %s", exc)
        return err(500, "internal error")
    item = resp.get("Item")
    if not item:
        return err(404, "job not found")
    out = {k: item[k]["S"] for k in PUBLIC_FIELDS if k in item}
    return jsonify(out)


if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", "8000")), threaded=True)
