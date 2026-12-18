#!/usr/bin/env python3
"""
Placeholder worker for infrastructure testing (組員 1).

It is NOT the real Stockfish worker (that is 組員 2's worker/). It runs on a plain
Amazon Linux 2023 instance in a private subnet with no internet, using only the Python
standard library and the preinstalled AWS CLI v2, and it follows the shared spec exactly:

  * spec 3.3  long polling, no VisibilityTimeout on ReceiveMessage (queue default applies)
  * spec 3.4  WORKER#<instance-id> start record; conditional RUNNING / DONE writes;
              attempts list; dup_rejected counter on a rejected duplicate finish
  * spec 3.5  unparsable message -> do NOT delete (SQS retries, then DLQ);
              expected failure -> FAILED + error, delete; success -> DONE, then delete
  * spec 3.6  "analysis" is a sleep: FEN 3 s, PGN 40 s (> 30 s, needed for experiment 1)

So experiments 1 and 2 can already be rehearsed end to end before Stockfish is ready.
Settings come from /etc/worker.env via systemd (QUEUE_URL, TABLE_NAME, BUCKET, AWS_REGION).
Optional overrides: FEN_SECONDS, PGN_SECONDS.
"""
import datetime
import json
import os
import subprocess
import sys
import time
import urllib.request

QUEUE_URL = os.environ["QUEUE_URL"]
TABLE = os.environ.get("TABLE_NAME", "jobs")
BUCKET = os.environ.get("BUCKET", "")
REGION = os.environ.get("AWS_REGION", "us-east-1")
FEN_SECONDS = float(os.environ.get("FEN_SECONDS", "3"))
PGN_SECONDS = float(os.environ.get("PGN_SECONDS", "40"))


class AwsError(Exception):
    pass


class ConditionFailed(AwsError):
    pass


def log(*parts):
    print(now(), *parts, flush=True)


