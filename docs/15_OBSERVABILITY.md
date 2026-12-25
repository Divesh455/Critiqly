# 15 — Observability

## 1. Goals

Make each task understandable and diagnosable without exposing secrets or unnecessary repository content.

## 2. Structured events

Record events such as:
- task created
- repository retrieval started/completed
- graph node started/completed
- model call started/completed/failed
- MCP tool invoked/completed/failed
- approval requested/decided
- patch validated/applied
- sandbox run started/completed/failed
- task completed/cancelled

Each event should include task ID, timestamp, component, event type, duration where applicable, and safe metadata.

## 3. Traces

Use OpenTelemetry-compatible spans for API requests, graph nodes, model calls, retrieval, MCP calls, and sandbox runs. Propagate trace IDs through task events.

## 4. Metrics

Track request counts, error counts, task duration, model latency, retrieval latency, tool latency, sandbox duration, retries, and resource usage where available.

## 5. Sensitive data

Never record passwords, access tokens, API keys, raw environment variables, or full secret-bearing files. Prefer identifiers and hashes over content.

## 6. Local-first monitoring

Start with structured JSON logs and basic metrics. Add a local OpenTelemetry collector and dashboard only when the basic event model is stable and laptop resources allow it.

## 7. User-facing trace

The task page should show a readable timeline, stage status, evidence references, approval state, and bounded tool summaries. Internal stack traces remain in developer logs.
