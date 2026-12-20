"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Fetch now, then again every `intervalMs` while the tab is visible. Returns the latest data,
 * the latest error and a `refresh()` to fetch immediately (e.g. right after placing an order).
 * Phase 1B replaces most polling with a WebSocket stream.
 */
export function usePoll<T>(fetcher: () => Promise<T>, intervalMs: number, deps: unknown[] = []) {
  return usePollOn(fetcher, intervalMs, deps);
}

const TRADING_EVENT = "klynt:trading-changed";

/** Tell every open view that orders, positions or funds just changed (e.g. an order was placed). */
export function notifyTradingChanged() {
  window.dispatchEvent(new Event(TRADING_EVENT));
}

/** Like usePoll, but also refreshes immediately whenever `notifyTradingChanged()` fires. */
export function useTradingPoll<T>(fetcher: () => Promise<T>, intervalMs: number, deps: unknown[] = []) {
  const result = usePollOn(fetcher, intervalMs, deps);
  const { refresh } = result;
  useEffect(() => {
    const onChange = () => {
      void refresh();
      // The paper broker fills market orders on the next market tick; look again shortly after.
      setTimeout(() => void refresh(), 1200);
    };
    window.addEventListener(TRADING_EVENT, onChange);
    return () => window.removeEventListener(TRADING_EVENT, onChange);
  }, [refresh]);
  return result;
}

function usePollOn<T>(fetcher: () => Promise<T>, intervalMs: number, deps: unknown[]) {
  const [data, setData] = useState<T | undefined>(undefined);
  const [error, setError] = useState<Error | undefined>(undefined);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;
  const inflight = useRef(false);

  const refresh = useCallback(async () => {
    if (inflight.current) return;
    inflight.current = true;
    try {
      setData(await fetcherRef.current());
      setError(undefined);
    } catch (e) {
      setError(e as Error);
    } finally {
      inflight.current = false;
    }
  }, []);

  useEffect(() => {
    setData(undefined);
    void refresh();
    const id = setInterval(() => {
      if (document.visibilityState === "visible") void refresh();
    }, intervalMs);
    const onVisible = () => document.visibilityState === "visible" && void refresh();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", onVisible);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [intervalMs, refresh, ...deps]);

  return { data, error, refresh };
}

/** Remembers the previous value of something, e.g. to tint a price that just ticked. */
export function usePrevious<T>(value: T): T | undefined {
  const ref = useRef<T | undefined>(undefined);
  useEffect(() => {
    ref.current = value;
  }, [value]);
  return ref.current;
}

/** Close a popover on outside click or Escape. */
export function useDismiss(open: boolean, onClose: () => void, ref: React.RefObject<HTMLElement | null>) {
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onClose();
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, onClose, ref]);
}
