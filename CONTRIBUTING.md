# Contributing to Critiqly

Thank you for contributing. This project prioritises correctness, security, reproducibility, and clear documentation.

## Before making changes

1. Read `README.md` and the relevant architecture document.
2. Check existing issues and the development roadmap.
3. For architectural changes, create or update an Architecture Decision Record (ADR).
4. Keep changes small and focused.

## Development workflow

1. Create a branch from the current development branch.
2. Implement one coherent change.
3. Add or update tests.
4. Run formatting, linting, type checks, and relevant tests.
5. Update documentation and `CHANGELOG.md`.
6. Open a pull request describing the problem, solution, tests, and risks.

## Code expectations

- Use type hints for public Python functions.
- Keep API routes thin; place business logic in services.
- Keep LangGraph nodes focused and independently testable.
- Validate inputs and outputs at system boundaries.
- Do not log credentials, access tokens, repository secrets, or private source code unnecessarily.
- Never add real `.env` files, tokens, private keys, or user data to Git.
- Do not weaken sandbox controls to make a test pass.

## Pull request checklist

- [ ] Scope is clear and limited.
- [ ] Tests cover the changed behaviour.
- [ ] `ruff check` and formatting checks pass.
- [ ] Type checks pass where configured.
- [ ] Documentation is updated.
- [ ] No secrets or personal data are included.
- [ ] Security implications are considered.
- [ ] Any new dependency has a reason and a compatible license.

## Commit messages

Use concise imperative messages, for example:

- `feat: add repository ingestion endpoint`
- `fix: reject paths outside workspace`
- `test: cover patch validation`
- `docs: clarify MCP server permissions`
