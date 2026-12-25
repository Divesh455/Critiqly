import { useEffect, useState, type FormEvent } from "react";
import { ErrorText } from "../components/ErrorText";
import {
  BookIcon,
  CheckIcon,
  GitHubIcon,
  LogoMark,
  SpinnerIcon,
  TerminalIcon,
} from "../components/Icons";
import { api } from "../services/api";
import type { AuthConfig, GitHubVerify } from "../types/api";

const AUTH_ERROR_LABELS: Record<string, string> = {
  github_not_configured: "GitHub OAuth is not configured on the server yet.",
  github_denied: "GitHub sign-in was cancelled.",
  invalid_state: "GitHub sign-in expired. Please try again.",
  token_exchange_failed: "Could not complete GitHub sign-in.",
  token_missing: "GitHub did not return an access token.",
  email_already_linked: "That email is already linked to another account.",
  github_revoked: "GitHub access expired. Please sign in again.",
  github_auth_failed: "GitHub authentication failed. Please try again.",
};

export function Login({ onDone }: { onDone: () => void }) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [useEmail, setUseEmail] = useState(false);
  const [githubUsername, setGithubUsername] = useState("");
  const [verified, setVerified] = useState<GitHubVerify | null>(null);
  const [checking, setChecking] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [config, setConfig] = useState<AuthConfig | null>(null);

  useEffect(() => {
    api<AuthConfig>("/auth/config").then(
      setConfig,
      () => setConfig({ github_oauth_enabled: false, password_auth_enabled: true }),
    );
    const params = new URLSearchParams(window.location.search);
    const authError = params.get("auth_error");
    if (authError) {
      setError(AUTH_ERROR_LABELS[authError] ?? "Sign-in failed. Please try again.");
      params.delete("auth_error");
      const clean = `${window.location.pathname}${params.toString() ? `?${params}` : ""}`;
      window.history.replaceState({}, "", clean);
    }
  }, []);

  async function verifyUsername(raw?: string): Promise<GitHubVerify | null> {
    const cleaned = (raw ?? githubUsername).trim().replace(/^@/, "");
    if (!cleaned) {
      setVerified(null);
      return null;
    }
    setChecking(true);
    setError("");
    try {
      const result = await api<GitHubVerify>(
        `/auth/github/verify?username=${encodeURIComponent(cleaned)}`,
      );
      setVerified(result);
      return result;
    } catch (e) {
      setVerified(null);
      setError((e as Error).message);
      return null;
    } finally {
      setChecking(false);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (useEmail) {
        await api(`/auth/${mode}`, { email, password });
      } else {
        const cleaned = githubUsername.trim().replace(/^@/, "");
        const check =
          verified && verified.github_login?.toLowerCase() === cleaned.toLowerCase()
            ? verified
            : await verifyUsername(cleaned);
        if (!check?.exists) {
          setError(check?.message ?? "Enter a valid GitHub username.");
          return;
        }
        await api(`/auth/github-account/${mode}`, {
          github_username: check.github_login ?? cleaned,
          password,
        });
      }
      onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="ocean-bg relative flex min-h-dvh flex-col overflow-x-clip overflow-y-auto text-slate-100">
      {/* Subtle geometric grid + radial cyan glow */}
      <div className="ocean-grid pointer-events-none absolute inset-0" />
      <div className="pointer-events-none absolute -top-32 right-[10%] h-[24rem] w-[24rem] rounded-full bg-sky-500/12 blur-[110px] sm:h-[32rem] sm:w-[32rem]" />
      <div className="pointer-events-none absolute bottom-[-8rem] left-[-6rem] h-[20rem] w-[20rem] rounded-full bg-cyan-500/8 blur-[100px] sm:h-[26rem] sm:w-[26rem]" />

      {/* Minimal Top Brand Bar */}
      <header className="relative z-10 mx-auto flex w-full max-w-6xl items-center px-4 py-4 sm:px-6 sm:py-5">
        <div className="flex items-center gap-2.5">
          <LogoMark className="h-7 w-7" />
          <span className="text-lg font-bold tracking-tight text-white">
            Critiq<span className="text-sky-400">ly</span>
          </span>
        </div>
      </header>

      {/* Main Hero + Auth Panel */}
      <section className="relative z-10 mx-auto grid w-full max-w-6xl flex-1 items-center gap-8 px-4 pb-8 pt-2 sm:px-6 lg:grid-cols-12 lg:gap-10 lg:pb-12">
        {/* Left Hero Copy */}
        <div className="space-y-4 text-center sm:space-y-6 lg:col-span-7 lg:text-left">
          <h1 className="text-3xl font-bold leading-[1.12] tracking-tight text-white sm:text-5xl lg:text-[3.4rem]">
            Understand Any Codebase
            <br />
            with{" "}
            <span className="bg-gradient-to-r from-sky-300 via-sky-400 to-cyan-300 bg-clip-text text-transparent">
              Live AI
            </span>
          </h1>
          <p className="mx-auto max-w-lg text-sm leading-relaxed text-slate-400 sm:text-base lg:mx-0">
            Connect your GitHub repositories, query code and live issues in one place,
            and review isolated fixes before anything touches your repo.
          </p>

          <div className="flex flex-wrap justify-center gap-x-5 gap-y-3 pt-1 text-xs text-slate-300 sm:gap-6 sm:text-sm lg:justify-start">
            <div className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg border border-sky-400/25 bg-sky-500/10 text-sky-400 sm:h-8 sm:w-8">
                <GitHubIcon className="h-3.5 w-3.5 sm:h-4 sm:w-4" />
              </span>
              <span>GitHub MCP</span>
            </div>
            <div className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg border border-sky-400/25 bg-sky-500/10 text-sky-400 sm:h-8 sm:w-8">
                <BookIcon className="h-3.5 w-3.5 sm:h-4 sm:w-4" />
              </span>
              <span>Repository RAG</span>
            </div>
            <div className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg border border-sky-400/25 bg-sky-500/10 text-sky-400 sm:h-8 sm:w-8">
                <TerminalIcon className="h-3.5 w-3.5 sm:h-4 sm:w-4" />
              </span>
              <span>Safe Patches</span>
            </div>
          </div>
        </div>

        {/* Right Sleek Auth Card */}
        <div className="mx-auto w-full max-w-md space-y-5 rounded-3xl border border-sky-400/20 bg-[#061320]/80 p-5 shadow-[0_24px_80px_rgba(0,0,0,0.65)] backdrop-blur-xl sm:p-7 lg:col-span-5">
          <div className="space-y-1 text-center">
            <h2 className="text-xl font-semibold text-white">
              {mode === "register" ? "Create account" : "Sign in"}
            </h2>
            <p className="text-xs text-slate-400">
              {config?.github_oauth_enabled
                ? "Connect with GitHub to get started"
                : "Sign in with your GitHub username or email"}
            </p>
          </div>

          {config?.github_oauth_enabled && (
            <>
              <a
                href="/api/v1/auth/github/login"
                className="btn w-full py-2.5"
              >
                <GitHubIcon className="h-4 w-4" />
                Continue with GitHub
              </a>

              <div className="flex items-center gap-3 text-[11px] text-slate-500">
                <div className="h-px flex-1 bg-sky-400/15" />
                <span>or</span>
                <div className="h-px flex-1 bg-sky-400/15" />
              </div>
            </>
          )}

          <div className="grid grid-cols-2 rounded-full border border-sky-400/15 bg-[#030b14]/80 p-1 text-xs">
            <button
              type="button"
              onClick={() => { setMode("login"); setError(""); }}
              className={`rounded-full py-1.5 font-medium transition ${
                mode === "login"
                  ? "bg-sky-500/20 text-sky-100 shadow-sm"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Sign in
            </button>
            <button
              type="button"
              onClick={() => { setMode("register"); setError(""); }}
              className={`rounded-full py-1.5 font-medium transition ${
                mode === "register"
                  ? "bg-sky-500/20 text-sky-100 shadow-sm"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Register
            </button>
          </div>

          <form onSubmit={(e) => void submit(e)} className="space-y-3.5">
            {useEmail ? (
              <label className="block space-y-1.5 text-xs">
                <span className="text-slate-300">Email</span>
                <input
                  className="field"
                  type="email"
                  required
                  autoComplete="email"
                  placeholder="you@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </label>
            ) : (
              <div className="space-y-2">
                <label className="block space-y-1.5 text-xs">
                  <span className="text-slate-300">GitHub username</span>
                  <div className="flex gap-2">
                    <input
                      className="field"
                      type="text"
                      required
                      autoComplete="username"
                      placeholder="octocat"
                      value={githubUsername}
                      onChange={(e) => {
                        setGithubUsername(e.target.value);
                        setVerified(null);
                        setError("");
                      }}
                      onBlur={() => {
                        if (githubUsername.trim()) void verifyUsername();
                      }}
                    />
                    <button
                      type="button"
                      className="btn-quiet shrink-0 px-3.5 text-xs"
                      disabled={checking || !githubUsername.trim()}
                      onClick={() => void verifyUsername()}
                    >
                      {checking ? <SpinnerIcon className="h-3.5 w-3.5" /> : "Verify"}
                    </button>
                  </div>
                </label>

                {verified?.exists && (
                  <div className="flex items-center gap-2.5 rounded-xl border border-emerald-400/25 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
                    {verified.avatar_url && (
                      <img
                        src={verified.avatar_url}
                        alt={verified.github_login ?? ""}
                        className="h-6 w-6 rounded-full border border-emerald-400/40"
                      />
                    )}
                    <div className="min-w-0 flex-1 truncate">
                      <span className="font-medium text-emerald-100">
                        {verified.display_name || verified.github_login}
                      </span>{" "}
                      <span className="text-emerald-300/80">@{verified.github_login}</span>
                    </div>
                    <CheckIcon className="h-4 w-4 shrink-0 text-emerald-400" />
                  </div>
                )}

                {verified && !verified.exists && (
                  <p role="alert" className="text-xs text-rose-400">
                    {verified.message ?? "GitHub username not found."}
                  </p>
                )}
              </div>
            )}

            <label className="block space-y-1.5 text-xs">
              <span className="text-slate-300">
                {mode === "register" ? "Password (10+ characters)" : "Password"}
              </span>
              <input
                className="field"
                type="password"
                required
                minLength={mode === "register" ? 10 : 1}
                autoComplete={mode === "register" ? "new-password" : "current-password"}
                placeholder={
                  useEmail
                    ? "Enter password"
                    : mode === "register"
                      ? "Create a Critiqly password"
                      : "Enter Critiqly password"
                }
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>

            <ErrorText message={error} />

            <button
              className={config?.github_oauth_enabled ? "btn-quiet w-full py-2.5" : "btn w-full py-2.5"}
              type="submit"
              disabled={busy || checking}
            >
              {busy && <SpinnerIcon />}
              {mode === "register" ? "Create account" : "Sign in"}
            </button>
          </form>

          <div className="text-center">
            <button
              type="button"
              className="text-xs text-slate-400 transition hover:text-sky-300"
              onClick={() => {
                setUseEmail((v) => !v);
                setError("");
              }}
            >
              {useEmail ? "Use GitHub username instead" : "Use email instead"}
            </button>
          </div>
        </div>
      </section>
    </main>
  );
}
