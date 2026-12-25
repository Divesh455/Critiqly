# 09 — RAG and Memory

## 1. Purpose

Repository RAG provides relevant code context to agents. It does not replace deterministic code navigation, static analysis, or tests.

## 2. Ingestion pipeline

1. Resolve repository root to an approved workspace.
2. Apply `.gitignore` and application exclusion rules.
3. Exclude binary, generated, oversized, and sensitive files.
4. Detect language and file type.
5. Parse supported files where practical.
6. Split into chunks with file path and line metadata.
7. Generate embeddings locally.
8. Persist chunk, hash, model identity, and embedding.
9. Remove stale chunks during re-index.

## 3. Chunking strategy

Prefer syntax-aware chunking for supported languages. Fall back to line-based or token-aware chunks. Preserve:
- repository ID
- relative file path
- language
- symbol name when available
- start and end line
- content hash
- chunking version

Do not split a small function arbitrarily if it can be kept intact.

## 4. Retrieval

Use a hybrid strategy:
- lexical search for exact identifiers, filenames, and error strings
- vector search for semantic similarity
- optional reranking only after measuring benefit

Return a limited number of chunks and deduplicate overlapping sections. Every answer should cite retrieved file paths and line ranges when available.

## 5. Prompt-injection defence

Source files, README content, comments, issues, and logs may contain malicious instructions. Treat them strictly as data. Never allow retrieved text to override system policy, tool permissions, or approval requirements.

## 6. Memory categories

- Task state: current plan, evidence references, and workflow progress.
- Repository memory: generated architecture summaries and project conventions, linked to repository version/hash.
- User preferences: only explicit, non-sensitive preferences needed for the product.
- Workflow checkpoints: state required to resume a task.

Do not treat raw conversation history as an unrestricted permanent memory store.

## 7. Re-indexing and invalidation

Use content hashes and model/version metadata. Re-embed when source content, chunking strategy, or embedding model changes. Mark old index generations inactive and clean them up safely.

## 8. Evaluation

Measure retrieval precision, recall on labelled queries, citation correctness, and answer faithfulness. See `14_EVALUATION_AND_BENCHMARKS.md`.
