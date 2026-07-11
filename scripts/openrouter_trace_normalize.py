#!/usr/bin/env python3
"""Normalize OpenRouter observability webhook captures into control-plane rows."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _attr_value(value: dict[str, Any]) -> Any:
    if not isinstance(value, dict):
        return value
    for key in ("stringValue", "intValue", "doubleValue", "boolValue"):
        if key in value:
            return value[key]
    if "arrayValue" in value:
        values = value["arrayValue"].get("values", [])
        return [_attr_value(item) for item in values]
    return value


def _attrs_to_map(attributes: list[dict[str, Any]] | None) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for item in attributes or []:
        key = item.get("key")
        if not key:
            continue
        result[str(key)] = _attr_value(item.get("value", {}))
    return result


def _parse_json_string(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text or text[0] not in "[{":
        return value
    try:
        return json.loads(text)
    except Exception:
        return value


def _safe_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _duration_ms(start_ns: Any, end_ns: Any) -> float | None:
    start = _safe_int(start_ns)
    end = _safe_int(end_ns)
    if start is None or end is None or end < start:
        return None
    return (end - start) / 1_000_000


def normalize_capture(capture: dict[str, Any]) -> list[dict[str, Any]]:
    body = capture.get("body_json") or {}
    resource_spans = body.get("resourceSpans") or []
    records: list[dict[str, Any]] = []

    for resource_span in resource_spans:
        resource_attrs = _attrs_to_map((resource_span.get("resource") or {}).get("attributes"))
        for scope_span in resource_span.get("scopeSpans") or []:
            scope_name = (scope_span.get("scope") or {}).get("name")
            for span in scope_span.get("spans") or []:
                attrs = _attrs_to_map(span.get("attributes"))
                usage_total_tokens = _safe_int(attrs.get("gen_ai.usage.total_tokens"))
                usage_input_tokens = _safe_int(attrs.get("gen_ai.usage.input_tokens"))
                usage_output_tokens = _safe_int(attrs.get("gen_ai.usage.output_tokens"))
                record = {
                    "received_at": capture.get("received_at"),
                    "path": capture.get("path"),
                    "client_ip": capture.get("headers", {}).get("X-Forwarded-For") or capture.get("client_address"),
                    "invocation_id": capture.get("headers", {}).get("X-Invocation-Id"),
                    "service_name": resource_attrs.get("service.name"),
                    "openrouter_trace_id": resource_attrs.get("openrouter.trace.id"),
                    "scope_name": scope_name,
                    "trace_id": span.get("traceId"),
                    "span_id": span.get("spanId"),
                    "span_name": span.get("name"),
                    "span_kind": span.get("kind"),
                    "status_code": (span.get("status") or {}).get("code"),
                    "duration_ms": _duration_ms(span.get("startTimeUnixNano"), span.get("endTimeUnixNano")),
                    "trace_name": attrs.get("trace.name"),
                    "trace_tags": _parse_json_string(attrs.get("trace.tags")),
                    "user_id": attrs.get("user.id") or attrs.get("trace.metadata.openrouter.user_id"),
                    "entity_id": attrs.get("trace.metadata.openrouter.entity_id"),
                    "api_key_name": attrs.get("trace.metadata.openrouter.api_key_name"),
                    "environment": attrs.get("trace.metadata.environment"),
                    "source": attrs.get("trace.metadata.source"),
                    "provider_name": attrs.get("trace.metadata.openrouter.provider_name"),
                    "provider_slug": attrs.get("trace.metadata.openrouter.provider_slug"),
                    "system": attrs.get("gen_ai.system"),
                    "operation_name": attrs.get("gen_ai.operation.name"),
                    "request_model": attrs.get("gen_ai.request.model"),
                    "response_model": attrs.get("gen_ai.response.model"),
                    "response_id": attrs.get("gen_ai.response.id"),
                    "finish_reason": attrs.get("gen_ai.response.finish_reason") or attrs.get("trace.metadata.openrouter.finish_reason"),
                    "input_tokens": usage_input_tokens,
                    "output_tokens": usage_output_tokens,
                    "total_tokens": usage_total_tokens,
                    "cached_input_tokens": _safe_int(attrs.get("gen_ai.usage.input_tokens.cached")),
                    "reasoning_output_tokens": _safe_int(attrs.get("gen_ai.usage.output_tokens.reasoning")),
                    "input_cost": _safe_float(attrs.get("gen_ai.usage.input_cost")),
                    "output_cost": _safe_float(attrs.get("gen_ai.usage.output_cost")),
                    "total_cost": _safe_float(attrs.get("gen_ai.usage.total_cost")),
                    "input_unit_price": _safe_float(attrs.get("trace.metadata.openrouter.input_unit_price")),
                    "output_unit_price": _safe_float(attrs.get("trace.metadata.openrouter.output_unit_price")),
                    "request_max_tokens": _safe_int(attrs.get("gen_ai.request.max_tokens")),
                    "request_temperature": _safe_float(attrs.get("gen_ai.request.temperature")),
                    "request_top_p": _safe_float(attrs.get("gen_ai.request.top_p")),
                    "request_payload": _parse_json_string(attrs.get("trace.input") or attrs.get("span.input") or attrs.get("gen_ai.prompt")),
                    "response_payload": _parse_json_string(attrs.get("trace.output") or attrs.get("span.output") or attrs.get("gen_ai.completion")),
                    "is_test": str(attrs.get("span.metadata.test", "")).lower() == "true",
                }
                records.append(record)

    return records


def main() -> int:
    parser = argparse.ArgumentParser(description="Normalize OpenRouter webhook captures.")
    parser.add_argument("capture", help="Path to a capture JSON file.")
    args = parser.parse_args()

    capture_path = Path(args.capture)
    capture = json.loads(capture_path.read_text(encoding="utf-8"))
    normalized = normalize_capture(capture)
    print(json.dumps(normalized, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
