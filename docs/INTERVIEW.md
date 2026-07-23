# Delhi Bus Tracker — Architecture Writeup & Interview Narrative

The 90-second story, the design decisions with their honest tradeoffs, the
production findings, and the questions an interviewer will actually ask.

---

## The 90-second story

> I built a real-time data pipeline for Delhi's public bus fleet — about
> 5,000 vehicles reporting GPS positions every 10 seconds through the
> government's open GTFS-Realtime feed. A poller service decodes the
> protobuf feed and publishes to Kinesis; two independent consumers process
> the stream — one maintains current positions in Redis for a live map,
> one appends cleaned history to Postgres for analytics. Everything is
> Python CDK on ECS Fargate Spot, and I engineered the whole thing to run
> under $45/month. The most interesting part wasn't the plumbing — it was
> the data quality layer: the raw feed is dirty, and my cleaning rules
> reject about 11,500 duplicate events per minute and catch ~40 genuine
> GPS glitches per minute, all observable as CloudWatch metrics. On top of
> it I built bus-bunching detection, which found 537 same-route pairs
> within 500m on its first run against live traffic.

## Architecture

```
OTD Delhi GTFS-RT feed (~5k vehicles, 10s refresh, protobuf)
     │ poller: fetch → decode → feed-level dedup → gzip-aggregate
     ▼
Kinesis Data Streams (1 provisioned shard, 24h retention)
     ├─→ live consumer:    clean → ElastiCache Redis (latest per vehicle)
     └─→ history consumer: clean → RDS Postgres (append-only ping table)
                                        ▲
Web (FastAPI + Leaflet) ── reads Redis ONLY ── bunching computed on read
```

Four CDK stacks: Network (VPC, SGs), Data (Kinesis/Redis/RDS/S3/secrets),
Compute (ECS cluster, 4 services + loader task), Ops (budget alarm,
scheduled scale-to-zero).

## Design decisions and why (the interview meat)

| Decision | Why | The tradeoff I accepted |
|---|---|---|
| Kinesis over SQS | Ordered, replayable stream; two independent consumers read the same data at their own pace | ~$11/mo for the shard vs ~free SQS |
| **Record aggregation** (~3.5k positions → 4 gzipped records/poll) | Kinesis bills per 25KB payload unit *per record*; tiny records cost ~35x more | Consumers must unpack; a codec version field guards evolution |
| Cleaning in consumers, not the poller | Producer stays dumb/replaceable; stream carries raw truth; consumers can apply different tolerances later | The 4 rules run twice — acceptable because they're deterministic and pure |
| **Checkpoint in each consumer's own sink** | History consumer commits rows + checkpoint in ONE Postgres transaction → exactly-once sink semantics; no KCL/DynamoDB lease machinery for a 1-shard stream | Doesn't scale past 1 shard without rework (see scaling question) |
| Fargate **Spot** for everything | ~70% compute discount; poller is stateless, consumers resume from checkpoints — interruption is a non-event by design | Rare brief gaps; live map IP changes on replacement |
| **No NAT gateway** — public subnets + SG-to-SG rules | NAT is $32/mo, the #1 silent cost trap; nothing listens inbound except the web port | Tasks carry public IPs; security rests on security groups (Redis/RDS accept only the services SG) |
| Web reads ONLY Redis | Serving layer can't hurt the pipeline; Postgres stays an analytics store | Bunching recomputed per request — fine at microseconds for 5k vehicles |
| Direct task IP over ALB | $0 vs ~$17/mo for a portfolio demo | IP rotates on redeploy; documented, upgrade path known |
| EMF metrics over a /stats endpoint | Counters become real CloudWatch metrics via log lines — no API calls, no polling, no extra cost | Log-based; 3-day retention keeps it cheap |

## Production findings (real numbers, first day)

- **~15,700 pings/min accepted** into both stores; ~5,000 concurrent vehicles.
- **~11,500 duplicate entities/min rejected** — the feed refreshes every 10s
  but most buses report every 20-30s, so raw ingestion would be ~3x inflated.
- **~40 GPS glitches/min** — positions implying >100 km/h teleports, rejected
  against each vehicle's last accepted point.
- **A third of the fleet reports stale positions** (>120s old) at any moment
  — surfaced by a staleness flag, not silently trusted.
