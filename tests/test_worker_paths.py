"""Worker 的非正常路徑（moto 模擬 AWS，Stockfish 以替身取代）。
涵蓋：重複處理與 dup_rejected、已 DONE 的訊息、毒藥訊息→DLQ、將死局面 FAILED、
引擎崩潰後重啟、資料列被清掉後不重建、Job 不存在。"""
import json, os, sys, threading, time
from pathlib import Path

os.environ.update(AWS_ACCESS_KEY_ID="x", AWS_SECRET_ACCESS_KEY="x", AWS_DEFAULT_REGION="us-east-1")
sys.path.insert(0, str(Path(os.environ.get("WORKER_DIR") or Path(__file__).resolve().parent.parent / "worker").resolve()))  # WORKER_DIR 可指定

import boto3, pytest
from moto import mock_aws
import analysis, worker as wmod

MATE_FEN = "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3"  # 白方被將死


@pytest.fixture
def aws(monkeypatch):
    with mock_aws():
        sqs, ddb = boto3.client("sqs"), boto3.client("dynamodb")
        dlq = sqs.create_queue(QueueName="dlq")["QueueUrl"]
        dlq_arn = sqs.get_queue_attributes(QueueUrl=dlq, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
        q = sqs.create_queue(QueueName="q", Attributes={
            "VisibilityTimeout": "1",
            "RedrivePolicy": json.dumps({"deadLetterTargetArn": dlq_arn, "maxReceiveCount": "3"})})["QueueUrl"]
        ddb.create_table(TableName="jobs", KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
                         AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
        boto3.client("s3").create_bucket(Bucket="test-bucket")
        monkeypatch.setattr(wmod, "imds", lambda p: None)
        monkeypatch.setattr(analysis, "open_engine", lambda path: object())
        yield dict(sqs=sqs, ddb=ddb, q=q, dlq=dlq)


def new_worker(aws, wid):
    return wmod.Worker(aws["q"], "jobs", "test-bucket", "sf", wid)


def make_job(aws, job_id, mode="FEN", fen=MATE_FEN, send=True):
    aws["ddb"].put_item(TableName="jobs", Item={"job_id": {"S": job_id}, "status": {"S": "PENDING"},
                                                 "mode": {"S": mode}, "created_at": {"S": "t"}})
    if send:
        aws["sqs"].send_message(QueueUrl=aws["q"], MessageBody=json.dumps({"job_id": job_id, "mode": mode, "fen": fen}))


def item(aws, job_id):
    return aws["ddb"].get_item(TableName="jobs", Key={"job_id": {"S": job_id}}).get("Item")


def poll_once(w, wait=2):
    resp = w.sqs.receive_message(QueueUrl=w.queue_url, MaxNumberOfMessages=1, WaitTimeSeconds=wait,
                                 AttributeNames=["ApproximateReceiveCount"])
    for m in resp.get("Messages", []):
        w.handle(m)
    return bool(resp.get("Messages"))


def depth(aws, url):
    a = aws["sqs"].get_queue_attributes(QueueUrl=url, AttributeNames=["All"])["Attributes"]
    return int(a["ApproximateNumberOfMessages"]) + int(a["ApproximateNumberOfMessagesNotVisible"])


def test_duplicate_processing_counts_dup_rejected(aws, monkeypatch):
    """timeout(1s) < 分析時間(2.5s)：訊息重現、B 接手；A 先完成，B 被拒絕，結果只有一筆且來自 A。"""
    def slow(engine, fen):
        time.sleep(2.5); return {"best_moves": [], "by": threading.current_thread().name}
    monkeypatch.setattr(analysis, "analyze_fen", slow)
    make_job(aws, "j1", fen="x")
    a, b = new_worker(aws, "A"), new_worker(aws, "B")
    ta = threading.Thread(target=poll_once, args=(a,), name="A"); ta.start()
    time.sleep(1.5)  # 超過 visibility timeout，訊息重新可見
    tb = threading.Thread(target=poll_once, args=(b,), name="B"); tb.start()
    ta.join(); tb.join()
    it = item(aws, "j1")
    assert it["status"]["S"] == "DONE" and it["worker_id"]["S"] == "A"
    assert json.loads(it["result"]["S"])["by"] == "A"  # 第一個完成者的結果沒被覆蓋
    assert it["dup_rejected"]["N"] == "1"
    assert [x["M"]["worker_id"]["S"] for x in it["attempts"]["L"]] == ["A", "B"]
    assert [x["M"]["receive_count"]["N"] for x in it["attempts"]["L"]] == ["1", "2"]


def test_already_done_message_deleted_without_analysis(aws, monkeypatch):
    monkeypatch.setattr(analysis, "analyze_fen", lambda *a: pytest.fail("不應再分析"))
    make_job(aws, "j2")
    aws["ddb"].update_item(TableName="jobs", Key={"job_id": {"S": "j2"}}, UpdateExpression="SET #s = :d",
                           ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":d": {"S": "DONE"}})
    assert poll_once(new_worker(aws, "A"))
    assert depth(aws, aws["q"]) == 0
    assert "attempts" not in item(aws, "j2")


def test_checkmate_fen_marks_failed_and_deletes(aws):
    make_job(aws, "j3")
    assert poll_once(new_worker(aws, "A"))
    it = item(aws, "j3")
    assert it["status"]["S"] == "FAILED" and "no legal moves" in it["error"]["S"]
    assert it["worker_id"]["S"] == "A" and "finished_at" in it
    assert depth(aws, aws["q"]) == 0


def test_poison_message_not_deleted_then_dlq(aws):
    aws["sqs"].send_message(QueueUrl=aws["q"], MessageBody="this is not json")
    w = new_worker(aws, "A")
    for _ in range(3):  # 第 1～3 次接收：都不刪除
        assert poll_once(w, wait=3)
        time.sleep(1.2)
    assert not poll_once(w, wait=2)  # 第 4 次：已被移到 DLQ
    msgs = aws["sqs"].receive_message(QueueUrl=aws["dlq"], WaitTimeSeconds=1).get("Messages", [])
    assert [m["Body"] for m in msgs] == ["this is not json"]


def test_json_without_job_id_is_poison(aws):
    aws["sqs"].send_message(QueueUrl=aws["q"], MessageBody=json.dumps({"mode": "FEN"}))
    assert poll_once(new_worker(aws, "A"))
    assert depth(aws, aws["q"]) == 1  # 仍在佇列（暫時不可見），沒被刪


def test_engine_crash_keeps_message_and_restarts_engine(aws, monkeypatch):
    calls = {"open": 0, "n": 0}
    monkeypatch.setattr(analysis, "open_engine", lambda p: calls.__setitem__("open", calls["open"] + 1) or object())
    def flaky(engine, fen):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("engine died")
        return {"best_moves": []}
    monkeypatch.setattr(analysis, "analyze_fen", flaky)
    make_job(aws, "j4", fen="x")
    w = new_worker(aws, "A")
    with pytest.raises(RuntimeError):  # handle 把非預期錯誤往外拋，由 run() 的迴圈接住並記錄
        poll_once(w)
    assert item(aws, "j4")["status"]["S"] == "RUNNING" and depth(aws, aws["q"]) == 1
    time.sleep(1.2)
    assert poll_once(w)
    assert item(aws, "j4")["status"]["S"] == "DONE" and calls["open"] == 2  # 引擎重新開過
    assert len(item(aws, "j4")["attempts"]["L"]) == 2


def test_row_wiped_during_analysis_is_not_recreated(aws, monkeypatch):
    def wipe(engine, fen):
        aws["ddb"].delete_item(TableName="jobs", Key={"job_id": {"S": "j5"}})  # 模擬 reset_data.sh
        return {"best_moves": []}
    monkeypatch.setattr(analysis, "analyze_fen", wipe)
    make_job(aws, "j5", fen="x")
    poll_once(new_worker(aws, "A"))
    assert item(aws, "j5") is None
    assert depth(aws, aws["q"]) == 0


def test_job_missing_in_table_leaves_message(aws):
    aws["sqs"].send_message(QueueUrl=aws["q"], MessageBody=json.dumps({"job_id": "ghost", "mode": "FEN", "fen": "x"}))
    assert poll_once(new_worker(aws, "A"))
    assert item(aws, "ghost") is None and depth(aws, aws["q"]) == 1


def test_register_writes_worker_row(aws):
    new_worker(aws, "i-abc").register()
    assert item(aws, "WORKER#i-abc")["started_at"]["S"].endswith("Z")
