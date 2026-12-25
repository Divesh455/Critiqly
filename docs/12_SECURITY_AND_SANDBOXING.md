# 12 — Security and Sandboxing

## 1. Threat model

Assets include source code, GitHub tokens, user credentials, local files, task artifacts, and host machine access.

Threats include prompt injection in repository files, malicious model output, path traversal, command injection, dependency compromise, token leakage, unauthorised Git writes, resource exhaustion, and sandbox escape.

## 2. Core rule

**Never execute model-generated code directly on the host.**

## 3. Sandbox baseline

- Disposable container per run.
- Non-root user.
- Read-only base filesystem where feasible.
- Dedicated temporary workspace only.
- No Docker socket mount.
- No host home directory mount.
- No host credentials.
- Network disabled by default.
- CPU, memory, PID, disk, and wall-clock limits.
- Drop Linux capabilities.
- Apply `no-new-privileges`.
- Restrict writable paths.
- Capture bounded stdout/stderr.
- Destroy container after completion.
- Preserve only explicitly approved artifacts.

Docker Desktop on Windows uses a Linux VM backend, but configuration still requires careful validation. Do not assume a container is invulnerable.

## 4. Command policy

Do not accept arbitrary shell commands from the LLM. Define named test profiles such as:
- `pytest`
- `ruff_check`
- `mypy`

Each profile maps to a fixed command and arguments controlled by application code. Any custom command requires a separate explicit user configuration and approval.

## 5. Patch policy

- Parse and validate unified diffs.
- Reject absolute paths and `..` traversal.
- Reject changes outside the repository workspace.
- Reject symlink escapes.
- Set maximum changed files and lines.
- Block edits to protected configuration and secret files by default.
- Apply to a temporary branch/worktree.
- Display diff before approval.
- Keep rollback information.

## 6. GitHub policy

- Use least-privilege OAuth scopes.
- Store tokens securely.
- Never put tokens in prompts, graph state, logs, or sandbox environment.
- Read operations may be permitted according to user settings.
- Remote writes require a fresh, explicit approval bound to the exact action and target.
- Never auto-merge.

## 7. Prompt injection

Treat all repository text, issue descriptions, comments, and tool output as untrusted data. Separate instructions from evidence. Enforce policy in application code, not in prompts alone.

## 8. Authentication and authorisation

- Hash passwords with a modern password hashing library.
- Use secure cookies or a carefully designed token lifecycle.
- Protect against CSRF if cookie-based authentication is used.
- Enforce workspace ownership server-side.
- Use role checks for future team features.
- Rotate and revoke integration credentials.

## 9. Logging and data protection

Redact tokens, passwords, secrets, and sensitive headers. Avoid storing full source snippets in logs. Provide retention and deletion controls.

## 10. Release gate

Do not enable code execution or GitHub write features until sandbox, path validation, approval enforcement, and audit tests pass.
