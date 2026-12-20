"use client";

import { useCallback, useEffect, useState } from "react";

import { Api } from "@/lib/api";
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

  return (
    <div className="flex h-full flex-col">
      <div className="px-3 pt-3 pb-2">
        <SymbolSearch
          placeholder="Add a stock"
          exclude={symbols}
          onPick={(i) => {
            void save([...symbols, i.symbol]);
            onSelect(i.symbol);
          }}
        />
      </div>
      <ul className="min-h-0 flex-1 overflow-y-auto px-1.5 pb-2" aria-label={list?.name ?? "Watchlist"}>
        {list === null
          ? Array.from({ length: 6 }, (_, i) => <li key={i} className="mx-1.5 my-1 h-10 animate-pulse rounded-full bg-sunken/60" />)
          : null}
        {symbols.map((s) => {
          const q = quotes[s];
          const ch = dayChange(q);
          const active = s === selected;
          return (
            <li key={s} className="group relative">
              <button
                type="button"
                onClick={() => onSelect(s)}
                aria-current={active || undefined}
                className={cx(
                  "flex w-full items-center justify-between gap-2 rounded-full px-3.5 py-[calc(var(--row-y)+0.05rem)] text-left text-[length:var(--text-row)]",
                  active ? "bg-accent-soft" : "hover:bg-sunken",
                )}
              >
                <span className={cx("font-semibold", active && "text-accent-strong")}>{s}</span>
                <span className="flex items-baseline gap-2.5 group-hover:opacity-0 group-focus-within:opacity-0">
                  <span className={cx("text-xs", ch.abs > 0 ? "text-up" : ch.abs < 0 ? "text-down" : "text-faint")}>
                    {q ? fmtPct(ch.pct) : ""}
                  </span>
                  <LivePrice value={q?.last} className="min-w-[4.5rem] text-right" />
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
