from __future__ import annotations

from dataclasses import replace

from scripts.openrouter_webhook_capture import AlertManager, CaptureStore, Config


def _sample_record() -> dict:
    return {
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
                                        {"key": "trace.input", "value": {"stringValue": "{\"messages\":[]}"}},
                                        {"key": "trace.output", "value": {"stringValue": "{\"choices\":[]}"}},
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


def test_capture_store_persists_summary_and_metrics(tmp_path):
    store = CaptureStore(tmp_path / "captures.db")
    record = _sample_record()
    normalized_rows = [
        {
            "received_at": "2026-07-11T12:36:43Z",
            "openrouter_trace_id": "276ff91c-b661-4361-82d6-6002cc13815b",
            "trace_id": "dd4a6bd1a2a9c617c1b90bf928fc6b6f",
            "span_id": "9224582dc1a246ed",
            "invocation_id": "lhr1::7glqz-1783773402506-23157c2732cd",
            "service_name": "openrouter",
            "scope_name": "openrouter",
            "span_name": "Test Generation",
            "span_kind": 3,
            "status_code": 1,
            "duration_ms": 1500.0,
            "trace_name": "Test Trace",
            "trace_tags": ["test", "observability"],
            "user_id": "user_123",
            "entity_id": "user_123",
            "api_key_name": "Test API Key",
            "environment": "test",
            "source": "observability-test-button",
            "provider_name": "OpenAI",
            "provider_slug": "openai",
            "system": "openai",
            "operation_name": "chat",
            "request_model": "openai/gpt-4-turbo",
            "response_model": "openai/gpt-4-turbo",
            "response_id": "resp_123",
            "finish_reason": "stop",
            "input_tokens": 50,
            "output_tokens": 100,
            "total_tokens": 150,
            "cached_input_tokens": 20,
            "reasoning_output_tokens": 10,
            "input_cost": 0.005,
            "output_cost": 0.015,
            "total_cost": 0.02,
            "input_unit_price": 0.0001,
            "output_unit_price": 0.00015,
            "request_max_tokens": 150,
            "request_temperature": 0.7,
            "request_top_p": 1.0,
            "request_payload": {"messages": []},
            "response_payload": {"choices": []},
            "is_test": True,
        }
    ]

    result = store.store(record, normalized_rows, tmp_path / "capture.json")

    assert result["normalized_rows"] == 1
    summary = store.summary()
    assert summary["span_count"] == 1
    assert summary["total_cost"] == 0.02
    assert summary["total_tokens"] == 150
    assert summary["avg_duration_ms"] == 1500.0
    assert summary["test_span_count"] == 1
    assert summary["top_models"][0]["request_model"] == "openai/gpt-4-turbo"
    assert summary["top_api_keys"][0]["api_key_name"] == "Test API Key"

    metrics = store.prometheus_metrics()
    assert "openrouter_webhook_spans_total 1" in metrics
    assert "openrouter_webhook_total_cost_usd 0.02" in metrics
    assert 'openrouter_webhook_model_spans_total{request_model="openai/gpt-4-turbo"} 1' in metrics

    assert (tmp_path / "captures.db").exists()


def _base_config(tmp_path):
    return Config(
        host="127.0.0.1",
        port=8788,
        output_dir=tmp_path,
        db_path=tmp_path / "captures.db",
        bearer_token="",
        secret_header_name="X-Webhook-Signature",
        secret_header_value="",
        path="/openrouter/webhooks/traces",
        slack_bot_token="xoxb-test",
        slack_channel="",
        slack_user_id="U123TEST",
        alert_total_cost_threshold_usd=0.01,
        alert_span_cost_threshold_usd=0.0,
        alert_duration_threshold_ms=0.0,
    )


def _normalized_row():
    return {
        "received_at": "2026-07-11T12:36:43Z",
        "openrouter_trace_id": "276ff91c-b661-4361-82d6-6002cc13815b",
        "trace_id": "dd4a6bd1a2a9c617c1b90bf928fc6b6f",
        "span_id": "9224582dc1a246ed",
        "invocation_id": "lhr1::7glqz-1783773402506-23157c2732cd",
        "service_name": "openrouter",
        "scope_name": "openrouter",
        "span_name": "Test Generation",
        "span_kind": 3,
        "status_code": 1,
        "duration_ms": 1500.0,
        "trace_name": "Test Trace",
        "trace_tags": ["test", "observability"],
        "user_id": "user_123",
        "entity_id": "user_123",
        "api_key_name": "Test API Key",
        "environment": "test",
        "source": "observability-test-button",
        "provider_name": "OpenAI",
        "provider_slug": "openai",
        "system": "openai",
        "operation_name": "chat",
        "request_model": "openai/gpt-4-turbo",
        "response_model": "openai/gpt-4-turbo",
        "response_id": "resp_123",
        "finish_reason": "stop",
        "input_tokens": 50,
        "output_tokens": 100,
        "total_tokens": 150,
        "cached_input_tokens": 20,
        "reasoning_output_tokens": 10,
        "input_cost": 0.005,
        "output_cost": 0.015,
        "total_cost": 0.02,
        "input_unit_price": 0.0001,
        "output_unit_price": 0.00015,
        "request_max_tokens": 150,
        "request_temperature": 0.7,
        "request_top_p": 1.0,
        "request_payload": {"messages": []},
        "response_payload": {"choices": []},
        "is_test": False,
    }


def test_alert_manager_sends_total_cost_alert_once(tmp_path, monkeypatch):
    store = CaptureStore(tmp_path / "captures.db")
    cfg = _base_config(tmp_path)
    row = _normalized_row()
    record = _sample_record()
    store.store(record, [row], tmp_path / "capture.json")

    alerts = AlertManager(cfg, store)
    sent = []
    monkeypatch.setattr(alerts.slack, "send_text", lambda text: sent.append(text) or {"ok": True})
    monkeypatch.setattr(alerts.slack, "resolve_destination", lambda: "D123")

    first = alerts.process([row])
    second = alerts.process([row])

    assert len(first) == 1
    assert second == []
    assert len(sent) == 1
    assert "Total observed cost crossed" in sent[0]


def test_alert_manager_sends_duration_alert(tmp_path, monkeypatch):
    store = CaptureStore(tmp_path / "captures.db")
    cfg = replace(_base_config(tmp_path), alert_total_cost_threshold_usd=0.0, alert_duration_threshold_ms=1000.0)
    row = _normalized_row()
    record = _sample_record()
    store.store(record, [row], tmp_path / "capture.json")

    alerts = AlertManager(cfg, store)
    sent = []
    monkeypatch.setattr(alerts.slack, "send_text", lambda text: sent.append(text) or {"ok": True})
    monkeypatch.setattr(alerts.slack, "resolve_destination", lambda: "D123")

    alert_keys = alerts.process([row])

    assert len(alert_keys) == 1
    assert len(sent) == 1
    assert "Span duration" in sent[0]
