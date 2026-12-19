#!/usr/bin/env python3
"""把實驗一每一輪的輸出，整理成三個子實驗各一份「可以直接拿去畫圖」的正式資料（組員 2）。

讀取（--results，預設 <repo>/results）每一輪 exp1_round.sh 的輸出：
  exp1_t<timeout>_r<輪次>_summary.csv   exp1_t<timeout>_r<輪次>.csv   exp1_t<timeout>_r<輪次>_status.txt
只認這個精確的檔名格式，所以 *_recheck、*_loaded/ 之類的非正式資料不會被混進來。

輸出（--out，預設 <results>/exp1_final，已存在就拒絕覆蓋）：
  exp1_h1_completion.csv   子實驗 1（H1 任務不遺失）：每輪一列  完成率、MISSING、DLQ
  exp1_h2_recovery.csv     子實驗 2（H2 恢復延遲）  ：每輪一列  已分析秒數、預測/實測接手、重做、恢復、差
  exp1_h3_duplicates.csv   子實驗 3（H3 重複處理）  ：每輪一列  被重做的任務數、dup_rejected
  exp1_by_timeout.csv      每個 timeout 的平均與標準差（畫趨勢圖用）
  exp1_sources.csv         每一列用了哪些來源檔，方便回頭查證

用法：python experiments/aggregate_exp1.py [--results results] [--out results/exp1_final] [--clean-residual-s 10]
只用標準函式庫，不需要 AWS，下載 results/ 到自己電腦也能跑。
"""
import argparse
import csv
import re
import statistics
import sys
from pathlib import Path

NAME = re.compile(r"^exp1_t(\d+)_r(\d+)_summary\.csv$")


