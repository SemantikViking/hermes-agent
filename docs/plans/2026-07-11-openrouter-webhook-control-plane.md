# OpenRouter Webhook Control Plane

Status: proposed  
Date: 2026-07-11  
Owner: Codex task follow-up for `webhub Connection Setup`

## Goal

Build an OpenRouter-native observability control plane that is independent of
Hermes and can detect misuse by any other agents, runtimes, or services using
the same OpenRouter account.

This control plane is the authoritative source for:

- spend and throughput monitoring
- workspace and API-key governance
- misuse and anomaly detection
- Grafana dashboards
- Prometheus metrics
- Slack alerting

Hermes-local observer hooks remain useful for app UX and per-session context,
but they are explicitly not the primary governance surface.

## Why This Exists

The Hermes `observability/webhub` plugin captures in-process OpenRouter traffic
from Hermes itself. That is useful, but insufficient for governance because:

- it cannot see non-Hermes agents
- it depends on Hermes being in the execution path
- it cannot prove that only approved agents used the account
- it is weaker for cross-agent reconciliation and policy enforcement

OpenRouter's observability destination UI supports webhook delivery with:

- destination URL
- method
- custom headers
- privacy mode
- sampling rate
- API-key filter
- filter rules
- test connection / send trace

That makes OpenRouter a better primary source of truth for an independent
control plane.

## Non-Goals

- Replacing Hermes' local observer hooks
- Building a generic webhook ingestion framework for every provider
- Trusting app-supplied telemetry over provider-originated telemetry
- Storing more prompt/completion content than governance requires

## High-Level Architecture

```mermaid
flowchart LR
    OR["OpenRouter Observability Webhooks"] --> ING["Webhook Receiver API"]
    ING --> Q["Durable Queue"]
    Q --> NORM["Normalizer + Policy Engine"]
    NORM --> DB["Control Plane DB"]
    DB --> PROM["Prometheus Exporter"]
    DB --> GRAF["Grafana"]
    DB --> SLACK["Slack Alerts"]
    DB --> BRIEF["Morning Brief / Daily Digest Feed"]
```

## Control Plane Principles

### Independent of Hermes

The receiver, storage, policy engine, and alerting path must run without
Hermes. Hermes may optionally read a summary later, but it must not be the
collector.

### Workspace-First Governance

OpenRouter workspaces are the primary trust boundary.

Expected model:

- one workspace per trust boundary
- one or more API keys per workspace
- production Hermes keys isolated from other agents
- sandbox and unapproved agents isolated from production

Suggested workspace layout:

- `hermes-prod`
- `hermes-staging`
- `approved-agent-<name>`
- `sandbox`
- `quarantine`

### Key-Level Attribution

Every runtime should use a unique OpenRouter API key, never a shared key across
multiple unrelated agents. Shared keys reduce the value of API-key filtering
and make misuse detection weaker.

### Fail Closed for Policy

If a runtime does not have a clearly assigned workspace and key, treat it as
unapproved until explicitly classified.

## OpenRouter Configuration

Create one or more webhook destinations in the OpenRouter observability UI.

### Destination A: Approved Production Traffic

- Name: `control-plane-approved-prod`
- URL: `https://observability.example.com/openrouter/webhooks/traces`
- Method: `POST`
- Headers:

```json
{
  "Authorization": "Bearer <INGEST_TOKEN>",
  "X-Webhook-Signature": "<SHARED_SECRET>",
  "X-Source": "openrouter"
}
```

- Privacy Mode: off for full governance, or on if prompt/completion data is not
  allowed to leave OpenRouter
- Sampling Rate: `1`
- API Key Filter: approved production keys only
- Filter Rules: production workspace and/or approved model families if useful

### Destination B: Sandbox / Non-Production

- Name: `control-plane-sandbox`
- URL: same receiver or a separate route
- Sampling Rate: `1` initially
- API Key Filter: sandbox keys

### Destination C: Catch-All / Suspicious

Only if the OpenRouter filter model supports it operationally.

- Name: `control-plane-review`
- Purpose: traffic from keys or conditions that need manual review

If OpenRouter cannot express a true catch-all destination safely, use a single
full-fidelity destination and classify in the policy engine.

## Receiver API

### Endpoint

