# ADR-001: Use a Modular Monolith Initially

- **Status:** Accepted for initial development
- **Date:** 2026-12-23

## Context

The project needs clear module boundaries but must remain practical to develop and run on a resource-constrained laptop.

## Decision

Use a modular monolith for the FastAPI application, separately runnable MCP server processes, and disposable execution containers.

## Consequences

Positive:
- Lower operational complexity.
- Easier local debugging.
- Clear internal module boundaries.
- Can extract workers/services later.

Negative:
- The backend process remains a shared deployment unit initially.
- Module boundaries must be enforced through code review and tests.

## Revisit when

Measured load, team boundaries, or isolation requirements justify service extraction.