- **Static/realtime drift**: OTD's static GTFS snapshot (June 2024) matches
  only ~21% of live route ids. The join degrades gracefully (raw id
  fallback) and the dims are versioned for the day a fresh snapshot lands.
- **537 bunched pairs** detected on first run; the 2m-apart pairs are
  terminal layovers (known limitation, labeled in the UI), the 100-400m
  pairs on active corridors are genuine headway collapse.

## War stories (debugging questions love these)

1. **The secret that never arrived.** Poller kept getting 401 after the API
   key was "set". `describe-secret` showed one version and a LastChangedDate
   200ms after creation; CloudTrail showed zero user `PutSecretValue` calls.
   The key had been written to a *different AWS account* from a console
   session. Lesson: verify state changes with the audit trail, not with
   "the command ran".
2. **psycopg3's `with connection`.** Schema setup used
   `with conn, conn.cursor() as cur:` — in psycopg3 that *closes* the
   connection on block exit. Every subsequent cursor failed with "the
   connection is closed", and the consumer sat in its restart loop. Caught
   via CloudWatch logs, fixed to explicit commit.
3. **The Docker build that ate itself.** First `cdk synth` died with
   ENAMETOOLONG: the image build context was the repo root, which contained
   `cdk.out`, which was being copied into the asset staging directory inside
   `cdk.out`... A `.dockerignore` fixed it — and then broke the build again
   by excluding the Dockerfile itself. Build contexts deserve as much code
   review as code.

## Questions to expect, with answers

**"What happens when a consumer dies mid-batch?"**
Live consumer: Redis writes + checkpoint go in one pipeline; on restart it
resumes from the checkpoint — worst case it rewrites the same latest
positions (idempotent). History consumer: inserts + checkpoint commit in
the same Postgres transaction, so it's exactly-once into the table.

**"How would you scale this 10x?"**
More shards on Kinesis; partition by vehicle_id so per-vehicle ordering
survives. The sink-checkpoint trick is single-shard; at N shards I'd move
to KCL or per-shard checkpoint rows keyed by shard id. Postgres append
volume (~200M rows/day at 10x) would push me to partitioned tables, then
to Timestream or S3+Athena for cold history. Redis and the web tier are
already fine at 10x.

**"Why not Lambda?"**
The poller needs a 10-second cadence — EventBridge's minimum rate is 1
minute, so Lambda would need Step Functions wait-loops; an always-on
0.25 vCPU Spot container is simpler and cheaper for a continuous loop.
Consumers hold in-memory per-vehicle state between events, which Lambda's
lifecycle makes awkward.

**"Exactly-once — really?"**
Exactly-once *into the Postgres sink*, via transactional checkpointing.
End-to-end the pipeline is at-least-once (Kinesis can redeliver), and the
entity-level dedup rule makes redelivery harmless. Saying it precisely
matters: transactional sink + idempotent processing, not magic.

**"Why is a third of your fleet stale? Fix it?"**
It's the upstream reality — the AVL units report late. You don't "fix"
upstream data, you *measure* it, flag it, and make it visible (staleness
flag in every row, banner on the map, metric on the dashboard) so
downstream users decide what to trust.

## Resume bullets (XYZ form, all defensible)

- Built a real-time streaming pipeline processing ~15.7k events/min from
  Delhi's 5,000-vehicle GTFS-RT feed, achieving exactly-once warehouse
  writes, by designing Kinesis fan-out with transactional sink
  checkpointing on ECS Fargate (Python, CDK).
- Cut streaming ingestion costs ~35x, verified in Cost Explorer, by
  aggregating ~3,500 GPS events per poll into gzipped Kinesis records
  sized to the 25KB payload-unit boundary.
- Rejected ~11.5k duplicate and ~40 corrupt GPS events per minute, exposed
  as CloudWatch metrics, by implementing a deterministic four-rule
  data-quality layer with 40 pytest unit tests.
- Delivered live bus-bunching detection (537 same-route pairs <500m on
  first run) on a public Leaflet map by computing pairwise haversine
  within routes over a Redis-backed live store.
- Ran the full AWS stack under $45/month by eliminating NAT gateways,
  using Fargate Spot ARM, and scheduling overnight scale-to-zero via
  EventBridge — with a $20 budget alarm as the guardrail.
