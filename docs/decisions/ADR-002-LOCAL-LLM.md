# ADR-002: Local-First LLM Inference

- **Status:** Accepted for initial development
- **Date:** 2026-12-23

## Context

The project must avoid paid per-request model APIs and run on an 8 GB RAM laptop.

## Decision

Use Ollama for local inference, with a small coding/chat model and a local embedding model. Access models through an adapter so the application is not coupled to one provider.

## Consequences

Positive:
- No per-request API charges.
- Repository data stays local by default.
- Reproducible model configuration.

Negative:
- Latency and quality depend on local hardware.
- Small models may need stricter task scope and validation.
- Model downloads consume disk space.

## Revisit when

Local model quality or performance is insufficient and an optional provider can be introduced without violating privacy or cost requirements.
