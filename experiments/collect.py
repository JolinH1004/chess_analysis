#!/usr/bin/env python3
"""Read-only exporter for Stockfish experiment 1/2. Python 3.9+, boto3."""
import argparse
import csv
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

JOB_FIELDS = ['job_id', 'status', 'created_at', 'finished_at', 'worker_id', 'attempts', 'dup_rejected']
WORKER_FIELDS = ['job_id', 'worker_id', 'started_at', 'az', 'worker_kind']


def json_value(value):
    return json.dumps(value, ensure_ascii=False, default=lambda v: int(v) if isinstance(v, Decimal) and v == v.to_integral_value() else str(v))


def write_csv(path, fields, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)


def scan_all(table):
    kwargs = {'ConsistentRead': True}
    while True:
        response = table.scan(**kwargs)
        yield from response.get('Items', [])
        key = response.get('LastEvaluatedKey')
        if not key:
            break
        kwargs['ExclusiveStartKey'] = key


def export(table, out, submitted=None):
    out.mkdir(parents=True, exist_ok=True)
    jobs, workers = {}, []
    for item in scan_all(table):
        jid = item.get('job_id', '')
        if jid.startswith('WORKER#'):
            workers.append({'job_id': jid, 'worker_id': jid.split('#', 1)[1], 'started_at': item.get('started_at', ''), 'az': item.get('az', ''), 'worker_kind': item.get('worker_kind', '')})
        elif jid:
            row = {k: item.get(k, '') for k in JOB_FIELDS}
            row['attempts'] = json_value(item.get('attempts', []))
            row['dup_rejected'] = item.get('dup_rejected', 0)
            jobs[jid] = row
    if submitted is not None:
        selected = list(dict.fromkeys(submitted))
        rows = [jobs.get(jid, {'job_id': jid, 'status': 'MISSING', 'attempts': '[]'}) for jid in selected]
    else:
        rows = sorted(jobs.values(), key=lambda r: (r['created_at'], r['job_id']))
    workers.sort(key=lambda r: (r['started_at'], r['worker_id']))
    write_csv(out / 'jobs.csv', JOB_FIELDS, rows)
    write_csv(out / 'workers.csv', WORKER_FIELDS, workers)
    return len(rows), len(workers), sum(r.get('status') == 'MISSING' for r in rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--region', default='us-east-1')
    p.add_argument('--table', default='jobs')
    p.add_argument('--submitted-csv', type=Path, help='CSV with job_id column from submit_batch.py; excludes unrelated jobs and retains missing jobs')
    p.add_argument('--asg', help='Optional exact Worker ASG name to export scaling activities')
    p.add_argument('--out', type=Path, required=True, help='New directory per experimental run')
    args = p.parse_args()
    submitted = None
    if args.submitted_csv:
        with args.submitted_csv.open(encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            if 'job_id' not in (reader.fieldnames or []):
                p.error('--submitted-csv must contain job_id')
            submitted = [r['job_id'].strip() for r in reader if r['job_id'].strip()]
            if not submitted or len(submitted) != len(set(submitted)):
                p.error("Empty or duplicate submission IDs. Check submissions and export without filtering first.")
    if args.out.exists() and any(args.out.iterdir()):
        p.error('--out must be empty to avoid overwriting experimental evidence')
    import boto3
    session = boto3.Session(region_name=args.region)
    counts = export(session.resource('dynamodb').Table(args.table), args.out, submitted)
    if args.asg:
        client = session.client('autoscaling')
        activities = []
        for page in client.get_paginator('describe_scaling_activities').paginate(AutoScalingGroupName=args.asg):
            activities.extend(page.get('Activities', []))
        (args.out / 'asg_activities.json').write_text(json.dumps(activities, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    (args.out / 'metadata.json').write_text(json.dumps({'collected_at': datetime.now(timezone.utc).isoformat(), 'region': args.region, 'table': args.table, 'asg': args.asg, 'submitted_csv': str(args.submitted_csv) if args.submitted_csv else None, 'job_count': counts[0], 'worker_count': counts[1], 'missing_count': counts[2]}, indent=2), encoding='utf-8')
    print(f'Exported {counts[0]} jobs, {counts[1]} worker records, {counts[2]} missing jobs to {args.out}')


if __name__ == '__main__':
    main()