def now():
    """ISO 8601, UTC, milliseconds (spec 3.1)."""
    t = datetime.datetime.now(datetime.timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def imds(path):
    override = os.environ.get("FAKE_IMDS_" + path.replace("/", "_").replace("-", "_").upper())
    if override:  # local testing only
        return override
    req = urllib.request.Request(
        "http://169.254.169.254/latest/api/token",
        method="PUT",
        headers={"X-aws-ec2-metadata-token-ttl-seconds": "300"},
    )
    token = urllib.request.urlopen(req, timeout=2).read().decode()
    req = urllib.request.Request(
        "http://169.254.169.254/latest/meta-data/" + path,
        headers={"X-aws-ec2-metadata-token": token},
    )
    return urllib.request.urlopen(req, timeout=2).read().decode()


def aws(*args):
    proc = subprocess.run(
        ["aws", *args, "--region", REGION, "--output", "json"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        err = proc.stderr.strip()
        if "ConditionalCheckFailed" in err:
            raise ConditionFailed(err)
        raise AwsError(err)
    out = proc.stdout.strip()
    return json.loads(out) if out else {}


def ddb_update(job_id, expr, names, values, condition=None):
    args = [
        "dynamodb", "update-item",
        "--table-name", TABLE,
        "--key", json.dumps({"job_id": {"S": job_id}}),
        "--update-expression", expr,
        "--expression-attribute-names", json.dumps(names),
        "--expression-attribute-values", json.dumps(values),
    ]
    if condition:
        args += ["--condition-expression", condition]
    return aws(*args)


# attribute_exists(job_id): never create a row for a job the Web did not create
# (e.g. a late finish after reset_data.sh wiped the table).
NOT_DONE = "attribute_exists(job_id) AND (attribute_not_exists(#s) OR #s <> :done)"


def mark_running(job_id, worker_id, receive_count):
    attempt = {"M": {
        "worker_id": {"S": worker_id},
        "started_at": {"S": now()},
        "receive_count": {"N": str(receive_count)},
    }}
    ddb_update(
        job_id,
        "SET #s = :running, #a = list_append(if_not_exists(#a, :empty), :att)",
        {"#s": "status", "#a": "attempts"},
        {":running": {"S": "RUNNING"}, ":done": {"S": "DONE"},
         ":empty": {"L": []}, ":att": {"L": [attempt]}},
        NOT_DONE,
    )


def mark_done(job_id, worker_id, result):
    ddb_update(
        job_id,
        "SET #s = :done, #r = :r, #f = :f, #w = :w",
        {"#s": "status", "#r": "result", "#f": "finished_at", "#w": "worker_id"},
        {":done": {"S": "DONE"}, ":r": {"S": json.dumps(result)},
         ":f": {"S": now()}, ":w": {"S": worker_id}},
        NOT_DONE,
    )


def mark_failed(job_id, worker_id, error):
    ddb_update(
        job_id,
        "SET #s = :failed, #e = :e, #f = :f, #w = :w",
        {"#s": "status", "#e": "error", "#f": "finished_at", "#w": "worker_id"},
        {":failed": {"S": "FAILED"}, ":done": {"S": "DONE"}, ":e": {"S": error},
         ":f": {"S": now()}, ":w": {"S": worker_id}},
        NOT_DONE,
    )


def add_dup_rejected(job_id):
    try:
        ddb_update(job_id, "ADD #d :one", {"#d": "dup_rejected"}, {":one": {"N": "1"}},
                   "attribute_exists(job_id)")
    except ConditionFailed:
        pass


def delete_message(receipt):
    aws("sqs", "delete-message", "--queue-url", QUEUE_URL, "--receipt-handle", receipt)


def register_worker(worker_id, az):
    """spec 3.4: WORKER#<instance-id> row, used as T_boot in experiment 2."""
    item = {
        "job_id": {"S": f"WORKER#{worker_id}"},
        "started_at": {"S": now()},
        "az": {"S": az},
        "worker_kind": {"S": "placeholder"},
    }
    while True:
        try:
            aws("dynamodb", "put-item", "--table-name", TABLE, "--item", json.dumps(item))
            log("registered", worker_id, az)
            return
        except AwsError as e:  # endpoints or IAM not ready yet right after boot
            log("register retry:", e)
            time.sleep(2)


def process(msg, worker_id):
    receipt = msg["ReceiptHandle"]
    receive_count = int(msg.get("Attributes", {}).get("ApproximateReceiveCount", "1"))

    try:
        body = json.loads(msg["Body"])
        job_id = body["job_id"]
        mode = body["mode"]
    except (ValueError, KeyError, TypeError) as e:
        # spec 3.5: poison message -> leave it; after 3 receives SQS moves it to the DLQ
        log("unparsable message, not deleting:", repr(msg.get("Body"))[:200], e)
        return

    log("received", job_id, mode, "receive_count=", receive_count)
    try:
        mark_running(job_id, worker_id, receive_count)
    except ConditionFailed:
        log("already DONE, dropping", job_id)
        delete_message(receipt)
        return

    if mode == "PGN":
        key = body.get("s3_key", "")
        try:
            aws("s3api", "head-object", "--bucket", BUCKET, "--key", key)
        except AwsError as e:
            log("PGN object missing:", key, e)
            try:
                mark_failed(job_id, worker_id, f"PGN not found in S3: {key}")
            except ConditionFailed:
                pass
            delete_message(receipt)
            return
        time.sleep(PGN_SECONDS)
        result = {"moves": [], "placeholder": True, "side": body.get("side")}
    elif mode == "FEN":
        time.sleep(FEN_SECONDS)
        result = {"best_moves": [], "placeholder": True}
    else:
        try:
            mark_failed(job_id, worker_id, f"unknown mode: {mode}")
        except ConditionFailed:
            pass
        delete_message(receipt)
        return

    try:
        mark_done(job_id, worker_id, result)
        log("DONE", job_id)
    except ConditionFailed:
        add_dup_rejected(job_id)
        log("duplicate finish rejected", job_id)
    delete_message(receipt)  # only after the DONE write (spec 3.5)


def main():
    worker_id = imds("instance-id")
    az = imds("placement/availability-zone")
    log("placeholder worker starting", worker_id, az, "queue", QUEUE_URL)
    register_worker(worker_id, az)
    while True:
        try:
            resp = aws(
                "sqs", "receive-message",
                "--queue-url", QUEUE_URL,
                "--max-number-of-messages", "1",
                "--wait-time-seconds", "20",
                "--attribute-names", "All",
            )
        except AwsError as e:
            log("receive error:", e)
            time.sleep(2)
            continue
        for msg in resp.get("Messages", []):
            try:
                process(msg, worker_id)
            except AwsError as e:
                # unexpected AWS error: do not delete, let SQS redeliver
                log("processing error, message left in queue:", e)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
