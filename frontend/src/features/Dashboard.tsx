import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { ErrorText } from "../components/ErrorText";
import {
  BookIcon,
  CloseIcon,
  FolderIcon,
  GitHubIcon,
  LogoMark,
  MenuIcon,
  PlusIcon,
  SendIcon,
  SpinnerIcon,
  TerminalIcon,
} from "../components/Icons";
import { useApi } from "../hooks/useApi";
import { api } from "../services/api";
import type {
  Conversation,
  GitHubRepoItem,
  Repository,
  Task,
  TaskMode,
  UserProfile,
  Workspace,
} from "../types/api";
import { TaskView } from "./TaskView";

const STARTERS = [
  {
    title: "Architecture",
    prompt: "List the files and explain the overall project architecture",
    mode: "auto" as TaskMode,
    icon: "filesystem",
  },
  {
    title: "Setup & Docs",
    prompt: "Search the README and docs to explain how to set up and run this project",
    mode: "auto" as TaskMode,
    icon: "documentation",
  },
  {
    title: "Open Issues",
    prompt: "Show open GitHub issues for this repository",
    mode: "ask_question" as TaskMode,
    icon: "github",
  },
  {
    title: "Find & Fix Bugs",
    prompt: "Find likely bugs or missing error handling in the core code and propose a fix",
    mode: "investigate_issue" as TaskMode,
    icon: "testing",
  },
];

function dotClass(status: string) {
  switch (status) {
    case "ready":
    case "completed":
      return "bg-cyan-400 shadow-[0_0_8px_rgba(34,211,238,0.65)]";
    case "indexing":
    case "running":
    case "queued":
      return "bg-sky-400 animate-pulse";
    case "awaiting_approval":
      return "bg-amber-400";
    case "failed":
    case "cancelled":
      return "bg-rose-400";
    default:
      return "bg-slate-600";
  }
}

function starterIcon(id: string) {
  switch (id) {
    case "documentation":
      return <BookIcon className="h-4 w-4 text-sky-400" />;
    case "github":
      return <GitHubIcon className="h-4 w-4 text-cyan-300" />;
    case "testing":
      return <TerminalIcon className="h-4 w-4 text-sky-300" />;
    default:
      return <FolderIcon className="h-4 w-4 text-cyan-400" />;
  }
}

