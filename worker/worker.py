"""Worker：長輪詢 SQS → 條件式寫 DynamoDB → Stockfish 分析（執行計畫 3.3–3.6）。

環境變數：QUEUE_URL、TABLE_NAME、BUCKET、STOCKFISH_PATH（預設 stockfish）、WORKER_ID（選用）。
ReceiveMessage 刻意不指定 VisibilityTimeout，使用佇列預設值（實驗只改佇列設定）。
"""
import json
import logging
import os
import socket
import time
import urllib.request
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

import analysis

log = logging.getLogger("worker")


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def imds(path):
    """IMDSv2；失敗回傳 None（本機測試時沒有 metadata 服務）。"""
    try:
        req = urllib.request.Request("http://169.254.169.254/latest/api/token", method="PUT",
                                     headers={"X-aws-ec2-metadata-token-ttl-seconds": "300"})
        token = urllib.request.urlopen(req, timeout=2).read().decode()
        req = urllib.request.Request("http://169.254.169.254/latest/meta-data/" + path,
                                     headers={"X-aws-ec2-metadata-token": token})
        return urllib.request.urlopen(req, timeout=2).read().decode()
    except Exception:
        return None


def instance_id():
    return os.environ.get("WORKER_ID") or imds("instance-id") or socket.gethostname()


