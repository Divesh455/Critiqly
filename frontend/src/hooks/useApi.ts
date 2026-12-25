import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api } from "../services/api";

/** Load a resource, optionally polling while `intervalMs` is set, with abort safety. */
export function useApi<T>(path: string | null, intervalMs?: number) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const abortRef = useRef<AbortController | null>(null);
  const stopRef = useRef(false);

  const reload = useCallback(async () => {
    if (!path) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const next = await api<T>(path, undefined, "GET", controller.signal);
      if (!controller.signal.aborted) {
        setData(next);
        setError("");
      }
    } catch (e) {
      if (controller.signal.aborted) return;
      if (e instanceof ApiError && (e.status === 401 || e.status === 404)) {
        stopRef.current = true;
      }
      setError((e as Error).message);
    }
  }, [path]);

  useEffect(() => {
    stopRef.current = false;
    setData(undefined);
    setError("");
    void reload();
    return () => abortRef.current?.abort();
  }, [reload]);

  useEffect(() => {
    if (!intervalMs || !path) return;
    const timer = setInterval(() => {
      if (!stopRef.current) void reload();
    }, intervalMs);
    return () => clearInterval(timer);
  }, [reload, intervalMs, path]);

  return { data, error, reload };
}
