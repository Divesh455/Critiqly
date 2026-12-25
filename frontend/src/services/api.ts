/** All HTTP calls. The session lives in HttpOnly cookies, never in localStorage. */
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public code?: string,
    public requestId?: string,
  ) {
    super(message);
  }
}

let refreshPromise: Promise<boolean> | null = null;

async function send(
  path: string,
  body?: unknown,
  method?: string,
  signal?: AbortSignal,
): Promise<Response> {
  return fetch(`/api/v1${path}`, {
    method: method ?? (body === undefined ? "GET" : "POST"),
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-Requested-With": "critiqly" },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });
}

async function refreshSession(): Promise<boolean> {
  if (!refreshPromise) {
    refreshPromise = send("/auth/refresh", undefined, "POST")
      .then((res) => res.ok)
      .catch(() => false)
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

export async function api<T>(
  path: string,
  body?: unknown,
  method?: string,
  signal?: AbortSignal,
): Promise<T> {
  let response = await send(path, body, method, signal);
  if (response.status === 401 && !path.startsWith("/auth/")) {
    if (await refreshSession()) {
      response = await send(path, body, method, signal);
    }
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const err = data?.error;
    throw new ApiError(
      err?.message ?? `Request failed (${response.status})`,
      response.status,
      err?.code,
      err?.request_id,
    );
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}
