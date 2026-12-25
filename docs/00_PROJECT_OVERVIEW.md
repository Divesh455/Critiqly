# 00 — Project Overview

## 1. Product summary

Critiqly is a local-first agentic software engineering assistant. A developer connects or imports a repository, asks a question or selects an issue, and the system gathers relevant context, proposes a plan, investigates the code, drafts a patch, runs approved checks in a sandbox, and presents evidence for human review.

## 2. Problem

Developers spend time navigating unfamiliar repositories, tracing bugs, locating tests, understanding project conventions, and preparing changes. General-purpose chat assistants often lack reliable repository context, repeatable tool boundaries, execution evidence, and safe approval workflows.

## 3. Proposed solution

Combine repository indexing, semantic and lexical retrieval, deterministic developer tools, bounded LangGraph workflows, MCP integrations, local model inference, sandboxed test execution, and human approval.

## 4. Primary users

- Individual developers working on personal or open-source repositories.
- Students learning software engineering and agentic AI.
- Small development teams evaluating local-first AI tooling.

## 5. Main user journeys

1. Import a local repository or connect a GitHub repository.
2. Index supported source files and project documentation.
3. Ask repository questions with file and line references.
4. Submit a bug report or GitHub issue for investigation.
5. Review the agent's proposed plan and evidence.
6. Approve a patch to be written to a working branch.
7. Run tests and quality checks in a restricted container.
8. Inspect the diff and approve a GitHub pull request draft.

## 6. Product principles

- Local-first and cost-conscious.
- Human-controlled, not blindly autonomous.
- Evidence-backed responses.
- Least-privilege tool access.
- Observable and measurable workflows.
- Modular, testable engineering.

## 7. Initial release boundaries

The first useful release supports one developer, one local workspace at a time, Python repositories, local Ollama inference, PostgreSQL with pgvector, and a small set of read-only and controlled-write tools.

## 8. Success criteria

The project is successful when a developer can import a supported repository, ask a grounded question, investigate a seeded issue, produce a reviewable patch, run a test command in an isolated environment, and inspect a complete execution trace without requiring a paid model API.

See `01_PRD.md` for detailed requirements and `14_EVALUATION_AND_BENCHMARKS.md` for measurement.
