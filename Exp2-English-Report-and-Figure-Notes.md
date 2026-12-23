# Experiment 2: Stockfish Worker Recovery and Cost

## Report-ready text

We compared three fixed-size Stockfish worker configurations in AWS Academy Learner Lab (us-east-1). A used one worker with one eligible Availability Zone (AZ). B used one worker that could launch in either of two AZs. C used two workers, one in each AZ at baseline. We ran both fault scenarios three times per configuration. S1 terminated the worker processing a selected job. S2 terminated the worker and prevented launches in the affected AZ. The web tier and underlying AWS network services stayed in operation during this worker-placement simulation.

Each round submitted ten long PGN analysis jobs at 0.5-second intervals with an SQS visibility timeout of 60 seconds. Recovery time ran from the operator's CloudTrail termination event to the affected job's completion. We also measured that job's wait from submission to completion and the full batch time from first submission to last completion. We linked these results to the original job, worker attempts and ASG activity and verified all 18 evidence sets and 180 unique Job IDs.

All 150 jobs in S1 and in the B/C S2 rounds finished within 20 minutes. No A/S2 job finished in that window because A had no eligible worker capacity during the simulated AZ fault. We treated those three rounds as right-censored. The snapshots were collected after the cutoff and corroborated with worker and ASG records.

| Configuration / scenario | DONE by 20 min | Mean affected-job recovery | Mean affected-job user wait | Mean full batch |
|---|---:|---:|---:|---:|
| A / S1 | 30/30 | 207.686 s | 217.092 s | 511.968 s |
| A / S2 | 0/30 | Right-censored | Right-censored | Right-censored |
| B / S1 | 30/30 | 249.260 s | 258.062 s | 499.176 s |
| B / S2 | 30/30 | 212.574 s | 221.674 s | 516.604 s |
| C / S1 | 30/30 | 172.978 s | 181.692 s | 272.127 s |
| C / S2 | 30/30 | 204.392 s | 213.181 s | 268.583 s |

In S2, C reduced mean full-batch time by 48.01% compared with B. Mean user wait for the affected job declined by 8.493 seconds. In C/S2, an existing worker finished the affected job once and a replacement finished it twice. In C/S1, an existing worker finished it twice. B fits batch workloads that can tolerate replacement delay. C is preferable when full-batch completion is more important.

The fixed monthly comparison covers worker EC2 and interface endpoint ENI-hours at 730 hours in us-east-1. Estimates are **USD 29.78 for A**, **USD 44.38 for B**, and **USD 59.57 for C**. B adds two endpoint ENIs relative to A, and C adds one worker relative to B. The estimates exclude shared web and data services, EBS, CPU credit charges and data charges. There were three repeats per case at a fixed workload. The results establish the tested worker recovery behavior and do not demonstrate how the full system would behave during an actual AZ outage or under higher load.

## Captions for the five figures

| File stem | Figure caption |
|---|---|
| 01_s2_layout_and_completion | Under S2, A has no worker, B can launch a replacement in the other AZ, and C keeps an existing worker while a replacement can start in the healthy AZ. |
| 02_recovery_time_breakdown | Mean decomposition of affected-job recovery over three rounds per completed case. ASG launch start is a proxy for replacement initiation. A/S2 is right-censored. |
| 03_c_survivor_timeline | In C/S2 round 2, the existing worker in the healthy AZ picked up the job 169.817 seconds after termination and finished it at 209.985 seconds. ASG launches stayed enabled in the healthy AZ. |
| 04_fixed_monthly_cost | Fixed worker and interface endpoint cost at 730 hours per month. Differences between displayed totals can differ by one cent due to rounding. |
| 05_cost_vs_s2_user_wait | Monthly worker/endpoint cost and affected-job user wait in S2. Small dots are individual completed rounds and highlighted points are means. A is shown separately as a censored outcome. |

## Update the existing group deck

- **Slide 13, Recovery After Failure.** Use Figure 2 and replace the 93–143-second preliminary comparison and 40-second mock-task description. Suggested takeaway: “B and C completed every S2 job within 20 minutes; A completed none.”
- **Slide 14, Cost vs. Resilience.** Use Figures 4 and 5. Replace the single preliminary 43-second comparison with the separate S2 metrics: “C reduced mean full-batch time from 516.604 to 268.583 seconds; affected-job user wait changed from 221.674 to 213.181 seconds.”
- Report the B-to-C increase as about USD 15.18 per month from the unrounded worker hourly rate, or show the three rounded totals.

## Sources

[Archive filenames and SHA-256 values](data/source_archives.csv) · [Round metrics](data/round_metrics.csv) · [Job outcomes](data/job_outcomes.csv) · [Scenario summary](data/scenario_summary.csv) · [Cost model](data/monthly_cost_estimate.csv). Pricing references: [AWS EC2 T3](https://aws.amazon.com/ec2/instance-types/t3/) and [AWS PrivateLink](https://aws.amazon.com/privatelink/pricing/).
