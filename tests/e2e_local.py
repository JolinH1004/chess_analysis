"""本機端對端：moto server（SQS/DynamoDB/S3）+ 真的 Web + 真的 Worker + 真的 Stockfish。
用法：python tests/e2e_local.py [stockfish 路徑] [前端資料夾]
路徑可用環境變數指定：STOCKFISH_PATH、FRONTEND_DIR、WEB_DIR、WORKER_DIR、TEST_DATA_DIR
縮短分析時間（FEN 0.3s、PGN 每步 0.1s、最多 8 步）以便快速跑完；完整時間請另行量測。"""
import json, os, subprocess, sys, time
from pathlib import Path
import boto3, requests

ROOT = Path(__file__).resolve().parent.parent
# 路徑可用環境變數指定（預設為 repo 內的位置）：WEB_DIR、WORKER_DIR、TEST_DATA_DIR、FRONTEND_DIR
def _dir(env, default):
    return Path(os.environ.get(env) or default).resolve()
WEB_DIR, WORKER_DIR = _dir("WEB_DIR", ROOT / "web"), _dir("WORKER_DIR", ROOT / "worker")
TD = _dir("TEST_DATA_DIR", ROOT / "experiments" / "test_data")
SF = sys.argv[1] if len(sys.argv) > 1 else os.environ["STOCKFISH_PATH"]
FRONT = sys.argv[2] if len(sys.argv) > 2 else str(_dir("FRONTEND_DIR", ROOT / "frontend"))
EP = "http://127.0.0.1:5055"
env = dict(os.environ, AWS_ENDPOINT_URL=EP, AWS_ACCESS_KEY_ID="x", AWS_SECRET_ACCESS_KEY="x",
           AWS_DEFAULT_REGION="us-east-1", TABLE_NAME="jobs", BUCKET="test-bucket",
           STOCKFISH_PATH=SF, FRONTEND_DIR=FRONT, PORT="8055", FEN_TIME="0.3", PGN_TIME="0.1", PGN_MAX_MOVES="8")
procs = []
def spawn(args, **kw):
    p = subprocess.Popen(args, env=env, **kw); procs.append(p); return p
try:
    spawn([sys.executable, "-m", "moto.server", "-p", "5055"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try: requests.get(EP, timeout=1); break
        except Exception: time.sleep(0.2)
    os.environ.update({k: env[k] for k in ("AWS_ENDPOINT_URL", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_DEFAULT_REGION")})
    sqs, ddb, s3 = boto3.client("sqs"), boto3.client("dynamodb"), boto3.client("s3")
    env["QUEUE_URL"] = sqs.create_queue(QueueName="stockfish-jobs", Attributes={"VisibilityTimeout": "60"})["QueueUrl"]
    ddb.create_table(TableName="jobs", KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
                     AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
    s3.create_bucket(Bucket="test-bucket")
    spawn([sys.executable, str(WEB_DIR / "app.py")], cwd=str(WEB_DIR))
    spawn([sys.executable, str(WORKER_DIR / "worker.py")], cwd=str(WORKER_DIR))
    base = "http://127.0.0.1:8055"
    for _ in range(50):
        try: requests.get(base + "/health", timeout=1); break
        except Exception: time.sleep(0.2)

    def body(job): return {"mode": job["mode"], **({"input": job["input"]} if "input" in job else {"input": (TD / job["file"]).read_text(encoding="utf-8")}), **({"side": job["side"]} if "side" in job else {})}
    jobs = json.loads((TD / "exp1_jobs.json").read_text(encoding="utf-8"))[:6]
    ids = []
    for j in jobs:
        r = requests.post(base + "/jobs", json=body(j)); assert r.status_code == 202, r.text; ids.append(r.json()["job_id"])
    for j in json.loads((TD / "invalid_jobs.json").read_text(encoding="utf-8")):
        r = requests.post(base + "/jobs", json=body(j)); assert r.status_code == 400, r.text; print("400 OK:", r.json()["error"][:60])
    assert requests.get(base + "/jobs/nope").status_code == 404
    deadline = time.time() + 120
    while time.time() < deadline:
        got = [requests.get(f"{base}/jobs/{i}").json() for i in ids]
        if all(g["status"] in ("DONE", "FAILED") for g in got): break
        time.sleep(1)
    for g in got:
        print(g["job_id"][:8], g["status"], str(g.get("result", g.get("error")))[:90])
    assert all(g["status"] == "DONE" for g in got)
    item = ddb.get_item(TableName="jobs", Key={"job_id": {"S": ids[0]}})["Item"]
    print("attempts:", len(item["attempts"]["L"]), "| worker_id:", item["worker_id"]["S"])
    assert any(k["job_id"]["S"].startswith("WORKER#") for k in ddb.scan(TableName="jobs")["Items"])
    r = requests.get(base + "/app.js"); print("app.js content-type:", r.headers["Content-Type"]); assert "javascript" in r.headers["Content-Type"]
    assert requests.get(base + "/").status_code == 200
    print("E2E PASS")
finally:
    for p in procs: p.terminate()
