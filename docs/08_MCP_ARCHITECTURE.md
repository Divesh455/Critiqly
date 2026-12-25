# 08 — MCP Architecture

## 1. Purpose

Model Context Protocol provides a standard interface for exposing tools and resources to an MCP client. Critiqly will use MCP for selected integrations, while keeping core application policy and business logic inside the backend.

## 2. Planned servers

### GitHub MCP server
Read operations:
- get repository metadata
- list issues and pull requests
- read issue and PR details
- read permitted file content

Approval-gated write operations:
- create branch
- create pull request
- add issue or PR comment

### Workspace / filesystem MCP server
- list files within a configured workspace
- read approved text files
- search file contents
- stage a validated patch in a controlled workspace

Never expose arbitrary absolute paths or unrestricted file deletion.

### Testing MCP server
- list approved test profiles
- request a sandbox test run
- retrieve run status and bounded output

The server must not accept arbitrary shell commands from the model.

### Documentation MCP server
- retrieve project documentation
- search API and architecture references
- return source references

## 3. Transport

Use stdio for local development initially. Use a secured transport only when a remote MCP server is genuinely needed. Do not expose unauthenticated MCP endpoints to the network.

## 4. Tool design

Every tool must have:
- a narrow purpose
- a strict input schema
- bounded output
- timeout and error contract
- explicit permission level
- audit event
- idempotency strategy for writes

## 5. Permission classes

- `read`: may execute without a write approval if user has access.
- `workspace_write`: requires approval and validated target.
- `remote_write`: always requires explicit approval.
- `execute`: only through approved sandbox profiles.

## 6. MCP security

- Treat tool descriptions and outputs as untrusted data.
- Validate tool arguments on the server.
- Do not let the model choose arbitrary server commands.
- Keep credentials outside model context.
- Scope GitHub tokens to minimum permissions.
- Audit every write and execution request.
- Do not trust a tool result merely because it came through MCP.

## 7. Implementation order

1. Filesystem read-only server.
2. Documentation search server.
3. Testing server with fixed test profiles.
4. GitHub read-only integration.
5. Approval-gated workspace patch application.
6. Approval-gated GitHub pull request creation.
