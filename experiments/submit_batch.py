"""Batch-submit chess analysis jobs to POST /jobs and record job IDs (組員 3).

Reads a JSON list of jobs, submits each one exactly once through the public
API (POST {api-url}/jobs), and writes a CSV with the columns
`job_id,submit_time` (ISO 8601, UTC, milliseconds, e.g. 2026-12-20T03:15:42.123Z).

Job list format (see experiments/test_data/*.json):
  [{"mode": "FEN", "input": "<fen>"},
   {"mode": "PGN", "file": "pgn/long_game_01.pgn", "side": "white"}]
  "file" paths are relative to the JSON file. "id" fields are optional labels.

Safety rules:
  - A POST is never retried. If the outcome is unknown (timeout, connection
    dropped after sending) it is logged as UNKNOWN, so no duplicate job is created.
  - A failed submission is logged and the batch continues.
  - Only the HTTP API is used; SQS / DynamoDB are never touched.
"""
import argparse
import csv
import json
import math
import socket
import sys
import time
from datetime import datetime, timezone
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from pathlib import Path
from urllib.parse import urlsplit

EXAMPLES = """examples:
  # 實驗一：10 短 FEN + 10 長 PGN
  python experiments/submit_batch.py --api-url http://<ALB-DNS> \\
      --input experiments/test_data/exp1_jobs.json --interval 0.5 --output exp1_run1.csv
  # 實驗二：10 長 PGN
  python experiments/submit_batch.py --api-url http://<ALB-DNS> \\
      --input experiments/test_data/exp2_jobs.json --output exp2_A_S1_run1.csv
  # 本機 Mock API 測試
  python tests/mock_api_server.py --port 8000 &
  python experiments/submit_batch.py --api-url http://localhost:8000 \\
      --input experiments/test_data/mixed_jobs.json --count 20 --interval 0.5 --output submissions.csv
"""


class Unknown(Exception):
    """The request may have reached the server; the outcome is unknown."""


class Rejected(Exception):
    """The server answered, but did not accept the job."""


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def read_jobs(path):
    entries = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(entries, list) or not entries:
        raise ValueError("input must be a non-empty JSON array")
    jobs = []
    for n, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            raise ValueError(f"entry #{n} is not an object")
        mode = entry.get("mode")
        if mode not in ("FEN", "PGN"):
            raise ValueError(f"entry #{n}: mode must be FEN or PGN")
        if "file" in entry:
            content = (path.parent / entry["file"]).read_text(encoding="utf-8")
        else:
            content = entry.get("input")
        if not isinstance(content, str):
            raise ValueError(f"entry #{n}: needs 'input' text or a 'file' path")
        if mode == "FEN":
            content = content.strip()  # FEN is one line; drop trailing newline from files
        job = {"mode": mode, "input": content}
        if mode == "PGN":
            if entry.get("side") not in ("white", "black"):
                raise ValueError(f"entry #{n}: PGN side must be white or black")
            job["side"] = entry["side"]
        label = str(entry.get("id") or entry.get("file") or f"#{n}")
        jobs.append((label, job))
    return jobs


def post_job(url, job, timeout):
    client = HTTPSConnection if url.scheme == "https" else HTTPConnection
    conn = client(url.hostname, url.port, timeout=timeout)
    body = json.dumps(job).encode("utf-8")
    try:
        try:
            conn.connect()
        except OSError as exc:  # nothing was sent: definitely no job created
            raise Rejected(f"connection failed: {exc}") from exc
        try:
            conn.request("POST", url.path.rstrip("/") + "/jobs", body,
                         {"Content-Type": "application/json"})
            response = conn.getresponse()
            raw = response.read().decode("utf-8", "replace")
        except (OSError, socket.timeout, HTTPException) as exc:
            raise Unknown(f"no response after sending ({exc.__class__.__name__}: {exc})") from exc
        if response.status != 202:
            raise Rejected(f"HTTP {response.status}: {raw[:300]}")
        try:
            job_id = json.loads(raw)["job_id"]
        except (ValueError, KeyError, TypeError) as exc:
            raise Unknown(f"HTTP 202 without a readable job_id: {raw[:300]}") from exc
        if not isinstance(job_id, str) or not job_id.strip():
            raise Unknown(f"HTTP 202 with empty job_id: {raw[:300]}")
        return job_id
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, epilog=EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api-url", required=True,
                        help="API base URL without /jobs, e.g. http://<ALB-DNS> or http://localhost:8000")
    parser.add_argument("--input", required=True, type=Path, help="JSON job list (see format above)")
    parser.add_argument("--count", type=int,
                        help="number of submissions; cycles through the list (default: list length)")
    parser.add_argument("--interval", type=float, default=0.0,
                        help="seconds to wait between submissions (default 0)")
    parser.add_argument("--output", required=True, type=Path,
                        help="CSV to create (job_id,submit_time); refuses to overwrite an existing file")
    parser.add_argument("--errors", type=Path,
                        help="CSV for failed/unknown submissions (default: <output>_errors.csv, only if any)")
    parser.add_argument("--timeout", type=float, default=15.0,
                        help="HTTP timeout in seconds per request (default 15)")
    args = parser.parse_args()

    url = urlsplit(args.api_url)
    if url.scheme not in ("http", "https") or not url.hostname or url.query or url.fragment or url.username:
        parser.error("--api-url must look like http(s)://host[:port][/base-path]")
    try:
        jobs = read_jobs(args.input)
    except (ValueError, OSError) as exc:
        parser.error(f"cannot read {args.input}: {exc}")
    count = len(jobs) if args.count is None else args.count
    if count < 1:
        parser.error("--count must be >= 1")
    if args.interval < 0 or not math.isfinite(args.interval):
        parser.error("--interval must be >= 0")
    if args.timeout <= 0 or not math.isfinite(args.timeout):
        parser.error("--timeout must be > 0")
    if args.output.exists():
        parser.error(f"{args.output} already exists; choose a new --output path")
    errors_path = args.errors or args.output.with_name(args.output.stem + "_errors.csv")

    accepted, problems = 0, []
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["job_id", "submit_time"])
        stream.flush()
        for i in range(count):
            if i and args.interval:
                time.sleep(args.interval)
            label, job = jobs[i % len(jobs)]
            stamp = utc_now()
            try:
                job_id = post_job(url, job, args.timeout)
            except (Rejected, Unknown) as exc:
                kind = "UNKNOWN" if isinstance(exc, Unknown) else "FAILED"
                problems.append([i + 1, stamp, label, job["mode"], kind, str(exc)])
                print(f"[{i + 1}/{count}] {stamp} {label} {kind}: {exc}", file=sys.stderr, flush=True)
                continue
            writer.writerow([job_id, stamp])
            stream.flush()
            accepted += 1
            print(f"[{i + 1}/{count}] {stamp} {label} -> {job_id}", flush=True)

    if problems:
        with errors_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["attempt", "submit_time", "label", "mode", "kind", "error"])
            writer.writerows(problems)
    unknown = sum(1 for p in problems if p[4] == "UNKNOWN")
    print(f"\n{accepted} accepted, {len(problems) - unknown} failed, {unknown} unknown "
          f"-> {args.output}" + (f" (errors: {errors_path})" if problems else ""))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
