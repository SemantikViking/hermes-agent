# OpenRouter Webhook Payload Contract

Captured from a successful OpenRouter observability `Send Trace` delivery on July 11, 2026 via:

- OpenRouter observability webhook
- Tailscale Funnel public ingress
- local receiver at `/openrouter/webhooks/traces`

## Wire Format

The webhook body is OTLP-style JSON with:

```json
{
  "resourceSpans": [
    {
      "resource": {
        "attributes": [
          {"key": "service.name", "value": {"stringValue": "openrouter"}},
          {"key": "openrouter.trace.id", "value": {"stringValue": "..."}}
        ]
      },
      "scopeSpans": [
        {
          "scope": {"name": "openrouter"},
          "spans": [
            {
              "traceId": "...",
              "spanId": "...",
              "name": "Test Generation",
              "kind": 3,
              "startTimeUnixNano": "...",
              "endTimeUnixNano": "...",
              "status": {"code": 1},
              "attributes": [...]
            }
          ]
        }
      ]
    }
  ]
}
```

## Verified Headers

Observed request headers include:

- `User-Agent: node`
- `Content-Type: application/json`
- `X-Invocation-Id`
- `X-Vercel-Id`
- `X-Forwarded-For`
- `Tailscale-Funnel-Request: ?1`
- custom auth headers such as `Authorization` and `X-Webhook-Signature`

`X-Test-Connection: true` appears on lightweight connection-test envelopes whose body is just:

```json
{"resourceSpans":[]}
```

## Control-Plane Fields

The current real payload exposes enough data to drive cost, throughput, and policy checks without Hermes:

- identity:
  - `openrouter.trace.id`
  - `traceId`
  - `spanId`
  - `user.id`
  - `trace.metadata.openrouter.user_id`
  - `trace.metadata.openrouter.entity_id`
  - `trace.metadata.openrouter.api_key_name`
- routing and provider:
  - `service.name`
  - `scope.name`
  - `gen_ai.system`
  - `gen_ai.provider.name`
  - `gen_ai.request.model`
  - `gen_ai.response.model`
  - `trace.metadata.openrouter.provider_name`
  - `trace.metadata.openrouter.provider_slug`
- execution:
  - `name`
  - `kind`
  - `status.code`
  - `startTimeUnixNano`
  - `endTimeUnixNano`
  - `gen_ai.operation.name`
  - `gen_ai.response.finish_reason`
- usage and cost:
  - `gen_ai.usage.input_tokens`
  - `gen_ai.usage.output_tokens`
  - `gen_ai.usage.total_tokens`
  - `gen_ai.usage.input_tokens.cached`
  - `gen_ai.usage.output_tokens.reasoning`
  - `gen_ai.usage.input_cost`
  - `gen_ai.usage.output_cost`
  - `gen_ai.usage.total_cost`
  - `trace.metadata.openrouter.input_unit_price`
  - `trace.metadata.openrouter.output_unit_price`
- payload and metadata:
  - `trace.name`
  - `trace.tags`
  - `trace.metadata.environment`
  - `trace.metadata.source`
  - `trace.input`
  - `trace.output`
  - `span.input`
  - `span.output`
  - `gen_ai.prompt`
  - `gen_ai.completion`

## Normalized Record

Use `scripts/openrouter_trace_normalize.py` to convert a raw capture into one or more normalized rows. The current normalized shape includes:

- `openrouter_trace_id`
- `trace_id`
- `span_id`
- `span_name`
- `duration_ms`
- `api_key_name`
- `user_id`
- `provider_slug`
- `request_model`
- `response_model`
- `finish_reason`
- `input_tokens`
- `output_tokens`
- `cached_input_tokens`
- `reasoning_output_tokens`
- `total_tokens`
- `input_cost`
- `output_cost`
- `total_cost`
- `input_unit_price`
- `output_unit_price`
- `request_payload`
- `response_payload`
- `is_test`

## Immediate Design Implications

- Treat the OpenRouter webhook as the source of truth for usage governance.
- Accept OTLP JSON directly; do not invent a custom upstream schema.
- Distinguish `resourceSpans: []` test probes from real spans.
- Preserve raw payloads for replay and parser upgrades.
- Store normalized token and cost fields separately for Prometheus and Grafana.
- Keep prompt/completion capture behind the same privacy mode decision used at the OpenRouter destination.
