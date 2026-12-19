#!/usr/bin/env python3
"""實驗一用的暫時匯出腳本（組員 2）。組員 4 的正式 collect.py 到了就可以換掉；欄位刻意與計畫 3.9 相同。

讀取 DynamoDB `jobs` 表，輸出：
  <output>.csv          job_id,mode,status,created_at,finished_at,worker_id,attempts,dup_rejected,
                        last_attempt_started_at,first_receive_count_max   （attempts = 被接手次數）
  <output>_attempts.csv 每個 attempt 一列：job_id,n,worker_id,started_at,receive_count
  <output>_workers.csv  Worker 啟動紀錄：worker_id,started_at,az
  <output>_summary.csv  這一輪的摘要一列：完成率、平均嘗試次數、被殺任務的恢復延遲等
                        （T0 讀自 infra/logs/failures.csv，由 kill_worker.sh 寫入）
已存在的輸出檔不會覆寫。用法：
  python experiments/collect_exp1.py --output results/exp1_t30_r1 --timeout 30 --label exp1-vt30-r1
    --label    failures.csv 的 label 欄；不給就取「job_id 在這張表裡」的最後一筆
    --submitted-csv submit_batch.py 輸出的 CSV（要有 job_id 欄）：只匯出這些任務，送出了卻不在表裡的標 MISSING
               （跟 collect.py 的同名參數一樣；不給就匯出整張表，會混進舊任務）
    --failures failures.csv 路徑（預設 <repo>/infra/logs/failures.csv）
    --timeout  只是記錄在 summary 裡，方便之後合併四個 timeout
"""
import argparse
import csv
import sys
from datetime import datetime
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


def ts(x):
    """ISO 8601（結尾 Z）轉 datetime；空字串回 None。"""
    return datetime.fromisoformat(x.replace("Z", "+00:00")) if x else None


def read_kill(path, label, job_ids):
    """從 failures.csv 找這一輪的殺機紀錄。找不到回 None。"""
    p = Path(path)
    if not p.exists():
        return None
    with open(p, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if label:
        rows = [r for r in rows if r.get("label") == label]
    else:
        rows = [r for r in rows if r.get("job_id") in job_ids]
    return rows[-1] if rows else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", required=True, help="輸出檔名前綴，例如 results/exp1_t30_r1")
    ap.add_argument("--table", default="jobs")
    ap.add_argument("--region", default=None)
    ap.add_argument("--submitted-csv", type=Path, default=None)
    ap.add_argument("--label", default=None)
    ap.add_argument("--timeout", default="")
    ap.add_argument("--failures", default=str(Path(__file__).resolve().parent.parent / "infra" / "logs" / "failures.csv"))
    args = ap.parse_args()
    submitted = None
    if args.submitted_csv:
        with args.submitted_csv.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if "job_id" not in (reader.fieldnames or []):
                sys.exit("--submitted-csv must contain a job_id column")
            submitted = [r["job_id"].strip() for r in reader if r["job_id"].strip()]
        if not submitted or len(submitted) != len(set(submitted)):
            sys.exit("--submitted-csv is empty or has duplicate job_id")
    paths = {k: Path(f"{args.output}{suf}.csv") for k, suf in (("jobs", ""), ("att", "_attempts"), ("wk", "_workers"), ("sum", "_summary"))}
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
    missing = 0
    if submitted is not None:
        known = {r[0]: r for r in jobs}
        missing = sum(1 for j in submitted if j not in known)
        jobs = [known.get(j, [j, "", "MISSING", "", "", "", 0, "0", "", 0]) for j in submitted]
        keep = set(submitted)
        atts = [a for a in atts if a[0] in keep]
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
    if missing:
        print(f"警告：{missing} 個送出的任務在表裡找不到（標成 MISSING）")
    print(f"jobs={len(jobs)} DONE={done} ({done / len(jobs):.0%})" if jobs else "no jobs")

    # ---- 摘要與恢復延遲 ----
    by_id = {r[0]: r for r in jobs}
    kill = read_kill(args.failures, args.label, set(by_id))
    killed_id = kill["job_id"] if kill else ""
    t0 = ts(kill["t0_local"]) if kill else None
    retried = [r for r in jobs if r[6] > 1]
    first_att = after = None
    if killed_id in by_id and t0:
        times = [(ts(a[3]), a) for a in atts if a[0] == killed_id]
        before = [x for x in times if x[0] <= t0]
        later = [x for x in times if x[0] > t0]
        first_att = before[-1][1] if before else None   # 被殺前最後一次嘗試
        after = later[0][1] if later else None           # 被殺後第一次被接手
    kr = by_id.get(killed_id)
    fin = ts(kr[4]) if kr and kr[2] == "DONE" else None

    def sec(a, b):
        return f"{(a - b).total_seconds():.1f}" if a and b else ""

    summary = {
        "label": kill["label"] if kill else (args.label or ""),
        "timeout_s": args.timeout,
        "jobs": len(jobs), "done": done, "missing": missing,
        "done_rate": f"{done / len(jobs):.3f}" if jobs else "",
        "avg_attempts": f"{sum(r[6] for r in jobs) / len(jobs):.3f}" if jobs else "",
        "jobs_retried": len(retried),
        "jobs_retried_excl_killed": len([r for r in retried if r[0] != killed_id]),
        "dup_rejected_total": sum(int(r[7] or 0) for r in jobs),
        "killed_job_id": killed_id,
        "victim_instance": kill["instances"] if kill else "",
        "t0": kill["t0_local"] if kill else "",
        "attempt1_started_at": first_att[3] if first_att else "",
        "attempt2_started_at": after[3] if after else "",
        "elapsed_before_kill_s": sec(t0, ts(first_att[3]) if first_att else None),  # 被殺前已分析多久
        "pickup_expected_s": (f"{float(args.timeout) - (t0 - ts(first_att[3])).total_seconds():.1f}"
                              if args.timeout and t0 and first_att else ""),   # 預測：timeout − 已分析秒數
        "pickup_s": sec(ts(after[3]) if after else None, t0),    # 被殺到被另一台接手
        "rerun_s": sec(fin, ts(after[3]) if after else None),    # 接手到完成
        "recovery_s": sec(fin, t0),                              # 被殺到完成（主要指標）
    }
    if summary["pickup_s"] and summary["pickup_expected_s"]:
        summary["pickup_residual_s"] = f"{float(summary['pickup_s']) - float(summary['pickup_expected_s']):.1f}"
    else:
        summary["pickup_residual_s"] = ""   # 實測 − 預測；接近 0 代表 H2 的公式成立，明顯為正代表多了排隊或等 Worker
    with open(paths["sum"], "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(summary))
        w.writeheader()
        w.writerow(summary)
    print(f"{paths['sum']}: 1 row")
    if not kill:
        print("警告：failures.csv 找不到這一輪的殺機紀錄（recovery_s 留空）。檢查 --label 或 --failures。")
    elif killed_id not in by_id:
        print(f"警告：被殺的任務 {killed_id} 不在這張表裡，可能已被 reset_data 清掉。")
    elif not fin:
        print(f"被殺的任務 {killed_id} 狀態是 {kr[2]}，尚未恢復（recovery_s 留空）。")
    else:
        print(f"被殺任務 {killed_id}：被接手 {summary['pickup_s']} s、重做 {summary['rerun_s']} s、恢復 {summary['recovery_s']} s")


if __name__ == "__main__":
    main()
