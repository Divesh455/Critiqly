export type TaskMode = "auto" | "ask_question" | "investigate_issue";
export type TaskStatus = "queued" | "running" | "awaiting_approval" | "completed" | "failed" | "cancelled";
export type IndexStatus = "not_indexed" | "indexing" | "ready" | "failed";

export interface AuthConfig {
  github_oauth_enabled: boolean;
  password_auth_enabled: boolean;
}

export interface GitHubVerify {
  exists: boolean;
  github_login: string | null;
  display_name: string | null;
  avatar_url: string | null;
  message: string | null;
}

export interface UserProfile {
  id: string;
  email: string;
  github_login: string | null;
  display_name: string | null;
  avatar_url: string | null;
  has_github: boolean;
  github_token_connected?: boolean;
}

export interface Workspace {
  id: string;
  name: string;
}

export interface Repository {
  id: string;
  workspace_id: string;
  name: string;
  provider: string;
  github_repo_id?: string | null;
  github_owner: string | null;
  github_repo: string | null;
  repository_full_name?: string | null;
  default_branch?: string | null;
  last_indexed_commit?: string | null;
  is_private?: boolean;
  index_status: IndexStatus | string;
  index_error: string | null;
  last_indexed_at: string | null;
}

export interface TestRun {
  status: string;
  output: string;
}

export type SourceMode = "general_llm" | "mcp" | "rag" | "hybrid";

export interface TaskResult {
  outcome?: string;
  source_mode?: SourceMode | string;
  answer?: string;
  citations?: string[];
  retrieved?: string[];
  diff?: string;
  explanation?: string;
  reason?: string;
  tests?: TestRun;
  review?: { summary: string; risks: string[]; missing_tests: string[] };
}

export interface Conversation {
  id: string;
  repository_id: string | null;
  title: string;
  created_at: string;
}

export interface Task {
  id: string;
  repository_id: string | null;
  conversation_id: string | null;
  task_type: string;
  input_text: string;
  run_tests: boolean;
  status: TaskStatus | string;
  result: TaskResult | null;
  error: string | null;
  workflow_version: string;
  chat_model: string;
  created_at: string;
  completed_at: string | null;
}

export interface TaskEvent {
  sequence_number: number;
  event_type: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface Approval {
  id: string;
  task_id: string;
  action_type: string;
  action_summary: string;
  action_hash: string;
  status: "pending" | "approved" | "rejected" | "expired" | string;
  created_at: string;
  decided_at: string | null;
}

export interface McpServerInfo {
  id: string;
  name: string;
  mode: string;
  enabled: boolean;
  authenticated?: boolean;
  description: string;
}

export interface GitHubRepoItem {
  github_repo_id?: string | null;
  full_name: string;
  owner: string;
  name: string;
  default_branch?: string | null;
  description: string | null;
  language: string | null;
  private: boolean;
  html_url: string;
}