export function Dashboard({ user, onSignOut }: { user: UserProfile | null; onSignOut: () => void }) {
  const workspaces = useApi<Workspace[]>("/workspaces");
  const workspace = workspaces.data?.[0];
  const repos = useApi<Repository[]>(
    workspace ? `/workspaces/${workspace.id}/repositories` : null,
    3000,
  );
  const [selectedRepoId, setSelectedRepoId] = useState<string | null>(null);
  const activeRepo = selectedRepoId ? repos.data?.find((r) => r.id === selectedRepoId) : undefined;
  const conversations = useApi<Conversation[]>(
    activeRepo ? `/repositories/${activeRepo.id}/conversations` : "/chat/conversations",
    5000,
  );
  const [activeConversationId, setActiveConversationId] = useState<string>();
  const threadTasks = useApi<Task[]>(
    activeConversationId ? `/conversations/${activeConversationId}/tasks` : null,
    3000,
  );
  const [showAddRepo, setShowAddRepo] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [repoInput, setRepoInput] = useState("");
  const [importing, setImporting] = useState(false);
  const [ghRepos, setGhRepos] = useState<GitHubRepoItem[] | null>(null);
  const [loadingGhRepos, setLoadingGhRepos] = useState(false);
  const [mode, setMode] = useState<TaskMode>("auto");
  const [query, setQuery] = useState("");
  const [runTests, setRunTests] = useState(true);
  const [busy, setBusy] = useState(false);
  const [deletingRepoId, setDeletingRepoId] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [activeConversationId, threadTasks.data?.length]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [query]);

  async function importRepo(raw: string) {
    const trimmed = raw.trim();
    if (!trimmed) return;
    setImporting(true);
    setError("");
    try {
      const space = workspace ?? (await api<Workspace>("/workspaces", { name: "My workspace" }));
      const repo = await api<Repository>(`/workspaces/${space.id}/repositories/github`, {
        repo: trimmed,
        auto_index: true,
      });
      await workspaces.reload();
      await repos.reload();
      setSelectedRepoId(repo.id);
      setActiveConversationId(undefined);
      setRepoInput("");
      setShowAddRepo(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setImporting(false);
    }
  }

  async function handleImportSubmit(event: FormEvent) {
    event.preventDefault();
    await importRepo(repoInput);
  }

  async function loadMyGitHubRepos() {
    setLoadingGhRepos(true);
    setError("");
    try {
      const list = await api<GitHubRepoItem[]>("/github/repos");
      setGhRepos(list);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoadingGhRepos(false);
    }
  }

  async function deleteRepo(repo: Repository) {
    const confirmed = window.confirm(
      `Remove ${repo.name} from Critiqly?\n\n` +
        "This deletes its indexed data and conversations inside Critiqly. " +
        "Your GitHub repository will not be touched.",
    );
    if (!confirmed) return;
    setDeletingRepoId(repo.id);
    setError("");
    setNotice("");
    try {
      await api(`/repositories/${repo.id}`, undefined, "DELETE");
      if (selectedRepoId === repo.id) {
        setSelectedRepoId(null);
        setActiveConversationId(undefined);
      }
      await repos.reload();
      setNotice(`Removed ${repo.name}.`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setDeletingRepoId(null);
    }
  }

  async function triggerIndex(repoId: string) {
    setError("");
    try {
      await api(`/repositories/${repoId}/index`, undefined, "POST");
      await repos.reload();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function submitQuery(textOverride?: string, modeOverride?: TaskMode) {
    const content = (textOverride ?? query).trim();
    if (!content) return;
    if (activeRepo && activeRepo.index_status !== "ready") {
      setError("Wait for indexing to finish before querying this repository.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const task = await api<Task>("/chat/query", {
        task_type: activeRepo ? (modeOverride ?? mode) : "auto",
        input_text: content,
        ...(activeRepo ? { repository_id: activeRepo.id } : {}),
        ...(activeConversationId ? { conversation_id: activeConversationId } : {}),
        options: { run_tests: activeRepo && (modeOverride ?? mode) === "investigate_issue" ? runTests : false },
      });
      if (task.conversation_id) {
        setActiveConversationId(task.conversation_id);
      }
      setQuery("");
      await Promise.all([conversations.reload(), threadTasks.reload()]);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function deleteConversation(id: string) {
    setError("");
    try {
      await api(`/conversations/${id}`, undefined, "DELETE");
      if (activeConversationId === id) {
        setActiveConversationId(undefined);
      }
      await conversations.reload();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void submitQuery();
    }
  }

  const displayName = user?.display_name || user?.github_login || user?.email || "Developer";
  const subtitle = user?.github_login ? `@${user.github_login}` : user?.email || "";
  const initials = displayName.slice(0, 2).toUpperCase();
  const hasRepos = (repos.data?.length ?? 0) > 0;

  useEffect(() => {
    if (!sidebarOpen) return;
    function onKey(e: globalThis.KeyboardEvent) {
      if (e.key === "Escape") setSidebarOpen(false);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [sidebarOpen]);

  return (
    <div className="ocean-bg flex h-dvh overflow-hidden text-slate-100">
      {sidebarOpen && (
        <div
          className="animate-fade-in fixed inset-0 z-20 bg-black/70 backdrop-blur-xs md:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Minimal Oceanic Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-30 flex w-[min(18rem,84vw)] flex-col bg-[#030b14]/95 backdrop-blur-xl transition-transform duration-200 ease-out md:static md:w-68 md:translate-x-0 ${
          sidebarOpen ? "translate-x-0" : "-translate-x-full"
        } border-r border-sky-400/8`}
      >
        <div className="flex items-center justify-between px-4 py-4">
          <button
            type="button"
            onClick={() => {
              setActiveConversationId(undefined);
              setSidebarOpen(false);
            }}
            className="flex items-center gap-2.5 text-left"
          >
            <LogoMark className="h-7 w-7" />
            <span className="text-base font-bold tracking-tight text-white">
              Critiq<span className="text-sky-400">ly</span>
            </span>
          </button>
          <div className="flex items-center gap-1.5">
            <button
              className="flex h-8 w-8 items-center justify-center rounded-full border border-sky-400/20 bg-[#061420]/70 text-sky-200 transition hover:border-sky-400/50 hover:text-white"
              title="New chat"
              aria-label="New chat"
              onClick={() => {
                setActiveConversationId(undefined);
                setSidebarOpen(false);
              }}
            >
              <PlusIcon className="h-4 w-4" />
            </button>
            <button
              className="flex h-8 w-8 items-center justify-center rounded-full border border-sky-400/15 text-slate-300 transition hover:text-white md:hidden"
              aria-label="Close sidebar"
              onClick={() => setSidebarOpen(false)}
            >
              <CloseIcon className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Single smooth scroll container (no double scrollbars) */}
        <div className="flex-1 space-y-6 overflow-y-auto px-3 py-2">
          {/* Repositories */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between px-2.5">
              <span className="text-[11px] font-medium tracking-wide text-slate-500">
                Repositories
              </span>
              <button
                className="text-xs font-medium text-sky-400 transition hover:text-cyan-300"
                onClick={() => setShowAddRepo((v) => !v)}
              >
                {showAddRepo ? "Close" : "+ Import"}
              </button>
            </div>

            {showAddRepo && (
              <div className="space-y-2 rounded-2xl border border-sky-400/15 bg-[#05111c] p-2.5">
                <form onSubmit={(e) => void handleImportSubmit(e)} className="space-y-2">
                  <div className="flex items-center overflow-hidden rounded-full border border-sky-400/20 bg-[#030c15]/90 px-3 py-1.5 transition focus-within:border-sky-400/65 focus-within:ring-2 focus-within:ring-sky-500/20">
                    {user?.github_login && (
                      <span className="shrink-0 text-[11px] font-medium text-sky-400/90">
                        {user.github_login}/
                      </span>
                    )}
                    <input
                      className="min-w-0 flex-1 bg-transparent text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none"
                      value={repoInput}
                      required
                      disabled={importing}
                      aria-label={
                        user?.github_login
                          ? `Repository name under ${user.github_login}`
                          : "GitHub repository owner/repo"
                      }
                      placeholder={user?.github_login ? "repo-name" : "owner/repo"}
                      onChange={(e) => setRepoInput(e.target.value)}
                    />
                  </div>
                  <button className="btn w-full py-1.5 text-xs" type="submit" disabled={importing}>
                    {importing && <SpinnerIcon className="h-3 w-3" />}
                    {importing ? "Importing…" : "Import"}
                  </button>
                </form>

                {user?.github_login && (
                  <div className="space-y-1.5 border-t border-sky-400/10 pt-2">
                    <button
                      type="button"
                      disabled={loadingGhRepos || importing}
                      onClick={() => void loadMyGitHubRepos()}
                      className="flex w-full items-center justify-center gap-1.5 rounded-full border border-sky-400/20 px-2.5 py-1.5 text-[11px] text-slate-300 transition hover:border-sky-400/40 hover:text-white disabled:opacity-50"
                    >
                      {loadingGhRepos ? (
                        <SpinnerIcon className="h-3 w-3" />
                      ) : (
                        <GitHubIcon className="h-3 w-3" />
                      )}
                      {ghRepos ? "Refresh my repos" : "My GitHub repos"}
                    </button>

                    {ghRepos && (
                      <ul className="max-h-40 space-y-0.5 overflow-y-auto">
                        {ghRepos.length === 0 && (
                          <li className="px-2 py-1 text-[11px] text-slate-500">No repos found.</li>
                        )}
                        {ghRepos.map((item) => (
                          <li key={item.full_name}>
                            <button
                              type="button"
                              disabled={importing}
                              onClick={() => void importRepo(item.full_name)}
                              className="flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left text-[11px] text-slate-300 transition hover:bg-sky-500/10 hover:text-white disabled:opacity-50"
                            >
                              <span className="truncate">{item.full_name}</span>
                              {item.private && (
                                <span className="shrink-0 text-[10px] text-amber-300/90">
                                  private
                                </span>
                              )}
                            </button>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </div>
            )}

            <button
              type="button"
              onClick={() => {
                setSelectedRepoId(null);
                setActiveConversationId(undefined);
                setSidebarOpen(false);
              }}
              className={`flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left text-xs transition ${
                !activeRepo
                  ? "bg-sky-500/15 font-medium text-white shadow-[inset_0_0_0_1px_rgba(56,189,248,0.28)]"
                  : "text-slate-400 hover:bg-sky-500/8 hover:text-slate-200"
              }`}
            >
              <span className="h-2 w-2 shrink-0 rounded-full bg-cyan-400/80" />
              <span>General chat</span>
            </button>

            <ul className="space-y-0.5">
              {repos.data?.map((repo) => {
                const selected = repo.id === activeRepo?.id;
                return (
                  <li key={repo.id} className="space-y-1">
                    <div
                      className={`group flex items-center gap-1.5 rounded-xl px-2.5 py-2 text-xs transition ${
                        selected
                          ? "bg-sky-500/15 text-white shadow-[inset_0_0_0_1px_rgba(56,189,248,0.28)]"
                          : "text-slate-300 hover:bg-sky-500/8"
                      }`}
                    >
                      <button
                        className="flex min-w-0 flex-1 items-center gap-2.5 text-left"
                        onClick={() => {
                          setSelectedRepoId(repo.id);
                          setActiveConversationId(undefined);
                          setSidebarOpen(false);
                        }}
                      >
                        <span
                          className={`h-2 w-2 shrink-0 rounded-full ${dotClass(repo.index_status)}`}
                        />
                        <span className="truncate font-medium">{repo.name}</span>
                      </button>
                      <button
                        className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] text-sky-300/85 transition hover:bg-sky-500/20 hover:text-white disabled:opacity-50 ${
                          repo.index_status === "ready"
                            ? "opacity-75 md:opacity-0 md:group-hover:opacity-100"
                            : ""
                        }`}
                        disabled={repo.index_status === "indexing"}
                        onClick={() => void triggerIndex(repo.id)}
                        title={repo.index_status === "ready" ? "Re-index" : "Index"}
                      >
                        {repo.index_status === "indexing"
                          ? "…"
                          : repo.index_status === "ready"
                            ? "Sync"
                            : "Index"}
                      </button>
                      <button
                        className="shrink-0 rounded-full px-1.5 py-1 text-xs text-slate-500 opacity-75 transition hover:bg-rose-500/15 hover:text-rose-400 disabled:opacity-50 md:px-1 md:py-0.5 md:text-[11px] md:opacity-0 md:group-hover:opacity-100"
                        title="Remove repository"
                        aria-label={`Remove ${repo.name}`}
                        disabled={deletingRepoId === repo.id}
                        onClick={() => void deleteRepo(repo)}
                      >
                        {deletingRepoId === repo.id ? "…" : "×"}
                      </button>
                    </div>
                    {selected && repo.index_error && (
                      <p className="px-2.5 text-[11px] text-rose-400">{repo.index_error}</p>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>

          {/* Conversations */}
          <div className="space-y-1.5">
            <div className="px-2.5">
              <span className="text-[11px] font-medium tracking-wide text-slate-500">
                Recent chats
              </span>
            </div>
            {conversations.data?.length === 0 && (
              <p className="px-2.5 text-xs text-slate-600">No chats yet.</p>
            )}
            <ul className="space-y-0.5">
              {conversations.data?.map((conv) => {
                const active = conv.id === activeConversationId;
                return (
                  <li key={conv.id} className="group flex items-center gap-1">
                    <button
                      className={`flex min-w-0 flex-1 items-center rounded-xl px-2.5 py-2 text-left text-xs transition ${
                        active
                          ? "bg-[#0a1d2e] text-white"
                          : "text-slate-400 hover:bg-sky-500/8 hover:text-slate-200"
                      }`}
                      onClick={() => {
                        setActiveConversationId(conv.id);
                        setSidebarOpen(false);
                      }}
                    >
                      <span className="truncate">{conv.title}</span>
                    </button>
                    <button
                      className="shrink-0 rounded-full px-2 py-1 text-xs text-slate-500 opacity-70 transition hover:bg-rose-500/15 hover:text-rose-400 md:px-1.5 md:py-0.5 md:text-[11px] md:opacity-0 md:group-hover:opacity-100"
                      title="Delete conversation"
                      aria-label={`Delete ${conv.title}`}
                      onClick={() => void deleteConversation(conv.id)}
                    >
                      ×
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        </div>

        {/* Clean Flat User Footer */}
        <div className="flex items-center justify-between gap-2 px-4 py-3.5">
          <div className="flex min-w-0 items-center gap-2.5">
            {user?.avatar_url ? (
              <img
                src={user.avatar_url}
                alt={displayName}
                className="h-8 w-8 shrink-0 rounded-full border border-sky-400/20 object-cover"
              />
            ) : (
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-sky-500/20 text-xs font-semibold text-sky-200">
                {initials}
              </div>
            )}
            <div className="min-w-0">
              <p className="truncate text-xs font-medium text-white">{displayName}</p>
              <p className="truncate text-[11px] text-slate-500">{subtitle}</p>
            </div>
          </div>
          <button
            className="shrink-0 rounded-full px-2.5 py-1 text-xs text-slate-400 transition hover:bg-sky-500/10 hover:text-white"
            onClick={onSignOut}
          >
            Sign out
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="relative flex min-w-0 flex-1 flex-col">
        {/* Seamless Floating Header */}
        <header className="flex items-center justify-between gap-2 px-3 py-3 sm:gap-3 sm:px-5 sm:py-3.5">
          <div className="flex min-w-0 items-center gap-2.5 sm:gap-3">
            <button
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-sky-400/20 text-slate-200 md:hidden"
              aria-label="Toggle sidebar"
              onClick={() => setSidebarOpen((v) => !v)}
            >
              <MenuIcon className="h-4 w-4" />
            </button>
            <div className="flex min-w-0 items-center gap-2 sm:gap-2.5">
              <h2 className="truncate text-sm font-semibold text-white">
                {activeRepo ? activeRepo.name : "General chat"}
              </h2>
              {activeRepo && (
                <span className="hidden shrink-0 items-center gap-1.5 text-xs text-slate-400 sm:inline-flex">
                  <span className={`h-1.5 w-1.5 rounded-full ${dotClass(activeRepo.index_status)}`} />
                  {activeRepo.index_status === "ready"
                    ? "ready"
                    : activeRepo.index_status.replace("_", " ")}
                </span>
              )}
            </div>
          </div>

          {activeConversationId && (
            <button
              type="button"
              className="btn-quiet shrink-0 px-3 py-1.5 text-xs sm:px-3.5"
              onClick={() => setActiveConversationId(undefined)}
            >
              <span className="sm:hidden">New</span>
              <span className="hidden sm:inline">New chat</span>
            </button>
          )}
        </header>

        {/* Scrollable Chat / Welcome Area */}
        <div className="flex-1 overflow-x-hidden overflow-y-auto px-3 py-5 sm:px-5 sm:py-8">
          <div className="mx-auto w-full max-w-3xl space-y-6">
            {activeConversationId && (threadTasks.data?.length ?? 0) > 0 ? (
              <div className="space-y-6 sm:space-y-8">
                {threadTasks.data?.map((t) => (
                  <TaskView
                    key={t.id}
                    taskId={t.id}
                    onUpdated={() => {
                      void threadTasks.reload();
                      void conversations.reload();
                    }}
                  />
                ))}
              </div>
            ) : (
              <div className="mx-auto max-w-2xl space-y-6 py-8 text-center sm:space-y-8 sm:py-16">
                <div className="space-y-3 sm:space-y-4">
                  <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl border border-sky-400/20 bg-sky-500/10 shadow-[0_0_32px_rgba(14,165,233,0.18)] sm:h-12 sm:w-12">
                    <LogoMark className="h-6 w-6 sm:h-7 sm:w-7" />
                  </div>
                  <h2 className="text-2xl font-bold tracking-tight text-white sm:text-3xl lg:text-4xl">
                    {activeRepo ? (
                      <>
                        Ask{" "}
                        <span className="bg-gradient-to-r from-sky-300 to-cyan-300 bg-clip-text text-transparent">
                          {activeRepo.name.split("/").pop()}
                        </span>{" "}
                        anything
                      </>
                    ) : (
                      <>
                        How can I{" "}
                        <span className="bg-gradient-to-r from-sky-300 to-cyan-300 bg-clip-text text-transparent">
                          help
                        </span>{" "}
                        today?
                      </>
                    )}
                  </h2>
                  <p className="mx-auto max-w-md text-sm text-slate-400">
                    {activeRepo
                      ? "Ask about code, commits, or issues — or request a fix."
                      : hasRepos
                        ? "Ask a general question or pick a repository from the sidebar."
                        : "Ask anything, or import a GitHub repository below."}
                  </p>
                </div>

                {!activeRepo && !hasRepos && (
                  <form
                    onSubmit={(e) => void handleImportSubmit(e)}
                    className="mx-auto flex w-full max-w-md flex-col gap-2 rounded-2xl border border-sky-400/25 bg-[#061320]/80 p-2 shadow-[0_0_40px_rgba(14,165,233,0.08)] sm:flex-row sm:items-center sm:rounded-full sm:p-1.5 sm:pl-4"
                  >
                    <div className="flex min-w-0 flex-1 items-center gap-1 pl-2 sm:pl-0">
                      <GitHubIcon className="mr-1 h-4 w-4 shrink-0 text-sky-400" />
                      {user?.github_login && (
                        <span className="shrink-0 text-sm font-medium text-sky-400/90">
                          {user.github_login}/
                        </span>
                      )}
                      <input
                        className="min-w-0 flex-1 bg-transparent py-1.5 text-base text-white placeholder:text-slate-500 focus:outline-none sm:text-sm"
                        value={repoInput}
                        required
                        disabled={importing}
                        placeholder={user?.github_login ? "repo-name" : "owner/repo"}
                        onChange={(e) => setRepoInput(e.target.value)}
                      />
                    </div>
                    <button
                      className="btn w-full shrink-0 px-4 py-2 text-xs sm:w-auto sm:py-1.5"
                      type="submit"
                      disabled={importing}
                    >
                      {importing ? <SpinnerIcon className="h-3.5 w-3.5" /> : "Import"}
                    </button>
                  </form>
                )}

                {activeRepo && activeRepo.index_status !== "ready" && (
                  <div className="mx-auto flex max-w-md items-center justify-between gap-3 rounded-2xl border border-amber-400/30 bg-amber-500/10 px-4 py-3 text-left text-xs text-amber-100">
                    <span>
                      {activeRepo.index_status === "indexing"
                        ? `Indexing ${activeRepo.name}…`
                        : `${activeRepo.name} is not indexed yet.`}
                    </span>
                    <button
                      className="rounded-full bg-amber-400 px-3.5 py-1 text-xs font-semibold text-slate-950 transition hover:bg-amber-300 disabled:opacity-50"
                      disabled={activeRepo.index_status === "indexing"}
                      onClick={() => void triggerIndex(activeRepo.id)}
                    >
                      {activeRepo.index_status === "indexing" ? "Indexing…" : "Index now"}
                    </button>
                  </div>
                )}

                {activeRepo && activeRepo.index_status === "ready" && (
                  <div className="grid gap-3 text-left sm:grid-cols-2">
                    {STARTERS.map((s) => (
                      <button
                        key={s.title}
                        className="group space-y-2 rounded-2xl border border-sky-400/15 bg-[#061320]/70 p-4 transition hover:border-sky-400/40 hover:bg-[#081b2c]/90"
                        onClick={() => {
                          setMode(s.mode);
                          setQuery(s.prompt);
                          textareaRef.current?.focus();
                        }}
                      >
                        <div className="flex items-center gap-2.5 text-sm font-medium text-white">
                          <span className="flex h-8 w-8 items-center justify-center rounded-lg border border-sky-400/20 bg-sky-500/10">
                            {starterIcon(s.icon)}
                          </span>
                          <span>{s.title}</span>
                        </div>
                        <p className="text-xs leading-relaxed text-slate-400 group-hover:text-slate-300">
                          {s.prompt}
                        </p>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
            <div ref={bottomRef} />
          </div>
        </div>

        {/* Sleek Floating Composer */}
        <div className="pb-safe px-3 pt-2 sm:px-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void submitQuery();
            }}
            className="mx-auto w-full max-w-3xl space-y-2"
          >
            {activeRepo && (
              <div className="flex flex-wrap items-center justify-between gap-2 px-1">
                <div className="flex items-center gap-1 rounded-full border border-sky-400/15 bg-[#05111c]/90 p-0.5 text-xs">
                  {(
                    [
                      ["auto", "Auto"],
                      ["ask_question", "Ask"],
                      ["investigate_issue", "Fix bug"],
                    ] as const
                  ).map(([value, label]) => (
                    <button
                      key={value}
                      type="button"
                      onClick={() => setMode(value)}
                      className={`whitespace-nowrap rounded-full px-3 py-1 font-medium transition ${
                        mode === value
                          ? "bg-gradient-to-r from-sky-600 to-cyan-500 text-white shadow-[0_0_12px_rgba(14,165,233,0.35)]"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>

                {mode === "investigate_issue" && (
                  <label className="flex items-center gap-2 text-xs text-slate-400">
                    <input
                      type="checkbox"
                      checked={runTests}
                      onChange={(e) => setRunTests(e.target.checked)}
                      className="rounded border-sky-400/30 bg-[#05111c] text-sky-500 focus:ring-sky-500"
                    />
                    Run tests after approval
                  </label>
                )}
              </div>
            )}

            <div className="flex items-end gap-2 rounded-3xl border border-sky-400/20 bg-[#061320]/85 p-1.5 pl-3.5 shadow-[0_8px_40px_rgba(0,0,0,0.45)] backdrop-blur-xl transition focus-within:border-sky-400/55 focus-within:shadow-[0_0_0_1px_rgba(56,189,248,0.25),0_8px_40px_rgba(14,165,233,0.12)] sm:p-2 sm:pl-4">
              <textarea
                ref={textareaRef}
                rows={1}
                value={query}
                onKeyDown={handleKeyDown}
                onChange={(e) => setQuery(e.target.value)}
                aria-label="Ask a question or describe a bug"
                placeholder={
                  activeRepo
                    ? `Message ${activeRepo.name}…`
                    : "Message Critiqly…"
                }
                className="max-h-40 min-h-[2.4rem] flex-1 resize-none bg-transparent py-2 text-base text-slate-100 placeholder:text-slate-500 focus:outline-none sm:text-sm"
              />
              <button
                type="submit"
                className="btn h-10 w-10 shrink-0 rounded-full p-0"
                disabled={busy || !query.trim()}
                aria-label="Send query"
              >
                {busy ? <SpinnerIcon className="h-4 w-4" /> : <SendIcon className="h-4 w-4" />}
              </button>
            </div>

            {notice && (
              <div
                role="status"
                className="flex items-center justify-between gap-2 rounded-full border border-emerald-400/25 bg-emerald-500/10 px-4 py-1.5 text-xs text-emerald-200"
              >
                <span>{notice}</span>
                <button
                  type="button"
                  aria-label="Dismiss notice"
                  className="text-emerald-300/80 hover:text-white"
                  onClick={() => setNotice("")}
                >
                  ×
                </button>
              </div>
            )}
            <ErrorText
              message={
                error || workspaces.error || repos.error || conversations.error || threadTasks.error
              }
            />
          </form>
        </div>
      </main>
    </div>
  );
}
