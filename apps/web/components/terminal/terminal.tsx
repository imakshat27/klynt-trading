"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { Api } from "@/lib/api";
import { fmtPrice, nseOpen } from "@/lib/format";
import { useTradingPoll } from "@/lib/hooks";
import { dayRange, useIntraday } from "@/lib/intraday";
import { useStoredState } from "@/lib/prefs";
import { dayChange, useQuotes } from "@/lib/quotes";
import type { Quote, Side } from "@/lib/types";

import { Change, LivePrice, RangeBar } from "../market";
import { SymbolSearch, useInstrumentsFor } from "../symbol-search";
import { isWorking, OrdersTable, PositionsTable, TradesTable } from "../tables";
import { Button, cx, Panel, PillGroup, Tag } from "../ui";
import { OrderTicket } from "./order-ticket";
import { PriceChart } from "./price-chart";
import { WatchlistPanel } from "./watchlist";

const TIMEFRAMES = [
  { value: 60, label: "1m" },
  { value: 300, label: "5m" },
  { value: 900, label: "15m" },
  { value: 3600, label: "1h" },
];

type BottomTab = "positions" | "open" | "trades";

export function Terminal() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const symbol = (params.get("s") ?? "RELIANCE").toUpperCase();
  const select = (s: string) => router.replace(`${pathname}?s=${encodeURIComponent(s)}`, { scroll: false });

  const [interval, setInterval_] = useStoredState<number>("klynt.chart.interval", 300);
  const [showWatchlist, setShowWatchlist] = useStoredState<boolean>("klynt.terminal.watchlist", true);
  const [tab, setTab] = useState<BottomTab>("positions");
  const [side, setSide] = useState<Side>("BUY");

  const instrument = useInstrumentsFor([symbol]).get(symbol);
  const quote = useQuotes([symbol])[symbol];
  const change = dayChange(quote);

  const portfolio = useTradingPoll(Api.portfolio, 3000);
  const orders = useTradingPoll(() => Api.orders(undefined, 100), 3000);
  const trades = useTradingPoll(() => Api.executions(100), 5000);
  const open = orders.data?.filter(isWorking);
  const positionCount = portfolio.data?.positions.filter((p) => Number(p.quantity) !== 0).length ?? 0;

  // Keyboard: B and S open the ticket on that side with the quantity selected, like Kite's
  // buy/sell window. Ignored while typing in a field so "S" in a search box stays an "S".
  const [focusTicket, setFocusTicket] = useState(0);
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const el = e.target as HTMLElement;
      if (e.metaKey || e.ctrlKey || e.altKey || el.closest("input, textarea, select, [contenteditable]")) return;
      const k = e.key.toLowerCase();
      if (k !== "b" && k !== "s") return;
      e.preventDefault();
      setSide(k === "b" ? "BUY" : "SELL");
      setFocusTicket((n) => n + 1);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const intraday = useIntraday(symbol);
  const range = dayRange(intraday, quote?.last);

  return (
    <div
      className={cx(
        // One workspace that fills the screen from laptop width up: nothing scrolls but the lists.
        "grid gap-[var(--gap)] lg:h-[calc(100dvh-4.25rem-2*var(--gap))] lg:grid-rows-[minmax(0,1fr)_minmax(11rem,32%)]",
        showWatchlist
          ? "lg:grid-cols-[13.5rem_minmax(0,1fr)_17.5rem] xl:grid-cols-[16rem_minmax(0,1fr)_19.5rem]"
          : "lg:grid-cols-[minmax(0,1fr)_17.5rem] xl:grid-cols-[minmax(0,1fr)_19.5rem]",
      )}
    >
      {showWatchlist ? (
        <Panel
          title="Watchlist"
          actions={
            <Button size="sm" tone="ghost" onClick={() => setShowWatchlist(false)} aria-label="Hide watchlist">
              Hide
            </Button>
          }
          className="max-lg:hidden lg:row-span-2"
          bodyClassName="min-h-0 flex-1"
        >
          <WatchlistPanel selected={symbol} onSelect={select} />
        </Panel>
      ) : null}

      <Panel className="min-h-0" bodyClassName="flex min-h-0 flex-col">
        {/* Below lg the watchlist is hidden; this keeps stock switching one tap away. */}
        <SymbolSearch className="mx-3 mt-3 lg:hidden" placeholder="Search stocks" onPick={(i) => select(i.symbol)} />
        <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3 px-[var(--panel-pad)] pt-[calc(var(--panel-pad)-0.25rem)]">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              {!showWatchlist ? (
                <Button size="sm" tone="outline" className="max-lg:hidden" onClick={() => setShowWatchlist(true)}>
                  Watchlist
                </Button>
              ) : null}
              <h1 className="text-base font-bold tracking-tight">{symbol}</h1>
              <span className="truncate text-sm text-muted">{instrument?.name}</span>
              <Tag>{instrument?.exchange ?? "NSE"}</Tag>
            </div>
            {/* The one loud element on the page: the live price. */}
            <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <LivePrice value={quote?.last} className="-mx-1.5 px-1.5 text-[2.35rem] leading-tight font-semibold tracking-[-0.02em]" />
              <Change abs={change.abs} pct={change.pct} className="text-[0.95rem] font-semibold" />
              {quote && !quote.simulated && !nseOpen() ? (
                <span className="text-xs text-faint" title="After 3:30 NSE sets each stock's closing price from the last part of the day, so it can differ from the final candle.">
                  Market closed, closing price
                </span>
              ) : null}
            </div>
          </div>
          <PillGroup label="Timeframe" size="sm" value={interval} onChange={setInterval_} options={TIMEFRAMES} />
        </div>

        <DayStrip quote={quote} range={range} />

        <div className="min-h-[18rem] flex-1 px-1.5 pb-1.5 max-lg:h-[50vh]">
          <PriceChart symbol={symbol} interval={interval} quote={quote} />
        </div>
      </Panel>

      <Panel
        title={
          <span className="flex items-center gap-2">
            Place order
            <span className="text-xs font-normal text-faint max-xl:hidden">
              press <Kbd>B</Kbd> or <Kbd>S</Kbd>
            </span>
          </span>
        }
        className="min-h-0 lg:col-start-[-2] lg:row-span-2 lg:row-start-1"
        bodyClassName="min-h-0 flex-1 overflow-y-auto p-[var(--panel-pad)] pt-2"
      >
        <OrderTicket
          symbol={symbol}
          quote={quote}
          portfolio={portfolio.data}
          side={side}
          onSideChange={setSide}
          focusSignal={focusTicket}
        />
      </Panel>

      <Panel
        className={cx("min-h-0", showWatchlist ? "lg:col-start-2" : "lg:col-start-1")}
        bodyClassName="min-h-0 flex-1 overflow-auto px-[var(--panel-pad)] pb-2"
        title={
          <PillGroup
            label="Trading activity"
            size="sm"
            value={tab}
            onChange={setTab}
            options={[
              { value: "positions", label: `Positions${positionCount ? ` ${positionCount}` : ""}` },
              { value: "open", label: `Open orders${open?.length ? ` ${open.length}` : ""}` },
              { value: "trades", label: "Trades" },
            ]}
          />
        }
      >
        {tab === "positions" ? (
          <PositionsTable positions={portfolio.data?.positions} onSelect={select} tableId="terminal-positions" />
        ) : tab === "open" ? (
          <OrdersTable
            orders={open}
            tableId="terminal-orders"
            emptyTitle="No open orders"
            emptyBody="Limit and stop orders wait here until the price reaches them."
          />
        ) : (
          <TradesTable trades={trades.data} />
        )}
      </Panel>
    </div>
  );
}

