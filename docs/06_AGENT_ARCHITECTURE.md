# 06 — Agent Architecture

## 1. Design philosophy

Use a small number of specialised, bounded nodes. Do not create an agent for every trivial function. Deterministic operations belong in normal Python services or tools.

## 2. Agents and responsibilities

### Supervisor / Router
- Classifies task type.
- Selects an allowed workflow.
- Enforces maximum steps and retry budget.
- Cannot bypass approval policies.

### Planner
- Produces a structured plan.
- Identifies files and tools required.
- States assumptions and acceptance checks.
- Does not execute code.

### Repository Analyst
- Retrieves relevant source and documentation.
- Summarises architecture and dependencies.
- Provides file and line references.
- Must distinguish evidence from inference.

### Bug Investigator
- Analyses issue description, logs, and relevant code.
- Produces candidate root causes with confidence and evidence.
- May request additional deterministic inspection.

### Code Implementer
- Produces a unified diff or structured file edits.
- Cannot directly write arbitrary host files.
- Must explain intended changes and affected files.

### Test Engineer
- Selects approved test commands.
- Requests sandbox execution.
- Summarises failures using captured output.
- Cannot relax security controls.

### Reviewer
- Reviews diff, tests, scope, and policy compliance.
- Identifies likely regressions and missing tests.
- Cannot approve its own changes on behalf of the user.

## 3. Shared state

State should contain typed, serialisable data:
- task and repository identifiers
- user request
- plan and current step
- retrieved evidence references
- candidate root causes
- proposed patch artifact reference
- validation findings
- test run reference
- approval status
- bounded messages or summaries
- error and retry metadata

Do not store credentials, full environment variables, or unbounded repository contents in graph state.

## 4. Agent contracts

Every node must define:
- input fields
- output fields
- tools it may call
- maximum model calls
- timeout
- retry policy
- failure behaviour
- validation rules

## 5. Failure handling

Use typed errors for retrieval failure, model timeout, invalid structured output, tool failure, patch validation failure, sandbox timeout, and approval rejection. Fail closed for security-sensitive operations.

## 6. Human control

The model may recommend an action. Only the application policy layer and explicit user approval can authorise a protected write operation.