`POST /openrouter/webhooks/traces`

### Responsibilities

- authenticate request
- verify source headers
- reject oversized or malformed payloads
- assign an ingest ID
- persist raw payload durably before parsing
- enqueue normalized processing
- return a fast success response

### Response Behavior

- `2xx` only after raw payload is durably stored
- do not do expensive joins or alerting inline

### Security

- require bearer token or shared-secret header
- optional IP allowlisting if OpenRouter publishes stable source ranges
- log every auth failure
- rate limit by source
- keep the endpoint isolated from the public app surface

### Idempotency

The receiver must support duplicate deliveries.

Deduplication keys, in priority order:

1. OpenRouter event/trace ID if present
2. stable hash of `(workspace, api_key_id, request timestamp, model, token usage, latency)`
3. raw body hash as fallback

## Data Model

Use a dedicated database, not Hermes state.

### Tables

#### `or_raw_events`

- `id`
- `received_at`
- `source_ip`
- `auth_subject`
- `body_sha256`
- `headers_json`
- `payload_json`
- `delivery_status`

Purpose: forensics and replay.

#### `or_traces`

- `id`
- `event_id`
- `workspace_id`
- `workspace_slug`
- `api_key_id`
- `api_key_label`
- `trace_timestamp`
- `model`
- `provider`
- `route`
- `latency_ms`
- `input_tokens`
- `output_tokens`
- `cache_read_tokens`
- `cache_write_tokens`
- `reasoning_tokens`
- `total_tokens`
- `cost_usd`
- `privacy_mode`
- `sample_rate`
- `status`
- `error_type`
- `error_message`
- `prompt_present`
- `completion_present`

Purpose: normalized facts for dashboards and alerting.

#### `or_policies`

- `id`
- `name`
- `rule_type`
- `config_json`
- `enabled`
- `severity`

Purpose: runtime governance rules.

#### `or_policy_matches`

- `id`
- `trace_id`
- `policy_id`
- `matched_at`
- `severity`
- `summary`
- `details_json`

Purpose: explain why a trace was classified as risky.

#### `or_rollups_hourly`

- `bucket_start`
- `workspace_id`
- `api_key_id`
- `model`
- `request_count`
- `error_count`
- `total_tokens`
- `cost_usd`
- `avg_latency_ms`

Purpose: cheap Grafana queries and Prometheus export.

#### `or_alerts`

- `id`
- `created_at`
- `status`
- `severity`
- `alert_type`
- `workspace_id`
- `api_key_id`
- `summary`
- `details_json`
- `slack_message_ts`

Purpose: dedupe and operator workflow.

## Policy Engine

The policy engine runs after normalization and marks traces or aggregates that
violate expectations.

### Initial Rule Set

#### Unknown API key

Fire when `api_key_id` is not mapped to an approved owner.

Severity: critical

#### Workspace mismatch

Fire when a known key appears in the wrong workspace.

Severity: critical

#### Disallowed model/provider

Fire when a workspace or key uses a model/provider outside allowlist.

Severity: high

#### Spend spike

Fire when short-window spend exceeds baseline by configured factor.

Severity: high

#### Throughput spike

Fire when requests/minute exceed workspace-specific expected band.

Severity: medium to high

#### Off-hours activity

Fire when sensitive workspaces receive traffic outside expected hours.

Severity: medium

#### New traffic shape

Fire when a key starts using a new route, provider, or model family.

Severity: medium

#### Budget runway risk

Fire when current spend trajectory is likely to exceed budget before reset.

Severity: high

## Prometheus Metrics

Export from the control-plane DB, not by reading Hermes state.

### Counters

- `openrouter_traces_total{workspace,key,model,status}`
- `openrouter_policy_matches_total{policy,severity}`
- `openrouter_alerts_total{type,severity,status}`

### Gauges

- `openrouter_cost_usd_1h{workspace,key}`
- `openrouter_cost_usd_24h{workspace,key}`
- `openrouter_requests_per_minute{workspace,key}`
- `openrouter_avg_latency_ms_1h{workspace,key,model}`
- `openrouter_budget_remaining_usd{workspace,interval}`
- `openrouter_budget_used_ratio{workspace,interval}`
- `openrouter_unknown_key_activity{workspace}`

### Histograms

