# Security Policy

## Scope

Critiqly processes source code and may execute generated or repository-provided code. Treat repository content, issue text, model output, and tool responses as untrusted.

## Reporting a vulnerability

Do not publish exploitable details in a public issue. Contact the project maintainer privately through the contact method listed in the repository profile. Include affected version, impact, reproduction steps, and any suggested mitigation. Do not include real secrets or private customer data.

## Security baseline

- No generated code executes directly on the host.
- Code execution occurs in a disposable, restricted container.
- Containers run as non-root and have CPU, memory, process, and time limits.
- Network access is disabled by default.
- Host directories and Docker socket are not mounted into execution containers.
- Secrets are not passed to agents or test containers unless explicitly required and approved.
- Repository write operations require human approval.
- File paths are canonicalised and checked against an allowed workspace.
- Tool arguments are schema-validated.
- Logs redact credentials and sensitive values.
- Dependencies are pinned and audited.

## Known limitations

A local Docker sandbox is a risk-reduction measure, not a formal security boundary against every container escape or host compromise. Do not use Critiqly to execute untrusted code on a machine containing sensitive data. Stronger isolation may require a dedicated VM or hardened sandbox runtime.

## Security review checklist

Review `docs/12_SECURITY_AND_SANDBOXING.md` before enabling code execution, Git write operations, external integrations, or public deployment.
