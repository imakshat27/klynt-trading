"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

import { DENSITY_KEY, THEME_KEY } from "./prefs-script";

export type Theme = "dark" | "light";
export type Density = "comfortable" | "compact";

type Prefs = {
  theme: Theme;
  density: Density;
  setTheme: (t: Theme) => void;
  setDensity: (d: Density) => void;
};

const PrefsContext = createContext<Prefs | null>(null);

export function PrefsProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<Theme>("dark");
  const [density, setDensityState] = useState<Density>("comfortable");

  useEffect(() => {
    const d = document.documentElement.dataset;
    setThemeState(d.theme === "light" ? "light" : "dark");
    setDensityState(d.density === "compact" ? "compact" : "comfortable");
  }, []);

  const setTheme = useCallback((t: Theme) => {
    document.documentElement.dataset.theme = t;
    localStorage.setItem(THEME_KEY, t);
    setThemeState(t);
  }, []);

  const setDensity = useCallback((n: Density) => {
    document.documentElement.dataset.density = n;
    localStorage.setItem(DENSITY_KEY, n);
    setDensityState(n);
  }, []);

  return (
    <PrefsContext.Provider value={{ theme, density, setTheme, setDensity }}>{children}</PrefsContext.Provider>
  );
}

export function usePrefs(): Prefs {
  const ctx = useContext(PrefsContext);
  if (!ctx) throw new Error("usePrefs must be used inside PrefsProvider");
  return ctx;
}

/** A small persisted value, e.g. which table columns are visible. */
export function useStoredState<T>(key: string, initial: T): [T, (v: T) => void] {
  const [value, setValue] = useState<T>(initial);
  useEffect(() => {
    try {
      const raw = localStorage.getItem(key);
      if (raw !== null) setValue(JSON.parse(raw) as T);
    } catch {
      /* ignore corrupt storage */
    }
  }, [key]);
  const set = useCallback(
    (v: T) => {
      setValue(v);
      localStorage.setItem(key, JSON.stringify(v));
    },
    [key],
  );
  return [value, set];
}
