# CLAUDE.md — Delhi Live Bus Tracker

## WORKFLOW RULES (read first, apply to every task)

You must follow a plan-first workflow for every non-trivial task in this repo.

### 1. Never code immediately
For any task that creates a file, modifies more than ~10 lines, adds a dependency,
changes a schema, or touches more than one file: DO NOT write code yet.
First produce a plan and wait for my explicit approval ("approved", "go", "yes").

### 2. Ask clarifying questions BEFORE planning
Start every task by asking me 2–4 targeted questions when anything is ambiguous.
Examples of things you should ask about rather than assume:
- Which pipeline variant this task belongs to (simple monolith vs queue-based v2)
- Storage choice trade-offs (SQLite vs Postgres, in-memory vs Redis)
- Whether a change should preserve backward compatibility with existing data files
- Performance vs simplicity preferences for this specific step
If everything is genuinely unambiguous, say so in one line and go straight to the plan.

### 3. Present the design in this exact format
Every plan must contain these sections:

**TASK UNDERSTANDING** — one paragraph restating what I asked in your own words.

**DESIGN** — the approach you chose and WHY:
- Components/files you will create or modify (exact paths)
- Data flow through the change (input → transform → output)
- Data structures / schemas involved (show actual field names and types)
- Libraries used and why each one
- At least ONE alternative you considered and why you rejected it

**STEPS** — numbered implementation steps, each small enough to review alone.

**RISKS** — what could break, edge cases, and how the plan handles them
(for this project: duplicate feeds, null trip_id, GPS glitches, feed downtime,
timestamp skew, API key expiry).

**VERIFICATION** — how we will know it works (test command, expected output,
or manual check I should run).

Then STOP and wait for approval. If I reply with changes, revise the plan and
present it again. Do not begin implementation on a partially-approved plan.

### 4. During implementation
- Follow the approved plan exactly. If you discover mid-task that the plan is
  wrong, STOP, explain what you found, and propose a plan amendment.
- Announce each step as you do it ("Step 2/5: writing dedup filter...").
- After finishing, show a summary of every file changed and re-run verification.

### 5. Trivial tasks exemption
Read-only questions, single-line fixes, and formatting may skip the plan,
but still state in one sentence what you are about to do before doing it.

---

## PROJECT CONTEXT

### What this is
A live Delhi bus tracking website built on the Open Transit Data (OTD) Delhi
GTFS-Realtime feed (otd.delhi.gov.in). The feed serves VehiclePositions.pb
(protobuf) updated every ~10 seconds, ~3,000–4,000 vehicles per feed,
requires a free API key passed as a query parameter.

### Architecture (v1 — simple monolith)
One Python process:
- Background poller: fetch VehiclePositions.pb every 10s → decode protobuf
  (gtfs-realtime-bindings) → clean → store
- Cleaning rules (all mandatory, all logged as metrics):
  * Skip entire batch if feed header timestamp unchanged (duplicate feed)
  * Per vehicle: accept only if entity timestamp > last seen (duplicate entity)
  * Reject positions implying > 100 km/h between consecutive points (GPS glitch)
  * Compute staleness_sec = feed_ts − entity_ts, flag if > 120s
- Storage: in-memory dict {vehicle_id: latest_position} for the live map;
  SQLite append-only history table for analytics
- Web: FastAPI serving GET / (Leaflet map, auto-refresh 10s) and
  GET /api/vehicles (JSON with per-vehicle age + data-freshness banner info)

### Architecture (v2 on AWS — APPROVED 2026-07-23, this is what we build)
Poller service → Kinesis Data Streams (1 provisioned shard, gzip-aggregated
records) → live consumer (cleaning → ElastiCache Redis hash) + history
consumer (cleaning → RDS Postgres ping table). Web app reads only the live
store. All infra via Python CDK in us-east-1.

Cost posture (lean, ~$30-45/mo): Fargate Spot ARM 0.25vCPU tasks, public
subnets with SG-to-SG rules (NO NAT gateway), RDS db.t4g.micro single-AZ,
ElastiCache t4g.micro, EventBridge scale-to-zero 01:30-04:30 IST, $20
Budgets alarm, 3-day log retention. OTD API key + DB creds live in Secrets
Manager, injected via ECS `secrets` — never in code, .env, or context.

Consumers checkpoint their shard position into their own sink store and
share services/common/cleaning.py (deterministic, run independently).
Cleaning counters are emitted as CloudWatch metrics (EMF), replacing the
v1 /api/stats endpoint. The v1 monolith was not built; v2 was approved
directly.

### Data model
Raw entity fields: vehicle_id, trip_id (NULLABLE), route_id (NULLABLE),
lat, lon, speed_mps (nullable), bearing (nullable), entity_ts, feed_ts.

SQLite history table (grain: one accepted ping):
  ping(id INTEGER PK, vehicle_id TEXT, trip_id TEXT, route_id TEXT,
       lat REAL, lon REAL, speed_mps REAL, bearing REAL,
       event_ts INTEGER, ingest_ts INTEGER,
       staleness_sec INTEGER, quality_flags INTEGER)
quality_flags bitmask: 1=had_duplicate 2=glitch_rejected_prior 4=stale 8=no_trip

Volume expectation: ~21k rows/min → ~20M rows/day across an 18h service day.
SQLite is fine for v1; flag me when the DB file passes 2 GB.

### Static GTFS reference data
routes.txt / stops.txt / trips.txt loaded into SQLite tables (dim_route,
dim_stop, dim_trip). Static schedule is republished periodically — treat as
versioned reference data (keep feed_version column), never overwrite in place.

### Conventions
- Python 3.11+, type hints everywhere, no async unless the plan justifies it
- Config via environment variables (.env, python-dotenv); NEVER hardcode the
  OTD API key; never commit .env
- Every filter/rejection increments a counter exposed at GET /api/stats
- Errors: never crash the poller loop; log, back off (5s→10s→20s→40s), continue
- Tests: pytest; every cleaning rule gets a unit test with a crafted fixture
- Frontend: plain HTML + Leaflet from CDN, no build step, no framework

### Milestones (build in this order — revised for v2-on-AWS)
1. Streaming pipeline on AWS: poller → Kinesis → live/history consumers,
   cleaning + CloudWatch metrics, CDK deploy, end-to-end verified  ← CURRENT
2. FastAPI + Leaflet live map with freshness banner (reads Redis only)
3. Static GTFS join: route names on click, route filter dropdown
4. Bunching detection sidebar (two buses, same route, < 500 m apart)
5. README with architecture diagram + cost writeup + interview narrative
