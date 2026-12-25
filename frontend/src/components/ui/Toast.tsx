import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import { AlertIcon, CheckIcon, CloseIcon, InfoIcon } from "../Icons";

export type ToastTone = "info" | "success" | "error";

interface ToastItem {
  id: number;
  message: string;
  tone: ToastTone;
}

interface ToastContextValue {
  notify: (message: string, tone?: ToastTone) => void;
  dismiss: (id: number) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const nextId = useRef(1);

  const dismiss = useCallback((id: number) => {
    setItems((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const notify = useCallback(
    (message: string, tone: ToastTone = "info") => {
      const id = nextId.current++;
      setItems((prev) => [...prev.slice(-3), { id, message, tone }]);
      window.setTimeout(() => dismiss(id), tone === "error" ? 6000 : 3800);
    },
    [dismiss],
  );

  const value = useMemo(() => ({ notify, dismiss }), [notify, dismiss]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div
        className="pointer-events-none fixed inset-x-3 bottom-4 z-[60] flex flex-col gap-2 sm:inset-x-auto sm:right-4 sm:w-full sm:max-w-sm"
        aria-live="polite"
        aria-atomic="true"
      >
        {items.map((item) => {
          const toneCls =
            item.tone === "success"
              ? "border-[var(--success-border)] text-[var(--success)]"
              : item.tone === "error"
                ? "border-[var(--danger-border)] text-[var(--danger)]"
                : "border-[var(--border-default)] text-[var(--accent-bright)]";
          return (
            <div
              key={item.id}
              role={item.tone === "error" ? "alert" : "status"}
              className={`animate-toast-in pointer-events-auto flex items-start gap-2.5 rounded-lg border bg-[var(--bg-surface-elevated)] px-3.5 py-2.5 shadow-[var(--shadow-elevated)] ${toneCls}`}
            >
              <span className="mt-0.5 shrink-0">
                {item.tone === "success" && <CheckIcon className="h-4 w-4" />}
                {item.tone === "error" && <AlertIcon className="h-4 w-4" />}
                {item.tone === "info" && <InfoIcon className="h-4 w-4" />}
              </span>
              <p className="min-w-0 flex-1 text-xs font-medium text-[var(--text-primary)]">
                {item.message}
              </p>
              <button
                type="button"
                aria-label="Dismiss notification"
                onClick={() => dismiss(item.id)}
                className="shrink-0 rounded p-0.5 text-[var(--text-muted)] transition hover:text-[var(--text-primary)]"
              >
                <CloseIcon className="h-3.5 w-3.5" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    throw new Error("useToast must be used within a ToastProvider");
  }
  return ctx;
}
