"use client";

import {
  CandlestickSeries,
  ColorType,
  createChart,
  CrosshairMode,
  HistogramSeries,
  type IChartApi,
  type ISeriesApi,
  type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useRef, useState } from "react";

import { Api } from "@/lib/api";
import { nseOpen } from "@/lib/format";
import { usePrefs } from "@/lib/prefs";
import type { Candle, Quote } from "@/lib/types";

/**
 * Candlestick chart (TradingView's open-source lightweight-charts). History comes from
 * /market/candles; between refreshes the live quote updates the newest candle so the chart
 * moves every second like a broker's.
 *
 * The library draws times in UTC. Indian traders read charts in IST, so every timestamp is
 * shifted by +5:30 before it reaches the chart (a common, display-only trick).
 */
const IST_OFFSET = 19800;

type Bar = { time: UTCTimestamp; open: number; high: number; low: number; close: number };

const toBar = (c: Candle): Bar => ({
  time: (Math.floor(new Date(c.start).getTime() / 1000) + IST_OFFSET) as UTCTimestamp,
  open: Number(c.open),
  high: Number(c.high),
  low: Number(c.low),
  close: Number(c.close),
});

function palette() {
  const css = getComputedStyle(document.documentElement);
  const v = (name: string) => css.getPropertyValue(name).trim();
  return {
    text: v("--text-faint"),
    grid: v("--line-soft"),
    line: v("--line"),
    up: v("--up"),
    down: v("--down"),
    font: getComputedStyle(document.body).fontFamily,
  };
}

export function PriceChart({ symbol, interval, quote }: { symbol: string; interval: number; quote: Quote | undefined }) {
  const host = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const candles = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volume = useRef<ISeriesApi<"Histogram"> | null>(null);
  const last = useRef<Bar | null>(null);
  const { theme } = usePrefs();
  const [error, setError] = useState<string | null>(null);

  // Create the chart once.
  useEffect(() => {
    if (!host.current) return;
    const c = createChart(host.current, {
      autoSize: true,
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.08, bottom: 0.22 } },
      timeScale: { borderVisible: false, timeVisible: true, secondsVisible: false, rightOffset: 6 },
    });
    candles.current = c.addSeries(CandlestickSeries, { borderVisible: false, priceLineVisible: true });
    volume.current = c.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "vol", lastValueVisible: false, priceLineVisible: false });
    c.priceScale("vol").applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
    chart.current = c;
    return () => {
      c.remove();
      chart.current = null;
    };
  }, []);

  // Colours follow the theme.
  useEffect(() => {
    const p = palette();
    chart.current?.applyOptions({
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: p.text, fontFamily: p.font, fontSize: 11 },
      grid: { vertLines: { color: p.grid }, horzLines: { color: p.grid } },
      crosshair: { vertLine: { color: p.line, labelBackgroundColor: p.line }, horzLine: { color: p.line, labelBackgroundColor: p.line } },
    });
    candles.current?.applyOptions({ upColor: p.up, downColor: p.down, wickUpColor: p.up, wickDownColor: p.down });
  }, [theme]);

  // Load history when the symbol or timeframe changes, and re-sync every 30 seconds.
  useEffect(() => {
    let cancelled = false;
    async function load(fit: boolean) {
      try {
        const rows = await Api.candles(symbol, interval, 400);
        if (cancelled || !candles.current || !volume.current) return;
        const bars = rows.map(toBar);
        const p = palette();
        candles.current.setData(bars);
        volume.current.setData(
          rows.map((c, i) => ({
            time: bars[i].time,
            value: Number(c.volume),
            color: `${Number(c.close) >= Number(c.open) ? p.up : p.down}55`,
          })),
        );
        last.current = bars.at(-1) ?? null;
        if (fit) chart.current?.timeScale().scrollToRealTime();
        setError(null);
      } catch (e) {
        if (!cancelled) setError((e as Error).message);
      }
    }
    void load(true);
    const id = setInterval(() => load(false), 30_000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [symbol, interval]);

  // Fold each live quote into the newest candle (or start a new one when the period rolls over).
  useEffect(() => {
    if (!quote || quote.symbol !== symbol || !candles.current || !last.current) return;
    // Real prices outside the session (NSE's closing price, re-checked in the evening) aren't
    // trades in a new candle: leave the day's candles as they are.
    if (!quote.simulated && !nseOpen(new Date(quote.timestamp))) return;
    const price = Number(quote.last);
    const t = Math.floor(new Date(quote.timestamp).getTime() / 1000);
    const bucket = (Math.floor(t / interval) * interval + IST_OFFSET) as UTCTimestamp;
    const prev = last.current;
    if (bucket < prev.time) return;
    const bar: Bar =
      bucket === prev.time
        ? { ...prev, high: Math.max(prev.high, price), low: Math.min(prev.low, price), close: price }
        : { time: bucket, open: prev.close, high: Math.max(prev.close, price), low: Math.min(prev.close, price), close: price };
    candles.current.update(bar);
    last.current = bar;
  }, [quote, symbol, interval]);

  return (
    <div className="relative h-full min-h-72">
      <div ref={host} className="absolute inset-0" />
      {error ? (
        <p className="absolute inset-x-0 top-1/2 text-center text-sm text-muted">Couldn&apos;t load the chart: {error}</p>
      ) : null}
    </div>
  );
}