function Kbd({ children }: { children: ReactNode }) {
  return (
    <kbd className="mx-0.5 inline-grid h-5 min-w-5 place-items-center rounded-md layer-lift px-1 font-sans text-[0.7rem] font-semibold text-muted">
      {children}
    </kbd>
  );
}

/**
 * The day at a glance, pressed into the panel as a readout: open, high, low, previous close,
 * best bid and ask, and a bar showing where the price sits inside today's range.
 */
function DayStrip({ quote, range }: { quote: Quote | undefined; range: ReturnType<typeof dayRange> }) {
  const last = Number(quote?.last);
  const cells: [string, ReactNode][] = [
    ["Open", fmtPrice(range?.open)],
    ["Prev. close", fmtPrice(quote?.prev_close)],
    ["Bid", <span key="b" className="text-up">{fmtPrice(quote?.bid)}</span>],
    ["Ask", <span key="a" className="text-down">{fmtPrice(quote?.ask)}</span>],
  ];
  return (
    <div className="mx-[var(--panel-pad)] mt-3 mb-1 flex flex-wrap items-center gap-x-5 gap-y-2 rounded-2xl layer-well px-4 py-2 text-[0.8125rem]">
      {cells.map(([label, value]) => (
        <div key={label} className="flex items-baseline gap-1.5">
          <span className="text-faint">{label}</span>
          <span className="font-medium">{value}</span>
        </div>
      ))}
      {/* Day range: low on the left, high on the right, the knob is the price right now. */}
      <div className="flex min-w-56 flex-1 items-center gap-2.5" aria-label={`Day range ${fmtPrice(range?.low)} to ${fmtPrice(range?.high)}`}>
        <span className="text-faint">Range</span>
        <span className="font-medium">{fmtPrice(range?.low)}</span>
        <RangeBar low={range?.low} high={range?.high} last={last} className="flex-1" />
        <span className="font-medium">{fmtPrice(range?.high)}</span>
      </div>
    </div>
  );
}
