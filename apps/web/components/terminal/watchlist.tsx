"use client";

import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";

import { Api } from "@/lib/api";
import { useIntraday } from "@/lib/intraday";
import { fmtPct } from "@/lib/format";
import { dayChange, useQuotes } from "@/lib/quotes";
import type { Watchlist } from "@/lib/types";

import { LivePrice } from "../market";
import { SymbolSearch } from "../symbol-search";
import { cx, useToast } from "../ui";

const STARTER = ["RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK", "SBIN"];

/** The user's first watchlist, created with a few large NSE names on first visit. */
export function useWatchlist() {
  const toast = useToast();
  const [list, setList] = useState<Watchlist | null>(null);

  useEffect(() => {
    Api.watchlists()
      .then((all) => all[0] ?? Api.createWatchlist("My watchlist", STARTER))
      .then(setList)
      .catch((e) => toast({ tone: "danger", title: "Couldn't load your watchlist", body: (e as Error).message }));
  }, [toast]);

  const save = useCallback(
    async (symbols: string[]) => {
      if (!list) return;
      const previous = list;
      setList({ ...list, symbols }); // update the screen first, undo if the server says no
      try {
        setList(await Api.updateWatchlist(list.id, list.name, symbols));
      } catch (e) {
        setList(previous);
        toast({ tone: "danger", title: "Couldn't update the watchlist", body: (e as Error).message });
      }
    },
    [list, toast],
  );

  return { list, save };
}

/** A tiny line of today's closes, coloured by the day's direction. */
export function Sparkline({ symbol, last, trend, width = 64 }: { symbol: string; last?: string; trend: number; width?: number }) {
  const candles = useIntraday(symbol);
  const points = candles?.map((c) => Number(c.close)) ?? [];
  if (last && points.length) points.push(Number(last));
  if (points.length < 2) return <span className="block h-6" style={{ width }} aria-hidden />;
  const min = Math.min(...points);
  const max = Math.max(...points);
  const span = max - min || 1;
  const d = points
    .map((v, i) => `${i ? "L" : "M"}${((i / (points.length - 1)) * width).toFixed(1)},${(22 - ((v - min) / span) * 20).toFixed(1)}`)
    .join(" ");
  return (
    <svg viewBox={`0 0 ${width} 24`} style={{ width }} className="h-6 shrink-0 overflow-visible" aria-hidden>
      <path d={d} fill="none" strokeWidth={1.4} strokeLinejoin="round" className={trend < 0 ? "stroke-down" : "stroke-up"} />
    </svg>
  );
}

export function WatchlistPanel({
  selected,
  onSelect,
}: {
  selected: string;
  onSelect: (symbol: string) => void;
}) {
  const { list, save } = useWatchlist();
  const symbols = list?.symbols ?? [];
  const quotes = useQuotes(symbols);
  const rows = useRef<(HTMLButtonElement | null)[]>([]);

  // Arrow keys walk the list and open each stock, the way Kite's marketwatch does.
  function onKeyDown(e: KeyboardEvent<HTMLUListElement>) {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const i = symbols.indexOf(selected);
    const next = (i + (e.key === "ArrowDown" ? 1 : -1) + symbols.length) % symbols.length;
    onSelect(symbols[next]);
    rows.current[next]?.focus();
  }

  return (
    <div className="flex h-full flex-col">
      <div className="px-3 pt-1 pb-2">
        <SymbolSearch
          placeholder="Add a stock"
          exclude={symbols}
          onPick={(i) => {
            void save([...symbols, i.symbol]);
            onSelect(i.symbol);
          }}
        />
      </div>
      <ul onKeyDown={onKeyDown} className="min-h-0 flex-1 overflow-y-auto px-2 pb-2" aria-label={list?.name ?? "Watchlist"}>
        {list === null
          ? Array.from({ length: 6 }, (_, i) => <li key={i} className="my-1 h-12 animate-pulse rounded-2xl bg-accent-soft" />)
          : null}
        {symbols.map((s, n) => {
          const q = quotes[s];
          const ch = dayChange(q);
          const active = s === selected;
          return (
            <li key={s} className="group relative">
              <button
                ref={(el) => {
                  rows.current[n] = el;
                }}
                type="button"
                onClick={() => onSelect(s)}
                aria-current={active || undefined}
                className={cx(
                  "flex w-full items-center gap-3 rounded-2xl px-3 py-[calc(var(--row-y)-0.1rem)] text-left text-[length:var(--text-row)] transition-colors",
                  active ? "layer-lift" : "hover:bg-accent-soft",
                )}
              >
                <span className="min-w-0 flex-1 truncate font-semibold">{s}</span>
                <span className="max-xl:hidden group-hover:opacity-0 group-focus-within:opacity-0">
                  <Sparkline symbol={s} last={q?.last} trend={ch.abs} />
                </span>
                <span className="flex flex-col items-end leading-tight group-hover:opacity-0 group-focus-within:opacity-0">
                  <LivePrice value={q?.last} className="font-medium" />
                  <span className={cx("text-[0.7rem]", ch.abs > 0 ? "text-up" : ch.abs < 0 ? "text-down" : "text-faint")}>
                    {q ? fmtPct(ch.pct) : ""}
                  </span>
                </span>
              </button>
              <button
                type="button"
                aria-label={`Remove ${s} from watchlist`}
                onClick={() => void save(symbols.filter((x) => x !== s))}
                className="absolute top-1/2 right-2 hidden -translate-y-1/2 rounded-full px-2.5 py-1 text-xs font-semibold text-muted group-hover:block group-focus-within:block hover:bg-down-soft hover:text-down"
              >
                Remove
              </button>
            </li>
          );
        })}
        {list && !symbols.length ? (
          <li className="px-4 py-6 text-center text-sm text-muted">Your watchlist is empty. Search above to add stocks.</li>
        ) : null}
      </ul>
    </div>
  );
}
