# Critiqly

**Agentic AI Software Engineering Platform**

Critiqly is a local-first developer assistant that helps engineers understand a code repository, investigate issues, propose code changes, run tests in an isolated environment, review results, and prepare changes for human approval.

> **Project status:** Documentation and architecture baseline. Features described here are planned until implemented and verified.

## Goals

- Make repository context searchable through retrieval-augmented generation (RAG).
- Orchestrate bounded software-engineering tasks with LangGraph.
- Expose selected capabilities through custom Model Context Protocol (MCP) servers.
- Use a local LLM through Ollama to avoid per-request API charges.
- Run untrusted generated code in an isolated execution environment.
- Keep developers in control of all repository write operations.

## Non-goals for the initial release

- Fully autonomous merging or deployment.
- Unrestricted shell access to the host machine.
- Guaranteed bug discovery or guaranteed correct patches.
- Support for every programming language and repository host.
- Multi-tenant public SaaS operation.

## Documentation

Start with [`docs/00_PROJECT_OVERVIEW.md`](docs/00_PROJECT_OVERVIEW.md), then read the architecture, security, and development roadmap documents.

## Quick links

- Product requirements: [`docs/01_PRD.md`](docs/01_PRD.md)
- System architecture: [`docs/02_SYSTEM_ARCHITECTURE.md`](docs/02_SYSTEM_ARCHITECTURE.md)
- Agent design: [`docs/06_AGENT_ARCHITECTURE.md`](docs/06_AGENT_ARCHITECTURE.md)
- Security: [`docs/12_SECURITY_AND_SANDBOXING.md`](docs/12_SECURITY_AND_SANDBOXING.md)
- Setup: [`docs/18_SETUP_GUIDE.md`](docs/18_SETUP_GUIDE.md)
- Roadmap: [`docs/17_DEVELOPMENT_ROADMAP.md`](docs/17_DEVELOPMENT_ROADMAP.md)

## Development principles

1. Build a working vertical slice before adding more agents.
2. Prefer deterministic tools for operations that do not need an LLM.
3. Treat repository content and tool output as untrusted input.
4. Validate every generated patch before applying it.
5. Require explicit approval before any external write operation.
6. Measure quality with repeatable evaluations rather than impressive demos.
7. Keep local development possible without paid model APIs.

## License

See [`LICENSE.md`](LICENSE.md). Confirm third-party dependency and model licenses independently before distribution.

## Running the code

See [SETUP.md](SETUP.md) and [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).
