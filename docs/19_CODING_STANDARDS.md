# 19 — Coding Standards

## Python

- Target Python 3.12.
- Use type hints for public functions and service boundaries.
- Use Pydantic for external data validation.
- Prefer small, cohesive modules.
- Use dependency injection for database and model adapters.
- Avoid hidden global mutable state.
- Use structured exceptions and consistent error handling.
- Keep prompts in versioned files or clearly named modules.
- Never place secrets in source code.

## API

- Keep route handlers thin.
- Validate request and response schemas.
- Enforce ownership and permissions in service/policy layers.
- Use pagination and request-size limits.
- Do not return internal stack traces.

## LangGraph

- Use typed state.
- Keep nodes focused and deterministic where possible.
- Bound retries and loops.
- Persist only necessary state.
- Make interrupt/resume paths testable.
- Record workflow and prompt versions.

## Frontend

- Use strict TypeScript.
- Keep API calls in service modules.
- Model loading, error, empty, and success states.
- Avoid unsafe HTML rendering.
- Keep secrets out of browser storage.

## General

- Prefer readable code over clever abstractions.
- Add tests with each feature.
- Document public interfaces.
- Pin dependencies.
- Update changelog for meaningful changes.