- `openrouter_latency_ms_bucket{workspace,model}`

## Grafana Dashboards

### 1. Executive Overview

- 1h / 24h / 7d spend
- total requests
- error rate
- top workspaces by spend
- top API keys by spend
- active policy violations

### 2. Workspace Governance

- per-workspace spend trend
- budget burn-down
- request rate
- error rate
- model/provider mix
- violations by severity

### 3. API Key Forensics

- spend by key
- traffic over time
- model usage by key
- first seen / last seen
- anomalies

### 4. Security / Misuse

- unknown keys
- workspace mismatch events
- disallowed model usage
- out-of-hours activity
- suspicious traffic bursts

### 5. Daily Operations

- latest alerts
- recent trace failures
- Slack delivery success/failure
- ingest queue lag
- dropped/invalid webhook counts

## Slack Alerting

Slack is fed by the control plane, not Hermes.

### Channels

- `#ai-ops-alerts`
- `#ai-finops`
- `#security-signals`

### Alert Format

Each alert should include:

- severity
- workspace
- API key label
- model/provider
- spend or throughput context
- reason for the alert
- direct Grafana link
- trace or time-window link

### Initial Alert Rules

- critical: unknown key used
- critical: key used outside assigned workspace
- high: spend spike over threshold
- high: disallowed model/provider
- high: budget > 80% consumed and on pace to exceed
- medium: off-hours activity

## Morning Brief / Daily Digest

The control plane should write a compact reader-facing daily summary, which may
later be consumed by Hermes, Slack, email, or other systems.

Suggested output file:

`/var/lib/openrouter-control-plane/daily/latest.md`

Suggested sections:

- yesterday spend by workspace
- overnight anomalies
- top keys by request volume
- budgets at risk today
- unresolved critical alerts

## Deployment Model

Run as a small standalone service:

- `receiver` process: HTTP ingress
- `worker` process: normalization + policy engine
- `exporter` process or route: Prometheus metrics
- `scheduler` process: rollups, daily digest, Slack summaries

This can be one deployable app with separate commands, or separate services if
load justifies it.

## Operational Requirements

### Durability

- raw webhook payloads must be persisted before ack
- queue must survive restarts
- metrics must be reproducible from stored traces

### Observability of the Observability System

Track:

- webhook auth failures
- bad payload count
- queue lag
- normalization failures
- DB write latency
- Slack post failures
- exporter freshness

### Replay

Provide a replay tool:

`control-plane replay --since 2026-07-11T00:00:00Z`

It should re-run normalization and policy checks from `or_raw_events`.

## Relationship to Hermes

Hermes remains a consumer, not the source of truth.

Hermes may optionally:

- read the control-plane daily digest
- show a summary in dashboard pages
- link to Grafana

Hermes should not be required for:

- ingesting OpenRouter events
- computing spend governance
- detecting misuse by non-Hermes agents
- sending security or FinOps alerts

## Implementation Phases

### Phase 1: Foundation

- define ingest schema
- build receiver endpoint
- store raw events
- normalize core trace fields
- expose Prometheus metrics

### Phase 2: Governance

- workspace and API-key registry
- policy engine
- violation persistence
- Slack critical alerts

### Phase 3: Dashboards

- Grafana dashboard pack
- budget and spend trend views
- key and workspace forensic views

### Phase 4: Daily Operations

- daily digest generation
- alert dedupe and triage states
- operator runbooks

### Phase 5: Hermes Integration

- optional Hermes dashboard widget or summary reader
- link-outs only; no control-plane coupling

## Open Questions

1. What exact fields does OpenRouter include in webhook trace payloads?
2. Does OpenRouter provide a stable event ID for dedupe?
3. Can filter rules route unknown/unmatched keys cleanly, or should all traces
   land in one destination and be classified downstream?
4. What OpenRouter management/log/activity APIs are available for periodic
   reconciliation alongside webhook ingest?
5. Is Privacy Mode compatible with the level of incident response desired?

## Recommended Next Step

Before code, capture one real `Send Trace` payload from the OpenRouter UI and
freeze it as the contract seed for the receiver.

Deliverables for the next implementation task:

- sample webhook JSON
- header set used by OpenRouter
- desired workspace/key registry
- initial policy thresholds
- target Slack channels
