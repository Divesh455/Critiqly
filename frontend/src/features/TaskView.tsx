import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Diff } from "../components/Diff";
import { ErrorText } from "../components/ErrorText";
import {
  AlertIcon,
  BookIcon,
  CheckIcon,
  CopyIcon,
  FolderIcon,
  GitHubIcon,
  GlobeIcon,
  LogoMark,
  SpinnerIcon,
  TerminalIcon,
} from "../components/Icons";
import { useApi } from "../hooks/useApi";
import { api } from "../services/api";
import type { Approval, Task, TaskEvent } from "../types/api";

const DONE = ["completed", "failed", "cancelled"];

function safeHref(raw: string): string | null {
  try {
    const parsed = new URL(raw);
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.toString() : null;
  } catch {
    return null;
  }
}

function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard API may be unavailable in restricted contexts.
    }
  }

  return (
    <button
      type="button"
      onClick={() => void handleCopy()}
      className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] text-slate-400 transition hover:bg-sky-500/10 hover:text-sky-200"
      title={label}
      aria-label={label}
    >
      {copied ? (
        <>
          <CheckIcon className="h-3 w-3 text-cyan-400" />
          <span className="text-cyan-300">Copied</span>
        </>
      ) : (
        <>
          <CopyIcon className="h-3 w-3" />
          <span>{label}</span>
        </>
      )}
    </button>
  );
}

