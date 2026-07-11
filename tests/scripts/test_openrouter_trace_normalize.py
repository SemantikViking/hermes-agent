from __future__ import annotations

from scripts.openrouter_trace_normalize import normalize_capture


def test_normalize_capture_extracts_control_plane_fields():
    capture = {
        "received_at": "2026-07-11T12:36:43Z",
        "path": "/openrouter/webhooks/traces",
        "client_address": "127.0.0.1",
        "headers": {
            "X-Forwarded-For": "100.31.94.4",
            "X-Invocation-Id": "lhr1::7glqz-1783773402506-23157c2732cd",
        },
        "body_json": {
            "resourceSpans": [
                {
                    "resource": {
                        "attributes": [
                            {"key": "service.name", "value": {"stringValue": "openrouter"}},
                            {
                                "key": "openrouter.trace.id",
                                "value": {"stringValue": "276ff91c-b661-4361-82d6-6002cc13815b"},
                            },
                        ]
                    },
                    "scopeSpans": [
                        {
                            "scope": {"name": "openrouter"},
                            "spans": [
                                {
                                    "traceId": "dd4a6bd1a2a9c617c1b90bf928fc6b6f",
                                    "spanId": "9224582dc1a246ed",
                                    "name": "Test Generation",
                                    "kind": 3,
                                    "startTimeUnixNano": "1783773403021000000",
                                    "endTimeUnixNano": "1783773404521000000",
                                    "status": {"code": 1},
                                    "attributes": [
                                        {"key": "trace.name", "value": {"stringValue": "Test Trace"}},
                                        {"key": "trace.tags", "value": {"stringValue": "[\"test\",\"observability\"]"}},
                                        {"key": "user.id", "value": {"stringValue": "user_123"}},
                                        {"key": "trace.metadata.openrouter.api_key_name", "value": {"stringValue": "Test API Key"}},
                                        {"key": "trace.metadata.openrouter.provider_name", "value": {"stringValue": "OpenAI"}},
                                        {"key": "trace.metadata.openrouter.provider_slug", "value": {"stringValue": "openai"}},
                                        {"key": "gen_ai.system", "value": {"stringValue": "openai"}},
                                        {"key": "gen_ai.operation.name", "value": {"stringValue": "chat"}},
                                        {"key": "gen_ai.request.model", "value": {"stringValue": "openai/gpt-4-turbo"}},
                                        {"key": "gen_ai.response.model", "value": {"stringValue": "openai/gpt-4-turbo"}},
                                        {"key": "gen_ai.response.id", "value": {"stringValue": "resp_123"}},
                                        {"key": "gen_ai.response.finish_reason", "value": {"stringValue": "stop"}},
                                        {"key": "gen_ai.usage.input_tokens", "value": {"intValue": 50}},
                                        {"key": "gen_ai.usage.output_tokens", "value": {"intValue": 100}},
                                        {"key": "gen_ai.usage.total_tokens", "value": {"intValue": 150}},
                                        {"key": "gen_ai.usage.input_tokens.cached", "value": {"intValue": 20}},
                                        {"key": "gen_ai.usage.output_tokens.reasoning", "value": {"intValue": 10}},
                                        {"key": "gen_ai.usage.input_cost", "value": {"doubleValue": 0.005}},
                                        {"key": "gen_ai.usage.output_cost", "value": {"doubleValue": 0.015}},
                                        {"key": "gen_ai.usage.total_cost", "value": {"doubleValue": 0.02}},
                                        {"key": "trace.metadata.openrouter.input_unit_price", "value": {"doubleValue": 0.0001}},
                                        {"key": "trace.metadata.openrouter.output_unit_price", "value": {"doubleValue": 0.00015}},
                                        {"key": "gen_ai.request.max_tokens", "value": {"intValue": 150}},
                                        {"key": "gen_ai.request.temperature", "value": {"doubleValue": 0.7}},
                                        {"key": "gen_ai.request.top_p", "value": {"intValue": 1}},
                                        {
                                            "key": "trace.input",
                                            "value": {"stringValue": "{\"messages\":[{\"role\":\"user\",\"content\":\"What is the capital of France?\"}]}"},
                                        },
                                        {
                                            "key": "trace.output",
                                            "value": {"stringValue": "{\"choices\":[{\"message\":{\"content\":\"Paris\"}}],\"usage\":{\"total_tokens\":150}}"},
                                        },
                                        {"key": "span.metadata.test", "value": {"stringValue": "true"}},
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ]
        },
    }

    normalized = normalize_capture(capture)

    assert len(normalized) == 1
    row = normalized[0]
    assert row["service_name"] == "openrouter"
    assert row["openrouter_trace_id"] == "276ff91c-b661-4361-82d6-6002cc13815b"
    assert row["trace_id"] == "dd4a6bd1a2a9c617c1b90bf928fc6b6f"
    assert row["duration_ms"] == 1500.0
    assert row["api_key_name"] == "Test API Key"
    assert row["provider_slug"] == "openai"
    assert row["request_model"] == "openai/gpt-4-turbo"
    assert row["total_tokens"] == 150
    assert row["cached_input_tokens"] == 20
    assert row["reasoning_output_tokens"] == 10
    assert row["total_cost"] == 0.02
    assert row["input_unit_price"] == 0.0001
    assert row["trace_tags"] == ["test", "observability"]
    assert row["request_payload"]["messages"][0]["content"] == "What is the capital of France?"
    assert row["response_payload"]["choices"][0]["message"]["content"] == "Paris"
    assert row["is_test"] is True
