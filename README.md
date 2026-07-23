# Delhi Live Bus Tracker — AWS Streaming Pipeline

Real-time ingestion pipeline for Delhi's public bus fleet (~4,000 vehicles),
built on the Open Transit Data Delhi GTFS-Realtime feed and deployed on AWS
with Python CDK.

## Architecture

```
OTD Delhi feed (VehiclePositions.pb, ~10s refresh, ~4k vehicles)
        │  poll every 10s, feed-level dedup
        ▼
┌─────────────┐   gzip-aggregated records (3,500 positions → 4 records)
│   Poller    │──────────────────────────────┐
│  (Fargate)  │                              ▼
└─────────────┘                 Kinesis Data Streams (1 shard, 24h)
                                     │                    │
                          ┌──────────┘                    └──────────┐
                          ▼                                          ▼
                 ┌────────────────┐                        ┌──────────────────┐
                 │ Live consumer  │                        │ History consumer │
                 │ clean → Redis  │                        │ clean → Postgres │
                 └────────────────┘                        └──────────────────┘
                          │                                          │
                          ▼                                          ▼
              ElastiCache Redis hash                      RDS Postgres `ping`
              (latest position/vehicle)                   (append-only history)
```

- **Cleaning rules** (shared `services/common/cleaning.py`, run deterministically
  and independently by both consumers): duplicate-feed skip, per-vehicle
  duplicate-entity rejection, >100 km/h GPS-glitch rejection, staleness
  flagging (>120s), null-trip flagging. Every decision increments a counter
  emitted to CloudWatch via Embedded Metric Format.
- **Checkpointing**: each consumer stores its Kinesis sequence number in its
  own sink (Redis key / Postgres row). The history consumer commits inserts
  and checkpoint in the same transaction — exactly-once sink semantics.
- **Record aggregation**: ~3,500 tiny position events per poll are packed
  into ~4 gzipped Kinesis records, cutting PUT payload-unit costs ~35x.

## Real production numbers (first hour live)

| Metric | Value |
|---|---|
| Vehicles tracked live | ~4,300 |
| Pings accepted | ~15.7k/min |
| Duplicate entities rejected | ~11.5k/min |
| GPS glitches rejected | ~40/min |
| Stale positions flagged | ~200/min |

## Cost posture (~$30-45/mo)

Fargate Spot ARM (3 × 0.25 vCPU), 1 provisioned Kinesis shard, ElastiCache
t4g.micro, RDS db.t4g.micro single-AZ (free-tier eligible), public subnets
with SG-to-SG rules (no NAT gateway: -$32/mo), EventBridge scale-to-zero
01:30-04:30 IST, 3-day log retention, AWS Budgets alarm at $20.

## Repo layout

```
services/common/     models, cleaning rules, codec, config, EMF metrics
services/poller/     feed fetch + decode + publish (dry-run mode included)
services/*_consumer/ Kinesis consumers → Redis / Postgres
infra/               CDK app: Network, Data, Compute, Ops stacks
docker/              single image, per-service command override
tests/               pytest: every cleaning rule + codec + decode + e2e flow
```

## Deploy

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest tests/          # 25 tests
cd infra && npx aws-cdk@2 deploy --all
# then set the OTD API key (never in code):
aws secretsmanager put-secret-value --secret-id bustracker/otd-api-key --secret-string '<key>'
```

Secrets (OTD key, DB credentials) live in Secrets Manager and are injected
by ECS at container start — they never appear in code, images, or task
definitions.

## Milestones

- [x] M1 Streaming pipeline on AWS (verified live 2026-07-23)
- [x] M2 FastAPI + Leaflet live map with freshness banner (public task IP :8080)
- [x] M3 Static GTFS join: versioned dims in Postgres, route names + filter
      dropdown on the map. Note: OTD's static snapshot (June 2024) only
      covers ~21% of current realtime route ids; unmatched routes fall back
      to their raw id — a real-world static/realtime drift finding.
- [x] M4 Bus-bunching detection sidebar (537 live pairs on first run)
- [x] M5 Architecture writeup + interview narrative (docs/INTERVIEW.md)