function renderInlineMarkdown(text: string): ReactNode[] {
  const pattern = /(\[[^\]]+\]\([^)]+\)|\*\*[^*]+\*\*|`[^`]+`|\*[^*\n]+\*)/g;
  const nodes: ReactNode[] = [];
  let last = 0;
  let match: RegExpExecArray | null;
  let key = 0;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) {
      nodes.push(<span key={key++}>{text.slice(last, match.index)}</span>);
    }
    const token = match[0];
    if (token.startsWith("[")) {
      const sep = token.indexOf("](");
      const label = token.slice(1, sep);
      const url = safeHref(token.slice(sep + 2, -1).trim());
      if (url) {
        nodes.push(
          <a
            key={key++}
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-sky-300 underline decoration-sky-400/40 underline-offset-2 transition hover:text-cyan-200"
          >
            {label}
          </a>,
        );
      } else {
        nodes.push(<span key={key++}>{label}</span>);
      }
    } else if (token.startsWith("**") && token.endsWith("**") && token.length > 4) {
      nodes.push(
        <strong key={key++} className="font-semibold text-white">
          {token.slice(2, -2)}
        </strong>,
      );
    } else if (token.startsWith("`") && token.endsWith("`") && token.length > 2) {
      nodes.push(
        <code
          key={key++}
          className="rounded-md border border-sky-400/20 bg-[#030c15] px-1.5 py-0.5 font-mono text-[12px] text-sky-200"
        >
          {token.slice(1, -1)}
        </code>,
      );
    } else if (token.startsWith("*") && token.endsWith("*") && token.length > 2) {
      nodes.push(
        <em key={key++} className="italic text-slate-200">
          {token.slice(1, -1)}
        </em>,
      );
    } else {
      nodes.push(<span key={key++}>{token}</span>);
    }
    last = pattern.lastIndex;
  }

  if (last < text.length) {
    nodes.push(<span key={key++}>{text.slice(last)}</span>);
  }
  return nodes;
}

function MarkdownBody({ content }: { content: string }) {
  const blocks = useMemo(() => {
    const out: ReactNode[] = [];
    const segments = content.replace(/\r\n/g, "\n").split(/(```[^\n]*\n[\s\S]*?```)/g);
    let key = 0;

    for (const seg of segments) {
      if (!seg) continue;
      if (seg.startsWith("```") && seg.endsWith("```")) {
        const nl = seg.indexOf("\n");
        const lang = nl > 3 ? seg.slice(3, nl).trim() : "";
        const code = (nl >= 0 ? seg.slice(nl + 1, -3) : seg.slice(3, -3)).replace(/\n$/, "");
        out.push(
          <div
            key={key++}
            className="overflow-hidden rounded-xl border border-sky-400/15 bg-[#030a12]"
          >
            <div className="flex items-center justify-between border-b border-sky-400/10 bg-[#061320]/80 px-3 py-1.5">
              <span className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
                {lang || "code"}
              </span>
              <CopyButton text={code} label="Copy" />
            </div>
            <pre className="w-full max-w-full overflow-x-auto p-3 font-mono text-xs leading-relaxed text-sky-50/90 sm:p-3.5">
              <code>{code}</code>
            </pre>
          </div>,
        );
        continue;
      }

      const lines = seg.split("\n");
      let i = 0;
      while (i < lines.length) {
        const raw = lines[i];
        const trimmed = raw.trim();
        if (!trimmed) {
          i++;
          continue;
        }
        if (/^---+$/.test(trimmed)) {
          out.push(<hr key={key++} className="border-sky-400/10" />);
          i++;
          continue;
        }
        const heading = trimmed.match(/^(#{1,4})\s+(.+)$/);
        if (heading) {
          const level = heading[1].length;
          const cls =
            level <= 2
              ? "text-sm font-semibold text-white"
              : "text-xs font-semibold uppercase tracking-wide text-sky-200/80";
          out.push(
            <h4 key={key++} className={cls}>
              {renderInlineMarkdown(heading[2])}
            </h4>,
          );
          i++;
          continue;
        }
        if (/^[-*]\s+/.test(trimmed)) {
          const items: ReactNode[] = [];
          while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
            items.push(
              <li key={i}>{renderInlineMarkdown(lines[i].trim().replace(/^[-*]\s+/, ""))}</li>,
            );
            i++;
          }
          out.push(
            <ul key={key++} className="list-disc space-y-1 pl-5 text-sm leading-relaxed text-slate-100">
              {items}
            </ul>,
          );
          continue;
        }
        if (/^\d+\.\s+/.test(trimmed)) {
          const items: ReactNode[] = [];
          while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
            items.push(
              <li key={i}>{renderInlineMarkdown(lines[i].trim().replace(/^\d+\.\s+/, ""))}</li>,
            );
            i++;
          }
          out.push(
            <ol key={key++} className="list-decimal space-y-1 pl-5 text-sm leading-relaxed text-slate-100">
              {items}
            </ol>,
          );
          continue;
        }
        const para: string[] = [];
        while (
          i < lines.length &&
          lines[i].trim() !== "" &&
          !/^(#{1,4}\s+|[-*]\s+|\d+\.\s+|---+$)/.test(lines[i].trim())
        ) {
          para.push(lines[i]);
          i++;
        }
        out.push(
          <p key={key++} className="whitespace-pre-wrap text-sm leading-relaxed text-slate-100">
            {renderInlineMarkdown(para.join("\n"))}
          </p>,
        );
      }
    }
    return out;
  }, [content]);

  return <div className="space-y-3">{blocks}</div>;
}

interface ToolCallView {
  key: string;
  server: string;
  tool: string;
  summary: string;
  status: "running" | "completed" | "failed";
}

function serverIcon(server: string) {
  switch (server) {
    case "documentation":
      return <BookIcon className="h-3.5 w-3.5 text-sky-400" />;
    case "deepwiki":
      return <GlobeIcon className="h-3.5 w-3.5 text-cyan-300" />;
    case "github":
      return <GitHubIcon className="h-3.5 w-3.5 text-cyan-200" />;
    case "testing":
      return <TerminalIcon className="h-3.5 w-3.5 text-amber-300" />;
    default:
      return <FolderIcon className="h-3.5 w-3.5 text-cyan-400" />;
  }
}

function sourceModeBadge(mode?: string) {
  switch (mode) {
    case "general_llm":
      return null;
    case "mcp":
      return { label: "Live MCP", cls: "border-cyan-400/25 bg-cyan-500/10 text-cyan-200" };
    case "rag":
      return { label: "RAG", cls: "border-sky-400/25 bg-sky-500/10 text-sky-200" };
    case "hybrid":
      return { label: "MCP + RAG", cls: "border-sky-300/30 bg-sky-500/15 text-sky-100" };
    default:
      return null;
  }
}

function statusPillClass(status: string) {
  switch (status) {
    case "awaiting_approval":
      return "border-amber-400/35 bg-amber-500/10 text-amber-200";
    case "failed":
    case "cancelled":
      return "border-rose-400/30 bg-rose-500/10 text-rose-300";
    default:
      return "border-sky-400/25 bg-sky-500/10 text-sky-200";
  }
}

function buildToolCalls(events: TaskEvent[]): ToolCallView[] {
  const calls: ToolCallView[] = [];
  for (const e of events) {
    const tool = String(e.payload.tool ?? "");
    const server = String(e.payload.server ?? tool.split(".")[0] ?? "filesystem");
    const path = e.payload.path ? ` (${String(e.payload.path)})` : "";
    const summary = String(e.payload.summary ?? (tool ? `${tool}${path}` : e.event_type));
    if (e.event_type === "tool.started" || e.event_type === "sandbox.started") {
      calls.push({
        key: `${e.sequence_number}`,
        server: e.event_type === "sandbox.started" ? "testing" : server,
        tool: e.event_type === "sandbox.started" ? `testing.run_tests (${String(e.payload.profile ?? "pytest")})` : tool,
        summary,
        status: "running",
      });
    } else if (e.event_type === "tool.completed" || e.event_type === "sandbox.completed") {
      const targetTool = e.event_type === "sandbox.completed" ? "testing.run_tests" : tool;
      const open = [...calls].reverse().find((c) => c.status === "running" && c.tool.startsWith(targetTool));
      if (open) {
        open.status = e.payload.status === "error" || e.payload.status === "failed" ? "failed" : "completed";
      } else {
        calls.push({
          key: `${e.sequence_number}`,
          server: e.event_type === "sandbox.completed" ? "testing" : server,
          tool: targetTool,
          summary,
          status: e.payload.status === "error" || e.payload.status === "failed" ? "failed" : "completed",
        });
      }
    } else if (e.event_type === "tool.failed") {
      const open = [...calls].reverse().find((c) => c.status === "running" && c.tool === tool);
      if (open) {
        open.status = "failed";
        open.summary = summary;
      } else {
        calls.push({ key: `${e.sequence_number}`, server, tool, summary, status: "failed" });
      }
    }
  }
  return calls;
}

export function TaskView({ taskId, onUpdated }: { taskId: string; onUpdated?: () => void }) {
  const [poll, setPoll] = useState(false);
  const interval = poll ? 2000 : undefined;
  const task = useApi<Task>(`/tasks/${taskId}`, interval);
  const events = useApi<TaskEvent[]>(`/tasks/${taskId}/events`, interval);
  const approvals = useApi<Approval[]>(`/tasks/${taskId}/approvals`, interval);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [toolsOpen, setToolsOpen] = useState<boolean | null>(null);
  const [showSources, setShowSources] = useState(false);
  const [showEvents, setShowEvents] = useState(false);
  const [streamText, setStreamText] = useState("");

  const data = task.data;
  const isDone = data ? DONE.includes(data.status) : false;

  useEffect(() => {
    setStreamText("");
  }, [taskId]);

  useEffect(() => {
    if (isDone) return;
    const source = new EventSource(`/api/v1/tasks/${taskId}/stream`, { withCredentials: true });
    const refresh = () => {
      void task.reload();
      void events.reload();
      void approvals.reload();
    };
    source.addEventListener("status", refresh);
    source.addEventListener("tool", () => void events.reload());
    source.addEventListener("token_reset", () => setStreamText(""));
    source.addEventListener("token", (evt) => {
      try {
        const parsed = JSON.parse((evt as MessageEvent).data) as { text?: string };
        if (parsed.text) {
          setStreamText((prev) => prev + parsed.text);
        }
      } catch {
        // Ignore malformed frame.
      }
    });
    source.addEventListener("done", () => {
      refresh();
      onUpdated?.();
      setPoll(false);
      source.close();
    });
    source.onerror = () => {
      source.close();
      setPoll(true);
    };
    return () => source.close();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [taskId, isDone]);

  const toolCalls = useMemo(() => buildToolCalls(events.data ?? []), [events.data]);
  const { uniqueSources, citedSet } = useMemo(() => {
    const cited = data?.result?.citations ?? [];
    const retrieved = data?.result?.retrieved ?? [];
    return {
      uniqueSources: Array.from(new Set([...cited, ...retrieved])),
      citedSet: new Set(cited),
    };
  }, [data?.result?.citations, data?.result?.retrieved]);

  if (!data) {
    return (
      <div
        className="flex items-center gap-2 rounded-2xl border border-sky-400/15 bg-[#061320]/60 p-4 text-sm text-slate-400"
        role="status"
      >
        <SpinnerIcon className="h-4 w-4 text-sky-400" /> {task.error || "Loading…"}
      </div>
    );
  }

  const pending = approvals.data?.find((a) => a.status === "pending");
  const decided = approvals.data?.find((a) => a.status === "approved" || a.status === "rejected");
  const result = data.result;
  const actionError = error;
  const hasFailedTool = toolCalls.some((c) => c.status === "failed");
  const toolsExpanded = toolsOpen ?? (!isDone || hasFailedTool);
  const showStatusPill = data.status !== "completed";
  const badge = sourceModeBadge(result?.source_mode);

  async function act(path: string, body?: unknown) {
    setBusy(true);
    setError("");
    setPoll(true);
    try {
      await api(path, body, "POST");
      await Promise.all([task.reload(), approvals.reload(), events.reload()]);
      onUpdated?.();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="space-y-4">
      {/* User Bubble */}
      <div className="flex justify-end">
        <div className="max-w-[88%] space-y-1 break-words rounded-3xl rounded-tr-md border border-sky-400/25 bg-gradient-to-br from-sky-600/25 to-cyan-500/15 px-3.5 py-2.5 text-sm text-white shadow-[0_4px_24px_rgba(14,165,233,0.1)] sm:max-w-2xl sm:px-4">
          {data.task_type === "investigate_issue" && (
            <div className="flex justify-end text-[10px] font-medium uppercase tracking-wider text-cyan-300/90">
              <span>Bug fix</span>
            </div>
          )}
          <p className="whitespace-pre-wrap break-words leading-relaxed">{data.input_text}</p>
        </div>
      </div>

      {/* Assistant Turn (clean borderless flow on the canvas) */}
      <div className="flex items-start gap-2.5 sm:gap-3.5">
        <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-xl border border-sky-400/20 bg-sky-500/10 sm:h-8 sm:w-8">
          <LogoMark className="h-4 w-4 sm:h-4.5 sm:w-4.5" />
        </div>

        <div className="min-w-0 flex-1 space-y-3 overflow-hidden break-words pt-0.5 sm:pt-1">
          {/* Header (only shown when active/failed/source badge/action present) */}
          {(showStatusPill || badge || !isDone) && (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                {showStatusPill && (
                  <span className={`pill ${statusPillClass(data.status)}`} role="status">
                    {!isDone && data.status !== "awaiting_approval" && (
                      <SpinnerIcon className="h-3 w-3" />
                    )}
                    {data.status.replace("_", " ")}
                  </span>
                )}
                {badge && (
                  <span className={`pill ${badge.cls}`} title={`Model: ${data.chat_model}`}>
                    {badge.label}
                  </span>
                )}
              </div>

              <div className="flex items-center gap-2">
                {data.status === "awaiting_approval" && !pending && decided && (
                  <button
                    className="btn-quiet px-3 py-1 text-xs"
                    disabled={busy}
                    onClick={() => void act(`/tasks/${taskId}/resume`)}
                  >
                    Resume
                  </button>
                )}
                {!isDone && (
                  <button
                    className="btn-quiet px-3 py-1 text-xs"
                    disabled={busy}
                    onClick={() => void act(`/tasks/${taskId}/cancel`)}
                  >
                    Cancel
                  </button>
                )}
              </div>
            </div>
          )}

          <ErrorText message={data.error ?? ""} />
          <ErrorText message={actionError} />

          {/* Typing dots before first token or tool event arrives */}
          {!isDone && !result?.answer && !streamText && toolCalls.length === 0 && (
            <div className="flex items-center gap-1.5 py-1.5" role="status" aria-label="Thinking">
              <span className="typing-dot h-1.5 w-1.5 rounded-full bg-sky-400" />
              <span
                className="typing-dot h-1.5 w-1.5 rounded-full bg-sky-400"
                style={{ animationDelay: "150ms" }}
              />
              <span
                className="typing-dot h-1.5 w-1.5 rounded-full bg-sky-400"
                style={{ animationDelay: "300ms" }}
              />
            </div>
          )}

          {/* Live Tool Activity while running */}
          {toolCalls.length > 0 && toolsExpanded && !isDone && (
            <div className="grid gap-1.5 sm:grid-cols-2">
              {toolCalls.map((call) => (
                <div
                  key={call.key}
                  className="flex items-start gap-2 rounded-xl border border-sky-400/15 bg-[#030a12]/80 px-3 py-2 text-xs"
                >
                  <span className="mt-0.5 shrink-0">{serverIcon(call.server)}</span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <code className="truncate font-medium text-sky-100">{call.tool}</code>
                      {call.status === "running" && (
                        <SpinnerIcon className="h-3 w-3 shrink-0 text-sky-400" />
                      )}
                      {call.status === "completed" && (
                        <CheckIcon className="h-3 w-3 shrink-0 text-cyan-400" />
                      )}
                      {call.status === "failed" && (
                        <AlertIcon className="h-3 w-3 shrink-0 text-rose-400" />
                      )}
                    </div>
                    <p className="truncate text-[11px] text-slate-400">{call.summary}</p>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Answer (live streamed text with blinking cursor while running, persisted markdown when done) */}
          {result?.answer ? (
            <MarkdownBody content={result.answer} />
          ) : streamText ? (
            <div className="space-y-1">
              <MarkdownBody content={streamText} />
              {!isDone && <span className="typing-cursor" aria-hidden="true" />}
            </div>
          ) : null}

          {/* Patch Explanation */}
          {result?.explanation && (
            <div className="space-y-1">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-sky-300/80">
                Proposed change
              </h3>
              <p className="text-sm text-slate-200">{result.explanation}</p>
            </div>
          )}

          {result?.reason && <ErrorText message={`No valid patch: ${result.reason}`} />}
          {result?.diff && <Diff text={result.diff} />}

          {/* Human Approval Gate */}
          {pending && data.status === "awaiting_approval" && (
            <div
              className="space-y-3 rounded-2xl border border-amber-400/35 bg-amber-500/10 p-4"
              role="status"
            >
              <div className="flex items-start gap-2.5">
                <AlertIcon className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" />
                <div className="space-y-1">
                  <p className="text-sm font-semibold text-amber-100">Waiting for your approval</p>
                  <p className="text-xs text-amber-100/80">
                    {pending.action_summary} — applied to an isolated copy only.
                  </p>
                </div>
              </div>
              <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
                <button
                  className="inline-flex w-full items-center justify-center gap-2 rounded-full bg-amber-400 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-amber-300 sm:w-auto sm:py-1.5"
                  disabled={busy}
                  onClick={() =>
                    void act(`/approvals/${pending.id}/decision`, { decision: "approved" })
                  }
                >
                  {busy && <SpinnerIcon />}
                  Approve patch
                </button>
                <button
                  className="btn-quiet w-full px-4 py-2 text-xs sm:w-auto sm:py-1.5"
                  disabled={busy}
                  onClick={() =>
                    void act(`/approvals/${pending.id}/decision`, { decision: "rejected" })
                  }
                >
                  Reject
                </button>
              </div>
            </div>
          )}

          {/* Tool-Verified Tests */}
          {result?.tests && (
            <div className="space-y-2">
              <div className="flex items-center gap-2">
                <TerminalIcon className="h-4 w-4 text-sky-400" />
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Tests (tool verified):{" "}
                  <span
                    className={
                      result.tests.status === "passed"
                        ? "text-cyan-400"
                        : result.tests.status === "skipped"
                          ? "text-slate-300"
                          : "text-rose-400"
                    }
                  >
                    {result.tests.status}
                  </span>
                </h3>
              </div>
              {result.tests.status !== "skipped" && result.tests.output && (
                <pre className="max-h-72 w-full max-w-full overflow-x-auto rounded-xl border border-sky-400/15 bg-[#030a12] p-3 text-xs text-sky-50/90">
                  {result.tests.output}
                </pre>
              )}
            </div>
          )}

          {/* Review */}
          {result?.review && (
            <div className="space-y-1.5 rounded-xl border border-sky-400/15 bg-[#030a12]/70 p-3 text-sm">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Review
              </h3>
              <p className="text-slate-200">{result.review.summary}</p>
              {(result.review.risks.length > 0 || result.review.missing_tests.length > 0) && (
                <ul className="list-disc space-y-0.5 pl-5 text-xs text-slate-300">
                  {[...result.review.risks, ...result.review.missing_tests].map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {/* Compact Footer (Copy + Collapsed Sources + Collapsed Tools) */}
          {isDone && (result?.answer || toolCalls.length > 0 || uniqueSources.length > 0) && (
            <div className="space-y-2 pt-1">
              <div className="flex flex-wrap items-center gap-1.5">
                {result?.answer && <CopyButton text={result.answer} label="Copy" />}
                {uniqueSources.length > 0 && (
                  <button
                    type="button"
                    className="inline-flex items-center gap-1 rounded-full border border-sky-400/15 bg-[#061320]/70 px-2.5 py-0.5 text-[11px] font-medium text-slate-300 transition hover:border-sky-400/40 hover:text-white"
                    onClick={() => setShowSources((v) => !v)}
                    title={`Model: ${data.chat_model}`}
                  >
                    <span>Sources ({uniqueSources.length})</span>
                    <span className="text-slate-500">{showSources ? "▲" : "▼"}</span>
                  </button>
                )}
                {toolCalls.length > 0 && (
                  <button
                    type="button"
                    className="inline-flex items-center gap-1 rounded-full border border-sky-400/15 bg-[#061320]/70 px-2.5 py-0.5 text-[11px] font-medium text-slate-300 transition hover:border-sky-400/40 hover:text-white"
                    onClick={() => setToolsOpen(!toolsExpanded)}
                  >
                    <span>
                      {toolCalls.length} {toolCalls.length === 1 ? "tool" : "tools"}
                    </span>
                    <span className="text-slate-500">{toolsExpanded ? "▲" : "▼"}</span>
                  </button>
                )}
              </div>

              {showSources && uniqueSources.length > 0 && (
                <div className="flex flex-wrap gap-1.5 rounded-xl border border-sky-400/10 bg-[#030a12]/60 p-2.5">
                  {uniqueSources.map((src) => {
                    const isCited = citedSet.has(src);
                    return (
                      <code
                        key={src}
                        className={
                          isCited
                            ? "max-w-full break-all rounded-full border border-cyan-400/30 bg-cyan-500/10 px-2.5 py-0.5 font-mono text-[11px] text-cyan-200"
                            : "max-w-full break-all rounded-full border border-sky-400/15 bg-[#061320]/80 px-2.5 py-0.5 font-mono text-[11px] text-slate-300"
                        }
                        title={isCited ? "Cited in answer" : "Retrieved context"}
                      >
                        {src}
                      </code>
                    );
                  })}
                </div>
              )}

              {toolsExpanded && toolCalls.length > 0 && (
                <div className="space-y-2 rounded-xl border border-sky-400/10 bg-[#030a12]/60 p-2.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-medium text-slate-400">Tool activity</span>
                    <button
                      type="button"
                      className="text-[11px] text-slate-400 transition hover:text-sky-200"
                      onClick={() => setShowEvents((v) => !v)}
                    >
                      {showEvents ? "Hide log" : `Show log (${events.data?.length ?? 0})`}
                    </button>
                  </div>
                  <div className="grid gap-1.5 sm:grid-cols-2">
                    {toolCalls.map((call) => (
                      <div
                        key={call.key}
                        className="flex items-start gap-2 rounded-lg border border-sky-400/10 bg-[#061320]/75 px-2.5 py-2 text-xs"
                      >
                        <span className="mt-0.5 shrink-0">{serverIcon(call.server)}</span>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center justify-between gap-2">
                            <code className="truncate font-medium text-sky-100">{call.tool}</code>
                            {call.status === "completed" && (
                              <CheckIcon className="h-3 w-3 shrink-0 text-cyan-400" />
                            )}
                            {call.status === "failed" && (
                              <AlertIcon className="h-3 w-3 shrink-0 text-rose-400" />
                            )}
                          </div>
                          <p className="truncate text-[11px] text-slate-400">{call.summary}</p>
                        </div>
                      </div>
                    ))}
                  </div>
                  {showEvents && (
                    <ol className="max-h-40 space-y-1 overflow-y-auto border-t border-sky-400/10 pt-2 font-mono text-[11px] text-slate-400">
                      {events.data?.map((e) => (
                        <li key={e.sequence_number}>
                          <span className="text-slate-600">{e.sequence_number}.</span>{" "}
                          <span className="text-sky-200/80">{e.event_type}</span>
                          {e.payload.tool ? ` · ${String(e.payload.tool)}` : ""}
                          {e.payload.path ? ` · ${String(e.payload.path)}` : ""}
                          {e.payload.status ? ` · ${String(e.payload.status)}` : ""}
                        </li>
                      ))}
                    </ol>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </article>
  );
}
