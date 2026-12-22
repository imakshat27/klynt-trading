"use client";

import { AreaSeries, ColorType, createChart, type IChartApi, type ISeriesApi, LineSeries } from "lightweight-charts";
import { useEffect, useRef, useState } from "react";

import { fmtDay, moneyWhole, plainPct } from "@/lib/format";
import { usePrefs } from "@/lib/prefs";
import type { BacktestDetail } from "@/lib/types";

/**
 * Two stacked charts sharing one time axis: what the money was worth each day (the strategy
 * against buying and holding), and below it how far the strategy was under its best value.
 */
export function EquityChart({ curve }: { curve: BacktestDetail["curve"] }) {
  const { theme } = usePrefs();
  const host = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const series = useRef<{ strategy: ISeriesApi<"Line">; hold: ISeriesApi<"Line">; drop: ISeriesApi<"Area"> } | null>(null);
  const [hover, setHover] = useState<number | null>(null);

  useEffect(() => {
    if (!host.current) return;
    const c = createChart(host.current, {
      autoSize: true,
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false },
      handleScroll: false,
      handleScale: false,
    });
    const value = { priceFormat: { type: "custom" as const, formatter: moneyWhole }, lastValueVisible: false, priceLineVisible: false };
    const hold = c.addSeries(LineSeries, { ...value, lineWidth: 1 });
    const strategy = c.addSeries(LineSeries, { ...value, lineWidth: 2 });
    const drop = c.addSeries(
      AreaSeries,
      {
        lineWidth: 1,
        invertFilledArea: true,
        lastValueVisible: false,
        priceLineVisible: false,
        priceFormat: { type: "custom", formatter: (v: number) => `${v.toFixed(0)}%`, minMove: 0.01 },
      },
      1,
    );
    c.panes()[0].setStretchFactor(3);
    c.panes()[1].setStretchFactor(1);
    c.subscribeCrosshairMove((p) => setHover(p.time && p.logical !== undefined ? p.logical : null));
    chart.current = c;
    series.current = { strategy, hold, drop };
    return () => {
      c.remove();
      chart.current = null;
      series.current = null;
    };
  }, []);

  useEffect(() => {
    const css = getComputedStyle(document.documentElement);
    const v = (name: string) => css.getPropertyValue(name).trim();
    const line = { color: v("--line"), labelBackgroundColor: v("--text-muted") };
    chart.current?.applyOptions({
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: v("--text-faint"),
        fontFamily: getComputedStyle(document.body).fontFamily,
        fontSize: 11,
        panes: { separatorColor: v("--line-soft"), enableResize: false },
      },
      grid: { vertLines: { visible: false }, horzLines: { color: v("--line-soft") } },
      crosshair: { vertLine: line, horzLine: line },
    });
    series.current?.strategy.applyOptions({ color: v("--accent") });
    series.current?.hold.applyOptions({ color: v("--text-faint") });
    series.current?.drop.applyOptions({ lineColor: v("--down"), topColor: v("--down-soft"), bottomColor: v("--down-soft") });
  }, [theme]);

  useEffect(() => {
    const s = series.current;
    if (!s) return;
    s.strategy.setData(curve.map(([time, v]) => ({ time, value: v })));
    s.hold.setData(curve.map(([time, , v]) => ({ time, value: v })));
    s.drop.setData(curve.map(([time, , , v]) => ({ time, value: v })));
    chart.current?.timeScale().fitContent();
  }, [curve]);

  const at = curve[hover ?? curve.length - 1] ?? curve[curve.length - 1];
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-[0.8125rem]">
        <span className="text-muted">{fmtDay(at[0])}</span>
        <span className="flex items-center gap-2">
          <i aria-hidden className="h-0.5 w-4 rounded-full bg-accent" />
          Strategy <b className="font-semibold tabular-nums">{moneyWhole(at[1])}</b>
        </span>
        <span className="flex items-center gap-2">
          <i aria-hidden className="h-0.5 w-4 rounded-full bg-faint" />
          Buy and hold <b className="font-semibold tabular-nums">{moneyWhole(at[2])}</b>
        </span>
        <span className="flex items-center gap-2">
          <i aria-hidden className="h-2.5 w-4 rounded-sm bg-down-soft" />
          Below its best <b className="font-semibold tabular-nums">{plainPct(Math.abs(at[3]))}</b>
        </span>
      </div>
      <div ref={host} className="h-80 w-full" role="img" aria-label="Value of the strategy and of buying and holding, day by day, with the strategy's falls below" />
    </div>
  );
}
