#!/usr/bin/env python3
"""Standalone OpenRouter webhook receiver with storage and Prometheus export."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sqlite3
import sys
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.openrouter_trace_normalize import normalize_capture


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


@dataclass(frozen=True)
class Config:
    host: str
    port: int
    output_dir: Path
    db_path: Path
    bearer_token: str
    secret_header_name: str
    secret_header_value: str
    path: str
    slack_bot_token: str
    slack_channel: str
    slack_user_id: str
    alert_total_cost_threshold_usd: float
    alert_span_cost_threshold_usd: float
    alert_duration_threshold_ms: float


class CaptureStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(
                """
                PRAGMA journal_mode=WAL;

                CREATE TABLE IF NOT EXISTS raw_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    received_at TEXT NOT NULL,
                    request_path TEXT NOT NULL,
                    invocation_id TEXT,
                    openrouter_trace_id TEXT,
                    is_test_connection INTEGER NOT NULL DEFAULT 0,
                    raw_path TEXT NOT NULL,
                    capture_file_path TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS normalized_spans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    raw_request_id INTEGER NOT NULL REFERENCES raw_requests(id) ON DELETE CASCADE,
                    received_at TEXT NOT NULL,
                    openrouter_trace_id TEXT,
                    trace_id TEXT,
                    span_id TEXT,
                    invocation_id TEXT,
                    service_name TEXT,
                    scope_name TEXT,
                    span_name TEXT,
                    span_kind INTEGER,
                    status_code INTEGER,
                    duration_ms REAL,
                    trace_name TEXT,
                    trace_tags_json TEXT,
                    user_id TEXT,
                    entity_id TEXT,
                    api_key_name TEXT,
                    environment TEXT,
                    source TEXT,
                    provider_name TEXT,
                    provider_slug TEXT,
                    system_name TEXT,
                    operation_name TEXT,
                    request_model TEXT,
                    response_model TEXT,
                    response_id TEXT,
                    finish_reason TEXT,
                    input_tokens INTEGER,
                    output_tokens INTEGER,
                    total_tokens INTEGER,
                    cached_input_tokens INTEGER,
                    reasoning_output_tokens INTEGER,
                    input_cost REAL,
                    output_cost REAL,
                    total_cost REAL,
                    input_unit_price REAL,
                    output_unit_price REAL,
                    request_max_tokens INTEGER,
                    request_temperature REAL,
                    request_top_p REAL,
                    request_payload_json TEXT,
                    response_payload_json TEXT,
                    is_test INTEGER NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_normalized_received_at
                    ON normalized_spans(received_at);
                CREATE INDEX IF NOT EXISTS idx_normalized_request_model
                    ON normalized_spans(request_model);
                CREATE INDEX IF NOT EXISTS idx_normalized_api_key_name
                    ON normalized_spans(api_key_name);

                CREATE TABLE IF NOT EXISTS alerts_sent (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    alert_key TEXT NOT NULL UNIQUE,
                    alert_type TEXT NOT NULL,
                    sent_at TEXT NOT NULL,
                    destination TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                """
            )

    def store(self, record: dict[str, Any], normalized_rows: list[dict[str, Any]], out_path: Path) -> dict[str, Any]:
        invocation_id = (record.get("headers") or {}).get("X-Invocation-Id")
        body = record.get("body_json") or {}
        resource_spans = body.get("resourceSpans") or []
        openrouter_trace_id = None
        if resource_spans:
            attrs = ((resource_spans[0].get("resource") or {}).get("attributes") or [])
            for item in attrs:
                if item.get("key") == "openrouter.trace.id":
                    openrouter_trace_id = ((item.get("value") or {}).get("stringValue"))
                    break

        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO raw_requests (
                    received_at, request_path, invocation_id, openrouter_trace_id,
                    is_test_connection, raw_path, capture_file_path, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.get("received_at"),
                    record.get("path"),
                    invocation_id,
                    openrouter_trace_id,
                    1 if (record.get("headers") or {}).get("X-Test-Connection") == "true" else 0,
                    record.get("path"),
                    str(out_path),
                    _json_dumps(record),
                ),
            )
            raw_request_id = int(cur.lastrowid)
            for row in normalized_rows:
                conn.execute(
                    """
                    INSERT INTO normalized_spans (
                        raw_request_id, received_at, openrouter_trace_id, trace_id, span_id,
                        invocation_id, service_name, scope_name, span_name, span_kind,
                        status_code, duration_ms, trace_name, trace_tags_json, user_id,
                        entity_id, api_key_name, environment, source, provider_name,
                        provider_slug, system_name, operation_name, request_model,
                        response_model, response_id, finish_reason, input_tokens,
                        output_tokens, total_tokens, cached_input_tokens,
                        reasoning_output_tokens, input_cost, output_cost, total_cost,
                        input_unit_price, output_unit_price, request_max_tokens,
                        request_temperature, request_top_p, request_payload_json,
                        response_payload_json, is_test
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        raw_request_id,
                        row.get("received_at"),
                        row.get("openrouter_trace_id"),
                        row.get("trace_id"),
                        row.get("span_id"),
                        row.get("invocation_id"),
                        row.get("service_name"),
                        row.get("scope_name"),
                        row.get("span_name"),
                        row.get("span_kind"),
                        row.get("status_code"),
                        row.get("duration_ms"),
                        row.get("trace_name"),
                        _json_dumps(row.get("trace_tags")),
                        row.get("user_id"),
                        row.get("entity_id"),
                        row.get("api_key_name"),
                        row.get("environment"),
                        row.get("source"),
                        row.get("provider_name"),
                        row.get("provider_slug"),
                        row.get("system"),
                        row.get("operation_name"),
                        row.get("request_model"),
                        row.get("response_model"),
                        row.get("response_id"),
                        row.get("finish_reason"),
                        row.get("input_tokens"),
                        row.get("output_tokens"),
                        row.get("total_tokens"),
                        row.get("cached_input_tokens"),
                        row.get("reasoning_output_tokens"),
                        row.get("input_cost"),
                        row.get("output_cost"),
                        row.get("total_cost"),
                        row.get("input_unit_price"),
                        row.get("output_unit_price"),
                        row.get("request_max_tokens"),
                        row.get("request_temperature"),
                        row.get("request_top_p"),
                        _json_dumps(row.get("request_payload")),
                        _json_dumps(row.get("response_payload")),
                        1 if row.get("is_test") else 0,
                    ),
                )
        return {
            "raw_request_id": raw_request_id,
            "normalized_rows": len(normalized_rows),
            "openrouter_trace_id": openrouter_trace_id,
        }

    def summary(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS span_count,
                    COALESCE(SUM(total_cost), 0) AS total_cost,
                    COALESCE(SUM(total_tokens), 0) AS total_tokens,
                    COALESCE(SUM(input_tokens), 0) AS input_tokens,
                    COALESCE(SUM(output_tokens), 0) AS output_tokens,
                    COALESCE(AVG(duration_ms), 0) AS avg_duration_ms,
                    COALESCE(SUM(CASE WHEN is_test = 1 THEN 1 ELSE 0 END), 0) AS test_span_count
                FROM normalized_spans
                """
            ).fetchone()
            top_models = conn.execute(
                """
                SELECT request_model, COUNT(*) AS span_count, COALESCE(SUM(total_cost), 0) AS total_cost
                FROM normalized_spans
                GROUP BY request_model
                ORDER BY span_count DESC, request_model ASC
                LIMIT 5
                """
            ).fetchall()
            top_api_keys = conn.execute(
                """
                SELECT api_key_name, COUNT(*) AS span_count, COALESCE(SUM(total_cost), 0) AS total_cost
                FROM normalized_spans
                GROUP BY api_key_name
                ORDER BY span_count DESC, api_key_name ASC
                LIMIT 5
                """
            ).fetchall()
            return {
                "span_count": int(row["span_count"]),
                "total_cost": float(row["total_cost"]),
                "total_tokens": int(row["total_tokens"]),
                "input_tokens": int(row["input_tokens"]),
                "output_tokens": int(row["output_tokens"]),
                "avg_duration_ms": float(row["avg_duration_ms"]),
                "test_span_count": int(row["test_span_count"]),
                "top_models": [
                    {
                        "request_model": item["request_model"],
                        "span_count": int(item["span_count"]),
                        "total_cost": float(item["total_cost"]),
                    }
                    for item in top_models
                ],
                "top_api_keys": [
                    {
                        "api_key_name": item["api_key_name"],
                        "span_count": int(item["span_count"]),
                        "total_cost": float(item["total_cost"]),
                    }
                    for item in top_api_keys
                ],
            }

    def prometheus_metrics(self) -> str:
        summary = self.summary()
        lines = [
            "# HELP openrouter_webhook_spans_total Number of normalized OpenRouter spans received.",
            "# TYPE openrouter_webhook_spans_total counter",
            f"openrouter_webhook_spans_total {summary['span_count']}",
            "# HELP openrouter_webhook_test_spans_total Number of normalized OpenRouter test spans received.",
            "# TYPE openrouter_webhook_test_spans_total counter",
            f"openrouter_webhook_test_spans_total {summary['test_span_count']}",
            "# HELP openrouter_webhook_total_cost_usd Total observed OpenRouter cost in USD.",
            "# TYPE openrouter_webhook_total_cost_usd counter",
            f"openrouter_webhook_total_cost_usd {summary['total_cost']}",
            "# HELP openrouter_webhook_tokens_total Total observed OpenRouter tokens.",
            "# TYPE openrouter_webhook_tokens_total counter",
            f"openrouter_webhook_tokens_total {summary['total_tokens']}",
            "# HELP openrouter_webhook_input_tokens_total Total observed OpenRouter input tokens.",
            "# TYPE openrouter_webhook_input_tokens_total counter",
            f"openrouter_webhook_input_tokens_total {summary['input_tokens']}",
            "# HELP openrouter_webhook_output_tokens_total Total observed OpenRouter output tokens.",
            "# TYPE openrouter_webhook_output_tokens_total counter",
            f"openrouter_webhook_output_tokens_total {summary['output_tokens']}",
            "# HELP openrouter_webhook_avg_duration_ms Average observed span duration in milliseconds.",
            "# TYPE openrouter_webhook_avg_duration_ms gauge",
            f"openrouter_webhook_avg_duration_ms {summary['avg_duration_ms']}",
        ]
        with self._lock, self._connect() as conn:
            for item in conn.execute(
                """
                SELECT request_model, COUNT(*) AS span_count, COALESCE(SUM(total_cost), 0) AS total_cost
                FROM normalized_spans
                GROUP BY request_model
                ORDER BY request_model ASC
                """
            ):
                model = _prometheus_label(item["request_model"] or "unknown")
                lines.append(f'openrouter_webhook_model_spans_total{{request_model="{model}"}} {int(item["span_count"])}')
                lines.append(f'openrouter_webhook_model_cost_usd{{request_model="{model}"}} {float(item["total_cost"])}')
        return "\n".join(lines) + "\n"

    def record_alert(self, *, alert_key: str, alert_type: str, destination: str, payload: dict[str, Any]) -> bool:
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT 1 FROM alerts_sent WHERE alert_key = ?",
                (alert_key,),
            ).fetchone()
            if existing:
                return False
            conn.execute(
                """
                INSERT INTO alerts_sent (alert_key, alert_type, sent_at, destination, payload_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (alert_key, alert_type, _utc_now(), destination, _json_dumps(payload)),
            )
            return True


class SlackAlertClient:
    def __init__(self, bot_token: str, *, channel: str = "", user_id: str = ""):
        self.bot_token = bot_token.strip()
        self.channel = channel.strip()
        self.user_id = user_id.strip()

    @property
    def enabled(self) -> bool:
        return bool(self.bot_token and (self.channel or self.user_id))

    def _api_call(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"https://slack.com/api/{method}",
            data=body,
            headers={
                "Authorization": f"Bearer {self.bot_token}",
                "Content-Type": "application/json; charset=utf-8",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Slack API {method} failed with HTTP {exc.code}: {detail[:300]}") from exc

    def resolve_destination(self) -> str:
        if self.channel:
            return self.channel
        response = self._api_call("conversations.open", {"users": self.user_id})
        if not response.get("ok"):
            raise RuntimeError(f"Slack conversations.open failed: {response.get('error', 'unknown_error')}")
        channel_id = str(((response.get("channel") or {}).get("id") or "")).strip()
        if not channel_id:
            raise RuntimeError("Slack conversations.open returned no channel id")
        return channel_id

    def send_text(self, text: str) -> dict[str, Any]:
        channel = self.resolve_destination()
        response = self._api_call("chat.postMessage", {"channel": channel, "text": text})
        if not response.get("ok"):
            raise RuntimeError(f"Slack chat.postMessage failed: {response.get('error', 'unknown_error')}")
        return response


class AlertManager:
    def __init__(self, cfg: Config, store: CaptureStore):
        self.cfg = cfg
        self.store = store
        self.slack = SlackAlertClient(
            cfg.slack_bot_token,
            channel=cfg.slack_channel,
            user_id=cfg.slack_user_id,
        )

    def process(self, normalized_rows: list[dict[str, Any]]) -> list[str]:
        if not self.slack.enabled:
            return []

        sent: list[str] = []
        summary = self.store.summary()

        if (
            self.cfg.alert_total_cost_threshold_usd > 0
            and summary["total_cost"] >= self.cfg.alert_total_cost_threshold_usd
        ):
            alert_key = f"total_cost:{self.cfg.alert_total_cost_threshold_usd}"
            payload = {
                "type": "total_cost_threshold",
                "threshold_usd": self.cfg.alert_total_cost_threshold_usd,
                "observed_total_cost_usd": summary["total_cost"],
                "observed_spans": summary["span_count"],
                "top_model": (summary["top_models"][0]["request_model"] if summary["top_models"] else None),
                "top_api_key": (summary["top_api_keys"][0]["api_key_name"] if summary["top_api_keys"] else None),
            }
            if self.store.record_alert(
                alert_key=alert_key,
                alert_type="total_cost_threshold",
                destination=self.slack.channel or self.slack.user_id,
                payload=payload,
            ):
                self.slack.send_text(self._render_total_cost_alert(payload))
                sent.append(alert_key)

        for row in normalized_rows:
            span_cost = float(row.get("total_cost") or 0.0)
            duration_ms = float(row.get("duration_ms") or 0.0)
            if self.cfg.alert_span_cost_threshold_usd > 0 and span_cost >= self.cfg.alert_span_cost_threshold_usd:
                alert_key = f"span_cost:{row.get('trace_id')}:{row.get('span_id')}:{self.cfg.alert_span_cost_threshold_usd}"
                payload = {"type": "span_cost_threshold", "row": row, "threshold_usd": self.cfg.alert_span_cost_threshold_usd}
                if self.store.record_alert(
                    alert_key=alert_key,
                    alert_type="span_cost_threshold",
                    destination=self.slack.channel or self.slack.user_id,
                    payload=payload,
                ):
                    self.slack.send_text(self._render_span_alert(row, kind="cost", threshold=self.cfg.alert_span_cost_threshold_usd))
                    sent.append(alert_key)
            if self.cfg.alert_duration_threshold_ms > 0 and duration_ms >= self.cfg.alert_duration_threshold_ms:
                alert_key = f"duration:{row.get('trace_id')}:{row.get('span_id')}:{self.cfg.alert_duration_threshold_ms}"
                payload = {"type": "duration_threshold", "row": row, "threshold_ms": self.cfg.alert_duration_threshold_ms}
                if self.store.record_alert(
                    alert_key=alert_key,
                    alert_type="duration_threshold",
                    destination=self.slack.channel or self.slack.user_id,
                    payload=payload,
                ):
                    self.slack.send_text(self._render_span_alert(row, kind="duration", threshold=self.cfg.alert_duration_threshold_ms))
                    sent.append(alert_key)
        return sent

    @staticmethod
    def _render_total_cost_alert(payload: dict[str, Any]) -> str:
        return (
            "*OpenRouter control-plane alert*\n"
            f"Total observed cost crossed `${payload['threshold_usd']:.2f}`.\n"
            f"Observed total cost: `${payload['observed_total_cost_usd']:.6f}` across `{payload['observed_spans']}` spans.\n"
            f"Top model: `{payload.get('top_model') or 'unknown'}`\n"
            f"Top API key: `{payload.get('top_api_key') or 'unknown'}`"
        )

    @staticmethod
    def _render_span_alert(row: dict[str, Any], *, kind: str, threshold: float) -> str:
        if kind == "cost":
            trigger = f"Span cost `${float(row.get('total_cost') or 0.0):.6f}` crossed `${threshold:.2f}`"
        else:
            trigger = f"Span duration `{float(row.get('duration_ms') or 0.0):.1f} ms` crossed `{threshold:.0f} ms`"
        return (
            "*OpenRouter control-plane alert*\n"
            f"{trigger}\n"
            f"Model: `{row.get('request_model') or 'unknown'}`\n"
            f"API key: `{row.get('api_key_name') or 'unknown'}`\n"
            f"User: `{row.get('user_id') or 'unknown'}`\n"
            f"Trace: `{row.get('openrouter_trace_id') or row.get('trace_id') or 'unknown'}`"
        )


def _prometheus_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


class _Handler(BaseHTTPRequestHandler):
    server_version = "OpenRouterWebhookCapture/0.2"

    @property
    def cfg(self) -> Config:
        return self.server.cfg  # type: ignore[attr-defined]

    @property
    def store(self) -> CaptureStore:
        return self.server.store  # type: ignore[attr-defined]

    @property
    def alerts(self) -> AlertManager:
        return self.server.alerts  # type: ignore[attr-defined]

    def do_GET(self) -> None:
        if self.path.rstrip("/") == "/health":
            self._send_json(200, {"ok": True, "service": "openrouter-webhook-capture"})
            return
        if self.path.rstrip("/") == "/summary":
            self._send_json(200, self.store.summary())
            return
        if self.path.rstrip("/") == "/metrics":
            metrics = self.store.prometheus_metrics().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(metrics)))
            self.end_headers()
            self.wfile.write(metrics)
            return
        self._send_json(404, {"ok": False, "error": "not_found"})

    def do_POST(self) -> None:
        if self._normalize_path(self.path) != self._normalize_path(self.cfg.path):
            self._send_json(404, {"ok": False, "error": "wrong_path"})
            return

        auth_error = self._check_auth()
        if auth_error:
            self._send_json(401, {"ok": False, "error": auth_error})
            return

        try:
            raw_length = self.headers.get("Content-Length", "0")
            length = max(0, int(raw_length))
        except ValueError:
            self._send_json(400, {"ok": False, "error": "bad_content_length"})
            return

        body = self.rfile.read(length)
        record = {
            "received_at": _utc_now(),
            "method": self.command,
            "path": self.path,
            "client_address": self.client_address[0] if self.client_address else "",
            "headers": {key: value for key, value in self.headers.items()},
            "body_text": body.decode("utf-8", errors="replace"),
            "body_json": self._try_parse_json(body),
        }

        self.cfg.output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        suffix = secrets.token_hex(4)
        out_path = self.cfg.output_dir / f"openrouter-trace-{stamp}-{suffix}.json"
        out_path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        normalized_rows = normalize_capture(record)
        store_result = self.store.store(record, normalized_rows, out_path)
        alert_keys = self.alerts.process(normalized_rows)

        sys.stdout.write(
            f"[capture] wrote {out_path} rows={store_result['normalized_rows']}"
            f" trace={store_result.get('openrouter_trace_id') or '-'}"
            f" alerts={len(alert_keys)}\n"
        )
        sys.stdout.flush()

        self._send_json(
            200,
            {
                "ok": True,
                "stored": str(out_path),
                "raw_request_id": store_result["raw_request_id"],
                "normalized_rows": store_result["normalized_rows"],
                "alerts_sent": len(alert_keys),
            },
        )

    def log_message(self, fmt: str, *args) -> None:
        sys.stdout.write(f"[http] {self.address_string()} - {fmt % args}\n")
        sys.stdout.flush()

    def _check_auth(self) -> Optional[str]:
        if self.cfg.bearer_token:
            auth = self.headers.get("Authorization", "")
            expected = f"Bearer {self.cfg.bearer_token}"
            if auth != expected:
                return "bad_bearer_token"
        if self.cfg.secret_header_name and self.cfg.secret_header_value:
            actual = self.headers.get(self.cfg.secret_header_name, "")
            if actual != self.cfg.secret_header_value:
                return f"bad_{self.cfg.secret_header_name.lower().replace('-', '_')}"
        return None

    @staticmethod
    def _try_parse_json(body: bytes):
        try:
            return json.loads(body.decode("utf-8"))
        except Exception:
            return None

    @staticmethod
    def _normalize_path(value: str) -> str:
        if not value:
            return "/"
        if value == "/":
            return value
        return value.rstrip("/") or "/"

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture OpenRouter webhook test payloads.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument(
        "--output-dir",
        default=str(Path("tmp") / "openrouter-webhook-captures"),
        help="Directory where captured requests are written.",
    )
    parser.add_argument(
        "--db-path",
        default=str(Path("tmp") / "openrouter-webhook-captures" / "captures.db"),
        help="SQLite database for normalized rows and rollups.",
    )
    parser.add_argument("--bearer-token", default=os.getenv("OPENROUTER_CAPTURE_BEARER", ""))
    parser.add_argument(
        "--secret-header-name",
        default=os.getenv("OPENROUTER_CAPTURE_SECRET_HEADER", "X-Webhook-Signature"),
    )
    parser.add_argument(
        "--secret-header-value",
        default=os.getenv("OPENROUTER_CAPTURE_SECRET_VALUE", ""),
    )
    parser.add_argument("--path", default="/openrouter/webhooks/traces")
    parser.add_argument("--slack-bot-token", default=os.getenv("OPENROUTER_ALERT_SLACK_BOT_TOKEN", ""))
    parser.add_argument("--slack-channel", default=os.getenv("OPENROUTER_ALERT_SLACK_CHANNEL", ""))
    parser.add_argument("--slack-user-id", default=os.getenv("OPENROUTER_ALERT_SLACK_USER_ID", ""))
    parser.add_argument(
        "--alert-total-cost-threshold-usd",
        type=float,
        default=float(os.getenv("OPENROUTER_ALERT_TOTAL_COST_THRESHOLD_USD", "0") or "0"),
    )
    parser.add_argument(
        "--alert-span-cost-threshold-usd",
        type=float,
        default=float(os.getenv("OPENROUTER_ALERT_SPAN_COST_THRESHOLD_USD", "0") or "0"),
    )
    parser.add_argument(
        "--alert-duration-threshold-ms",
        type=float,
        default=float(os.getenv("OPENROUTER_ALERT_DURATION_THRESHOLD_MS", "0") or "0"),
    )
    args = parser.parse_args()

    cfg = Config(
        host=args.host,
        port=args.port,
        output_dir=Path(args.output_dir).resolve(),
        db_path=Path(args.db_path).resolve(),
        bearer_token=args.bearer_token.strip(),
        secret_header_name=args.secret_header_name.strip(),
        secret_header_value=args.secret_header_value.strip(),
        path=args.path,
        slack_bot_token=args.slack_bot_token.strip(),
        slack_channel=args.slack_channel.strip(),
        slack_user_id=args.slack_user_id.strip(),
        alert_total_cost_threshold_usd=args.alert_total_cost_threshold_usd,
        alert_span_cost_threshold_usd=args.alert_span_cost_threshold_usd,
        alert_duration_threshold_ms=args.alert_duration_threshold_ms,
    )

    httpd = ThreadingHTTPServer((cfg.host, cfg.port), _Handler)
    httpd.cfg = cfg  # type: ignore[attr-defined]
    httpd.store = CaptureStore(cfg.db_path)  # type: ignore[attr-defined]
    httpd.alerts = AlertManager(cfg, httpd.store)  # type: ignore[attr-defined]

    sys.stdout.write(
        "[capture] listening on "
        f"http://{cfg.host}:{cfg.port}{cfg.path}\n"
        f"[capture] health: http://{cfg.host}:{cfg.port}/health\n"
        f"[capture] summary: http://{cfg.host}:{cfg.port}/summary\n"
        f"[capture] metrics: http://{cfg.host}:{cfg.port}/metrics\n"
        f"[capture] output: {cfg.output_dir}\n"
        f"[capture] db: {cfg.db_path}\n"
    )
    if cfg.bearer_token:
        sys.stdout.write("[capture] bearer auth enabled\n")
    if cfg.secret_header_name and cfg.secret_header_value:
        sys.stdout.write(f"[capture] header secret enabled: {cfg.secret_header_name}\n")
    if cfg.slack_bot_token and (cfg.slack_channel or cfg.slack_user_id):
        sys.stdout.write(
            "[capture] slack alerts enabled"
            f" destination={'channel' if cfg.slack_channel else 'user'}\n"
        )
    sys.stdout.flush()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
