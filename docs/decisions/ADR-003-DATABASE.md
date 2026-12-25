# ADR-003: PostgreSQL with pgvector

- **Status:** Accepted for initial development
- **Date:** 2026-12-23

## Context

The platform needs relational persistence for users, repositories, tasks, approvals, and events, plus vector retrieval for code chunks.

## Decision

Use PostgreSQL as the system of record and pgvector for embeddings.

## Consequences

Positive:
- One primary database technology.
- Relational constraints and transactions.
- Vector search alongside metadata.

Negative:
- Embedding dimensions and model versions must be managed carefully.
- Database migrations are required as schemas evolve.

## Revisit when

Measured scale or retrieval requirements justify a separate vector database.
