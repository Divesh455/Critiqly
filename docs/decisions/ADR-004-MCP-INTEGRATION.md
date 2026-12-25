# ADR-004: Use MCP for Explicit Tool Boundaries

- **Status:** Accepted for initial development
- **Date:** 2026-12-23

## Context

The application needs controlled access to GitHub, workspace files, documentation, and test execution. Tool permissions must be explicit and auditable.

## Decision

Use the official MCP SDK for selected tool servers. Keep application policy, identity, approval, and business rules in the backend. Start with local stdio transport.

## Consequences

Positive:
- Standardised tool discovery and invocation.
- Tool servers can be tested independently.
- Clear separation between agent orchestration and integrations.

Negative:
- Additional process lifecycle and protocol handling.
- MCP does not replace authentication, authorisation, or sandboxing.
- Tool outputs remain untrusted.

## Revisit when

A remote MCP transport or additional integrations are required.