class Worker:
    def __init__(self, queue_url, table, bucket, stockfish_path, worker_id):
        self.queue_url, self.table, self.bucket = queue_url, table, bucket
        self.stockfish_path, self.worker_id = stockfish_path, worker_id
        self.sqs, self.ddb, self.s3 = boto3.client("sqs"), boto3.client("dynamodb"), boto3.client("s3")
        self.engine = None

    # ---------- DynamoDB 寫入規則（3.4） ----------
    def register(self):
        """寫 WORKER#<id>（T_boot）。開機初期 Endpoint / IAM 可能還沒就緒，所以重試。"""
        item = {"job_id": {"S": f"WORKER#{self.worker_id}"}, "started_at": {"S": now_iso()}}
        az = imds("placement/availability-zone")
        if az:
            item["az"] = {"S": az}
        while True:
            try:
                self.ddb.put_item(TableName=self.table, Item=item)
                log.info("registered worker %s (%s)", self.worker_id, az)
                return
            except Exception as exc:
                log.warning("register retry: %s", exc)
                time.sleep(2)

    def mark_running(self, job_id, receive_count):
        """回傳 True=可處理；False=已 DONE（或 Job 不存在）。"""
        attempt = {"M": {"worker_id": {"S": self.worker_id}, "started_at": {"S": now_iso()},
                         "receive_count": {"N": str(receive_count)}}}
        try:
            self.ddb.update_item(
                TableName=self.table, Key={"job_id": {"S": job_id}},
                UpdateExpression="SET #s = :r, attempts = list_append(if_not_exists(attempts, :e), :a)",
                ConditionExpression="attribute_exists(job_id) AND #s <> :d",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":r": {"S": "RUNNING"}, ":d": {"S": "DONE"},
                                           ":e": {"L": []}, ":a": {"L": [attempt]}})
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
            return False

    def job_exists(self, job_id):
        return "Item" in self.ddb.get_item(TableName=self.table, Key={"job_id": {"S": job_id}})

    def finish(self, job_id, status, result=None, error=None):
        """條件 status <> DONE。回傳 True=寫入成功；False=別人已先完成（dup_rejected +1）。"""
        sets = ["#s = :s", "finished_at = :t", "worker_id = :w"]
        values = {":s": {"S": status}, ":t": {"S": now_iso()}, ":w": {"S": self.worker_id},
                  ":d": {"S": "DONE"}}
        names = {"#s": "status"}
        if result is not None:
            sets.append("#r = :r"); names["#r"] = "result"; values[":r"] = {"S": json.dumps(result)}
        if error is not None:
            sets.append("#e = :e"); names["#e"] = "error"; values[":e"] = {"S": error}
        try:
            self.ddb.update_item(TableName=self.table, Key={"job_id": {"S": job_id}},
                                 UpdateExpression="SET " + ", ".join(sets),
                                 ConditionExpression="attribute_exists(job_id) AND #s <> :d",
                                 ExpressionAttributeNames=names, ExpressionAttributeValues=values)
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
            try:  # 資料列被清掉（reset_data）時沒有東西可計數，直接略過
                self.ddb.update_item(TableName=self.table, Key={"job_id": {"S": job_id}},
                                     UpdateExpression="ADD dup_rejected :one",
                                     ConditionExpression="attribute_exists(job_id)",
                                     ExpressionAttributeValues={":one": {"N": "1"}})
            except ClientError as exc2:
                if exc2.response["Error"]["Code"] != "ConditionalCheckFailedException":
                    raise
            return False

    # ---------- 訊息處理（3.5） ----------
    def delete(self, msg):
        try:
            self.sqs.delete_message(QueueUrl=self.queue_url, ReceiptHandle=msg["ReceiptHandle"])
        except ClientError as exc:  # receipt handle 過期（訊息已被別人接手）不影響結果
            log.warning("delete_message failed: %s", exc)

    def get_engine(self):
        if self.engine is None:
            self.engine = analysis.open_engine(self.stockfish_path)
        return self.engine

    def drop_engine(self):
        try:
            if self.engine:
                self.engine.quit()
        except Exception:
            pass
        self.engine = None

    def handle(self, msg):
        try:
            body = json.loads(msg["Body"])
            job_id, mode = body["job_id"], body["mode"]
            if mode not in ("FEN", "PGN") or not isinstance(job_id, str):
                raise ValueError("bad mode/job_id")
        except (ValueError, KeyError, TypeError) as exc:
            log.error("unparseable message, leaving for retry/DLQ: %s", exc)
            return  # 不刪除
        count = int(msg.get("Attributes", {}).get("ApproximateReceiveCount", "1"))
        t0 = time.monotonic()
        if not self.mark_running(job_id, count):
            if self.job_exists(job_id):
                log.info("job %s already DONE, deleting message", job_id)
                self.delete(msg)
            else:
                log.warning("job %s not in table, leaving message", job_id)
            return
        try:
            if mode == "FEN":
                result = analysis.analyze_fen(self.get_engine(), body["fen"])
            else:
                pgn = self.s3.get_object(Bucket=self.bucket, Key=body["s3_key"])["Body"].read().decode("utf-8")
                result = analysis.analyze_pgn(self.get_engine(), pgn, body["side"])
        except analysis.AnalysisError as exc:
            self.finish(job_id, "FAILED", error=str(exc))
            self.delete(msg)
            log.info("job %s FAILED (%s)", job_id, exc)
            return
        except Exception:
            self.drop_engine()
            raise  # 非預期錯誤：不刪除訊息，讓 SQS 重試
        ok = self.finish(job_id, "DONE", result=result)
        self.delete(msg)
        log.info("job %s %s in %.1fs (attempt %d)", job_id, "DONE" if ok else "DUPLICATE-REJECTED",
                 time.monotonic() - t0, count)

    def run(self):
        self.register()
        while True:
            try:
                resp = self.sqs.receive_message(QueueUrl=self.queue_url, MaxNumberOfMessages=1,
                                                WaitTimeSeconds=20, AttributeNames=["ApproximateReceiveCount"])
                for msg in resp.get("Messages", []):
                    try:
                        self.handle(msg)
                    except Exception:
                        log.exception("error while handling message")
            except Exception:
                log.exception("receive loop error")
                time.sleep(2)


def main():
    if os.environ.get("AWS_REGION") and not os.environ.get("AWS_DEFAULT_REGION"):
        os.environ["AWS_DEFAULT_REGION"] = os.environ["AWS_REGION"]  # boto3 只讀 AWS_DEFAULT_REGION
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    Worker(os.environ["QUEUE_URL"], os.environ["TABLE_NAME"], os.environ["BUCKET"],
           os.environ.get("STOCKFISH_PATH", "stockfish"), instance_id()).run()


if __name__ == "__main__":
    main()
