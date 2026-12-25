# 05 — Database Design

## 1. Database

PostgreSQL is the source of truth. Enable the pgvector extension for embedding storage.

## 2. Initial entities

### users
- `id` UUID primary key
- `email` unique, normalised
- `password_hash` nullable when using OAuth-only authentication
- `created_at`, `updated_at`

### workspaces
- `id` UUID primary key
- `owner_id` foreign key to users
- `name`
- `root_path` for local workspace metadata; never expose arbitrary host paths to clients
- `created_at`, `updated_at`

### repositories
- `id` UUID primary key
- `workspace_id` foreign key
- `provider` (`local` or `github`)
- `external_id` nullable
- `name`, `default_branch`
- `index_status`, `last_indexed_at`

### indexed_files
- `id` UUID primary key
- `repository_id` foreign key
- `relative_path`
- `content_hash`
- `language`
- `size_bytes`
- `indexed_at`
- unique `(repository_id, relative_path, content_hash)` as appropriate

### code_chunks
- `id` UUID primary key
- `indexed_file_id` foreign key
- `chunk_index`
- `start_line`, `end_line`
- `content`
- `embedding` vector with dimension matching the configured embedding model
- metadata JSONB

### tasks
- `id` UUID primary key
- `user_id`, `repository_id` foreign keys
- `task_type`, `input_text`, `status`
- `workflow_version`, `model_config`
- `created_at`, `updated_at`, `completed_at`

### task_events
- `id` UUID primary key
- `task_id` foreign key
- `sequence_number`
- `event_type`, `payload` JSONB
- `created_at`

### approvals
- `id` UUID primary key
- `task_id` foreign key
- `action_type`, `action_summary`
- `status` (`pending`, `approved`, `rejected`, `expired`)
- `requested_at`, `decided_at`, `decided_by`

### artifacts
- `id` UUID primary key
- `task_id` foreign key
- `artifact_type`, `storage_path`, `content_hash`
- `created_at`

## 3. Persistence rules

- Store passwords using a modern password-hashing algorithm; never store plaintext.
- Encrypt GitHub tokens at rest or use an OS-backed secret store for local deployments.
- Do not store full repository contents in task event payloads.
- Store patch and test artifacts with restrictive file permissions.
- Apply retention limits to task logs and generated artifacts.
- Use migrations for schema changes.
- Record the embedding model and dimension with index metadata.

## 4. Vector index

Use pgvector cosine distance or another measured metric consistent with the embedding model. Add an approximate index only after measuring query volume and data size. For a small local repository, exact search may be sufficient.

## 5. Checkpoint persistence

Use a supported LangGraph PostgreSQL checkpointer compatible with the pinned LangGraph version. Keep workflow checkpoint data separate from application business entities and document retention.

## 6. Data lifecycle

Repository files are scanned, filtered, chunked, embedded, and stored with hashes. On re-index, unchanged files should be skipped. Deleted files and obsolete chunks should be removed transactionally or marked inactive.

## 7. Privacy

Local repository content is private by default. Do not send it to a remote model provider. UI exports and diagnostic bundles must be reviewed for secrets before sharing.
