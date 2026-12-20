"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Api } from "@/lib/api";
import { fmtPrice, time } from "@/lib/format";
import { useTradingPoll } from "@/lib/hooks";
import { useStoredState } from "@/lib/prefs";
import { dayChange, useQuotes } from "@/lib/quotes";
import type { Side } from "@/lib/types";

import { Change, LivePrice } from "../market";
import { SymbolSearch, useInstruments } from "../symbol-search";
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

  const instrument = useInstruments().find((i) => i.symbol === symbol);
  const quote = useQuotes([symbol])[symbol];
  const change = dayChange(quote);

  const portfolio = useTradingPoll(Api.portfolio, 3000);
  const orders = useTradingPoll(() => Api.orders(undefined, 100), 3000);
  const trades = useTradingPoll(() => Api.executions(100), 5000);
  const open = orders.data?.filter(isWorking);
  const positionCount = portfolio.data?.positions.filter((p) => Number(p.quantity) !== 0).length ?? 0;

  return (
    <div
      className={cx(
        "grid gap-[var(--gap)]",
        showWatchlist ? "xl:grid-cols-[17rem_minmax(0,1fr)_21rem]" : "xl:grid-cols-[minmax(0,1fr)_21rem]",
        "lg:grid-cols-[minmax(0,1fr)_20rem]",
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
          className="max-xl:hidden xl:h-[calc(100vh-7.5rem)] xl:sticky xl:top-[5.25rem]"
          bodyClassName="min-h-0 flex-1"
        >
          <WatchlistPanel selected={symbol} onSelect={select} />
        </Panel>
      ) : null}

      <div className="flex min-w-0 flex-col gap-[var(--gap)]">
        {/* Below xl the watchlist and top-bar search are hidden; this keeps stock switching one tap away. */}
        <SymbolSearch className="xl:hidden" placeholder="Search stocks" onPick={(i) => select(i.symbol)} />
        <Panel bodyClassName="flex flex-col">
          <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3 px-[var(--panel-pad)] pt-[var(--panel-pad)]">
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                {!showWatchlist ? (
                  <Button size="sm" tone="ghost" className="max-xl:hidden" onClick={() => setShowWatchlist(true)}>
                    Watchlist
                  </Button>
                ) : null}
                <h1 className="text-lg font-bold tracking-tight">{symbol}</h1>
                <span className="truncate text-sm text-muted">{instrument?.name}</span>
                <Tag>{instrument?.exchange ?? "NSE"}</Tag>
                {quote?.simulated ? <Tag tone="paper">Simulated prices</Tag> : null}
              </div>
              {/* The one loud element on the page: the live price. */}
              <div className="mt-1 flex flex-wrap items-baseline gap-x-4 gap-y-1">
                <LivePrice value={quote?.last} className="-mx-1.5 px-1.5 text-[2.6rem] leading-tight font-bold tracking-tight" />
                <Change abs={change.abs} pct={change.pct} className="text-base font-semibold" />
                <span className="text-xs text-faint">
                  {quote ? `Prev. close ${fmtPrice(quote.prev_close)} · ${time(quote.timestamp)} IST` : ""}
                </span>
              </div>
            </div>
            <PillGroup label="Timeframe" size="sm" value={interval} onChange={setInterval_} options={TIMEFRAMES} />
          </div>
          <div className="h-[clamp(20rem,52vh,34rem)] px-2 pb-2">
            <PriceChart symbol={symbol} interval={interval} quote={quote} />
          </div>
        </Panel>

        <Panel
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

      <Panel
        title="Place order"
        actions={<span className="text-sm font-semibold text-muted">{symbol}</span>}
        className="lg:sticky lg:top-[5.25rem] lg:self-start"
      >
        <OrderTicket symbol={symbol} quote={quote} portfolio={portfolio.data} side={side} onSideChange={setSide} />
      </Panel>
    </div>
  );
}
