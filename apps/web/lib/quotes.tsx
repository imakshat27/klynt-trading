"use client";

import { createContext, useContext, useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from "react";

import { Api } from "./api";
import { notifyTradingChanged } from "./hooks";
import { getStream, type StreamStatus } from "./stream";
import type { Quote } from "./types";

/**
 * One shared quote poller for the whole app. Components say which symbols they need with
 * `useQuotes([...])`; the provider fetches the union of all of them in a single request each
 * second, so a watchlist, a chart header and a positions table showing the same stock cost one
 * fetch, not three.
 *
 * Prices arrive over the WebSocket stream (lib/stream.ts) while it's connected; the 1-second
 * poll only runs while the stream is down, so the screen never goes stale. Components don't
 * know or care which one delivered the price.
 */
type Store = {
  quotes: Record<string, Quote>;
  subscribe: (symbols: string[]) => () => void;
};

const QuotesContext = createContext<Store | null>(null);

export function QuotesProvider({ children, intervalMs = 1000 }: { children: ReactNode; intervalMs?: number }) {
  const [quotes, setQuotes] = useState<Record<string, Quote>>({});
  const counts = useRef(new Map<string, number>());
  const [version, setVersion] = useState(0);

  const subscribe = useMemo(
    () => (symbols: string[]) => {
      for (const s of symbols) counts.current.set(s, (counts.current.get(s) ?? 0) + 1);
      setVersion((v) => v + 1);
      return () => {
        for (const s of symbols) {
          const n = (counts.current.get(s) ?? 1) - 1;
          if (n <= 0) counts.current.delete(s);
          else counts.current.set(s, n);
        }
      };
    },
    [],
  );

  const status = useStreamStatus();

  // Start the tab's stream; fold pushed quotes in, and turn order events into an instant refresh.
  useEffect(() => {
    const stream = getStream();
    const offQuotes = stream.onQuotes((rows) =>
      setQuotes((prev) => {
        const next = { ...prev };
        for (const q of rows) next[q.symbol] = q;
        return next;
      }),
    );
    const offEvents = stream.onEvents(() => notifyTradingChanged());
    stream.start();
    return () => {
      offQuotes();
      offEvents();
      stream.stop();
    };
  }, []);

  // Tell the stream which symbols are on screen whenever that set changes.
  useEffect(() => getStream().setSymbols([...counts.current.keys()]), [version]);

  // Fallback polling, only while the stream is down.
  useEffect(() => {
    if (status === "live") return;
    let stopped = false;
    async function load() {
      const symbols = [...counts.current.keys()];
      if (!symbols.length || document.visibilityState !== "visible") return;
      try {
        const rows = await Api.quotes(symbols);
        if (stopped) return;
        setQuotes((prev) => {
          const next = { ...prev };
          for (const q of rows) next[q.symbol] = q;
          return next;
        });
      } catch {
        /* keep the last known quotes; the health indicator reports a stale feed */
      }
    }
    void load();
    const id = setInterval(load, intervalMs);
    return () => {
      stopped = true;
      clearInterval(id);
    };
  }, [intervalMs, version, status]);

  return <QuotesContext.Provider value={{ quotes, subscribe }}>{children}</QuotesContext.Provider>;
}

export function useQuotes(symbols: string[]): Record<string, Quote | undefined> {
  const store = useContext(QuotesContext);
  if (!store) throw new Error("useQuotes must be used inside QuotesProvider");
  const key = [...new Set(symbols)].sort().join(",");
  const { subscribe } = store;
  useEffect(() => (key ? subscribe(key.split(",")) : undefined), [key, subscribe]);
  return store.quotes;
}

/** Change since the previous day's close: what "today's move" means on every screen. */
export function dayChange(q: Quote | undefined): { abs: number; pct: number } {
  if (!q || !q.prev_close) return { abs: 0, pct: 0 };
  const last = Number(q.last);
  const prev = Number(q.prev_close);
  return { abs: last - prev, pct: prev ? ((last - prev) / prev) * 100 : 0 };
}

/** Whether live prices are streaming ("live"), reconnecting, or down (polling instead). */
export function useStreamStatus(): StreamStatus {
  const stream = getStream();
  return useSyncExternalStore(stream.subscribeStatus, stream.getStatus, () => "offline");
}
