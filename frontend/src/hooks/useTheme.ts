import { useCallback, useEffect, useState } from "react";

export type ThemeId = "ocean" | "graphite" | "light";

const STORAGE_KEY = "critiqly-theme";
const VALID_THEMES: ThemeId[] = ["ocean", "graphite", "light"];

function readStoredTheme(): ThemeId {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (raw && VALID_THEMES.includes(raw as ThemeId)) return raw as ThemeId;
  } catch {
    // Storage may be unavailable in private browsing contexts.
  }
  return "ocean";
}

export function useTheme() {
  const [theme, setThemeState] = useState<ThemeId>(() =>
    typeof window === "undefined" ? "ocean" : readStoredTheme(),
  );

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      window.localStorage.setItem(STORAGE_KEY, theme);
    } catch {
      // Ignore storage write errors.
    }
  }, [theme]);

  const setTheme = useCallback((next: ThemeId) => {
    setThemeState(next);
  }, []);

  return { theme, setTheme, themes: VALID_THEMES };
}
