#!/usr/bin/env python3
"""實驗一用的暫時匯出腳本（組員 2）。組員 4 的正式 collect.py 到了就可以換掉；欄位刻意與計畫 3.9 相同。

讀取 DynamoDB `jobs` 表，輸出：
  <output>.csv          job_id,mode,status,created_at,finished_at,worker_id,attempts,dup_rejected,
                        last_attempt_started_at,first_receive_count_max   （attempts = 被接手次數）
  <output>_attempts.csv 每個 attempt 一列：job_id,n,worker_id,started_at,receive_count
  <output>_workers.csv  Worker 啟動紀錄：worker_id,started_at,az
已存在的輸出檔不會覆寫。用法：
  python experiments/collect_exp1.py --output results/exp1_t30_r1 [--table jobs] [--region us-east-1]
"""
import argparse
import csv
import sys
from pathlib import Path

import boto3


def scan_all(ddb, table):
    kwargs = {"TableName": table, "ConsistentRead": True}
    while True:
        resp = ddb.scan(**kwargs)
        yield from resp["Items"]
        if "LastEvaluatedKey" not in resp:
            return
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


def s(item, key):
    return item.get(key, {}).get("S", "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", required=True, help="輸出檔名前綴，例如 results/exp1_t30_r1")
    ap.add_argument("--table", default="jobs")
    ap.add_argument("--region", default=None)
    args = ap.parse_args()
    paths = {k: Path(f"{args.output}{suf}.csv") for k, suf in (("jobs", ""), ("att", "_attempts"), ("wk", "_workers"))}
    for p in paths.values():
        if p.exists():
            sys.exit(f"refusing to overwrite {p}")
        p.parent.mkdir(parents=True, exist_ok=True)

    ddb = boto3.client("dynamodb", region_name=args.region)
    jobs, atts, workers = [], [], []
    for it in scan_all(ddb, args.table):
        jid = it["job_id"]["S"]
        if jid.startswith("WORKER#"):
            workers.append([jid[7:], s(it, "started_at"), s(it, "az")])
            continue
        attempts = [a["M"] for a in it.get("attempts", {}).get("L", [])]
        for n, a in enumerate(attempts, 1):
            atts.append([jid, n, a["worker_id"]["S"], a["started_at"]["S"], a.get("receive_count", {}).get("N", "")])
        jobs.append([jid, s(it, "mode"), s(it, "status"), s(it, "created_at"), s(it, "finished_at"),
                     s(it, "worker_id"), len(attempts), it.get("dup_rejected", {}).get("N", "0"),
                     attempts[-1]["started_at"]["S"] if attempts else "",
                     max((int(a.get("receive_count", {}).get("N", "0")) for a in attempts), default=0)])
    jobs.sort(key=lambda r: r[3])
    for key, header, rows in (
        ("jobs", "job_id,mode,status,created_at,finished_at,worker_id,attempts,dup_rejected,last_attempt_started_at,max_receive_count", jobs),
        ("att", "job_id,n,worker_id,started_at,receive_count", atts),
        ("wk", "worker_id,started_at,az", sorted(workers, key=lambda r: r[1])),
    ):
        with open(paths[key], "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header.split(","))
            w.writerows(rows)
        print(f"{paths[key]}: {len(rows)} rows")
    done = sum(1 for r in jobs if r[2] == "DONE")
    print(f"jobs={len(jobs)} DONE={done} ({done / len(jobs):.0%})" if jobs else "no jobs")


if __name__ == "__main__":
    main()
