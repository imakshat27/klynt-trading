"use client";

import { useEffect, useState } from "react";

import { Api } from "./api";
import type { Candle } from "./types";

/**
 * Today's 15-minute candles for a stock, shared by every component that asks.
 *
 * The watchlist draws a sparkline per row and the chart header shows the day's open, high
 * and low; both need the same data. A tiny module-level cache means each stock is fetched
 * once per 30 seconds however many places show it. "Today" is counted from midnight IST,
 * because that's when the Indian trading day starts, not midnight UTC.
 */
const TTL_MS = 30_000;
const IST_MS = 5.5 * 3600 * 1000;

type Entry = { at: number; promise: Promise<Candle[]> };
const cache = new Map<string, Entry>();

function istMidnightUtcMs(now = Date.now()) {
  const day = Math.floor((now + IST_MS) / 86_400_000) * 86_400_000;
  return day - IST_MS;
}

function load(symbol: string): Promise<Candle[]> {
  const hit = cache.get(symbol);
  if (hit && Date.now() - hit.at < TTL_MS) return hit.promise;
  const since = istMidnightUtcMs();
  const promise = Api.candles(symbol, 900, 100)
    .then((all) => all.filter((c) => new Date(c.start).getTime() >= since))
    .catch((e) => {
      cache.delete(symbol); // don't remember failures
      throw e;
    });
  cache.set(symbol, { at: Date.now(), promise });
  return promise;
}

export function useIntraday(symbol: string | undefined): Candle[] | undefined {
  const [data, setData] = useState<{ symbol: string; candles: Candle[] }>();
  useEffect(() => {
    if (!symbol) return;
    let alive = true;
    const run = () =>
      load(symbol)
        .then((candles) => alive && setData({ symbol, candles }))
        .catch(() => undefined);
    void run();
    const t = setInterval(run, TTL_MS);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [symbol]);
  return data && data.symbol === symbol ? data.candles : undefined;
}

/** Open, high and low since the IST open, folding in the live price so the high/low never lag. */
export function dayRange(candles: Candle[] | undefined, last?: string) {
  if (!candles?.length) return undefined;
  let high = -Infinity;
  let low = Infinity;
  for (const c of candles) {
    high = Math.max(high, Number(c.high));
    low = Math.min(low, Number(c.low));
  }
  const l = Number(last);
  if (Number.isFinite(l)) {
    high = Math.max(high, l);
    low = Math.min(low, l);
  }
  return { open: Number(candles[0].open), high, low };
}
