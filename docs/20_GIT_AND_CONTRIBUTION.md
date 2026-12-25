# 20 — Git and Contribution Workflow

## Branches

Suggested branch names:
- `main`: stable releases
- `develop`: integration branch, if needed
- `feature/<short-name>`
- `fix/<short-name>`
- `docs/<short-name>`

For a solo portfolio project, a simpler `main` plus short-lived feature branches is acceptable.

## Commit conventions

Use Conventional Commit-style prefixes:
- `feat:`
- `fix:`
- `docs:`
- `test:`
- `refactor:`
- `chore:`
- `security:`

## Before committing

```powershell
git status
git diff --check
```

Run the relevant test and quality commands.

## Repository hygiene

- Commit `.env.example`, never `.env`.
- Exclude `.venv`, `node_modules`, caches, model files, database volumes, and generated artifacts.
- Do not commit private repositories or customer source.
- Keep generated evaluation reports free of secrets.

## Pull request template

### What changed?
Describe the user-visible or internal change.

### Why?
Describe the problem or requirement.

### Validation
List tests and checks run.

### Security impact
Describe permissions, data, execution, or dependency changes.

### Documentation
List updated documents.