def read_rows(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def dlq_from_status(path):
    """status.txt 裡最後一個 'DLQ: N'；沒有檔案或找不到回 None。"""
    if not path.exists():
        return None
    hits = re.findall(r"DLQ:\s*(\d+)", path.read_text(encoding="utf-8", errors="replace"))
    return int(hits[-1]) if hits else None


def write(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:   # BOM：Excel 直接開不會亂碼
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"{path}: {len(rows)} rows")


def fmt(v, nd=3):
    return "" if v is None else (f"{v:.{nd}f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v))


def mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def sd(xs):
    xs = [x for x in xs if x is not None]
    return statistics.stdev(xs) if len(xs) >= 2 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", type=Path, default=Path(__file__).resolve().parent.parent / "results")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--clean-residual-s", type=float, default=10.0,
                    help="pickup_residual_s 超過這個秒數，就標記為『含排隊或等待』，不算乾淨的 H2 資料點（預設 10）")
    args = ap.parse_args()
    out = args.out or args.results / "exp1_final"
    if out.exists() and any(out.iterdir()):
        sys.exit(f"refusing to overwrite {out} (not empty)")
    out.mkdir(parents=True, exist_ok=True)

    rounds = []
    for p in sorted(args.results.glob("exp1_t*_r*_summary.csv")):
        m = NAME.match(p.name)
        if not m:
            continue
        rows = read_rows(p)
        if len(rows) != 1:
            print(f"跳過 {p.name}：應該恰好 1 列，實際 {len(rows)}")
            continue
        t, r = int(m.group(1)), int(m.group(2))
        prefix = args.results / f"exp1_t{t}_r{r}"
        rounds.append({"t": t, "r": r, "s": rows[0], "prefix": prefix})
    if not rounds:
        sys.exit(f"{args.results} 找不到 exp1_t<秒>_r<輪>_summary.csv")
    rounds.sort(key=lambda x: (x["t"], x["r"]))

    h1, h2, h3, src = [], [], [], []
    for x in rounds:
        s, t, r = x["s"], x["t"], x["r"]
        jobs_csv = Path(f"{x['prefix']}.csv")
        status_txt = Path(f"{x['prefix']}_status.txt")
        jobs = read_rows(jobs_csv) if jobs_csv.exists() else []
        killed = s.get("killed_job_id", "")
        dlq = dlq_from_status(status_txt)

        done, total = int(s["done"]), int(s["jobs"])
        missing = int(s.get("missing") or 0)
        h1.append([t, r, total, done, missing, s["done_rate"], fmt(dlq) if dlq is not None else "",
                   "yes" if (done == total and missing == 0 and dlq in (0, None)) else "no"])

        resid = num(s.get("pickup_residual_s"))
        clean = "" if resid is None else ("yes" if abs(resid) <= args.clean_residual_s else "no")
        h2.append([t, r, killed, s.get("victim_instance", ""), s.get("elapsed_before_kill_s", ""),
                   s.get("pickup_expected_s", ""), s.get("pickup_s", ""), s.get("rerun_s", ""),
                   s.get("recovery_s", ""), s.get("pickup_residual_s", ""), clean])

        pgn = [j for j in jobs if j.get("mode") == "PGN" and j.get("job_id") != killed]
        retried = [j for j in pgn if int(j.get("attempts") or 0) > 1]
        dupj = [j for j in pgn if int(j.get("dup_rejected") or 0) > 0]
        h3.append([t, r, len(pgn), len(retried), len(dupj), s.get("dup_rejected_total", ""),
                   fmt(len(retried) / len(pgn)) if pgn else "", s.get("avg_attempts", "")])
        src.append([t, r, jobs_csv.name if jobs_csv.exists() else "(缺)", f"exp1_t{t}_r{r}_summary.csv",
                    status_txt.name if status_txt.exists() else "(缺)"])

    write(out / "exp1_h1_completion.csv",
          ["timeout_s", "round", "jobs", "done", "missing", "done_rate", "dlq", "h1_ok"], h1)
    write(out / "exp1_h2_recovery.csv",
          ["timeout_s", "round", "killed_job_id", "victim_instance", "elapsed_before_kill_s", "pickup_expected_s",
           "pickup_s", "rerun_s", "recovery_s", "pickup_residual_s", "clean"], h2)
    write(out / "exp1_h3_duplicates.csv",
          ["timeout_s", "round", "pgn_jobs_excl_killed", "pgn_retried_excl_killed", "pgn_with_dup_rejected",
           "dup_rejected_total", "pgn_retry_rate", "avg_attempts"], h3)

    by = []
    for t in sorted({x["t"] for x in rounds}):
        idx = [i for i, x in enumerate(rounds) if x["t"] == t]
        rec = [num(h2[i][8]) for i in idx]
        pick = [num(h2[i][6]) for i in idx]
        res = [num(h2[i][9]) for i in idx]
        clean_rec = [num(h2[i][8]) for i in idx if h2[i][10] == "yes"]
        by.append([t, len(idx),
                   fmt(mean([num(h1[i][5]) for i in idx])), fmt(min(num(h1[i][5]) or 0 for i in idx)),
                   fmt(mean(rec), 1), fmt(sd(rec), 1), fmt(mean(pick), 1), fmt(mean(res), 1),
                   len(clean_rec), fmt(mean(clean_rec), 1), fmt(sd(clean_rec), 1),
                   fmt(mean([float(h3[i][5] or 0) for i in idx]), 2),
                   fmt(mean([num(h3[i][6]) for i in idx]), 3)])
    write(out / "exp1_by_timeout.csv",
          ["timeout_s", "rounds", "done_rate_mean", "done_rate_min", "recovery_s_mean", "recovery_s_sd",
           "pickup_s_mean", "pickup_residual_s_mean", "clean_rounds", "recovery_s_mean_clean",
           "recovery_s_sd_clean", "dup_rejected_mean", "pgn_retry_rate_mean"], by)
    write(out / "exp1_sources.csv", ["timeout_s", "round", "jobs_csv", "summary_csv", "status_txt"], src)

    for t in sorted({x["t"] for x in rounds}):
        n = sum(1 for x in rounds if x["t"] == t)
        if n != 3:
            print(f"注意：timeout {t} 秒有 {n} 輪（計畫是 3 輪）")
    bad = [f"t{h2[i][0]}_r{h2[i][1]}" for i in range(len(h2)) if h2[i][10] == "no"]
    if bad:
        print("注意：這些輪的接手時間比預測多出很多（可能含排隊或等待），H2 不要直接採用：", ", ".join(bad))
    missing_dlq = [f"t{h1[i][0]}_r{h1[i][1]}" for i in range(len(h1)) if h1[i][6] == ""]
    if missing_dlq:
        print("注意：這些輪沒有 DLQ 數量（缺 _status.txt）：", ", ".join(missing_dlq))


if __name__ == "__main__":
    main()
