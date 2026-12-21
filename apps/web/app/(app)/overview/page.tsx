"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";

import { Change, LivePrice, Pnl, RangeBar, SideTag, StatusTag } from "@/components/market";
import { useInstruments } from "@/components/symbol-search";
import { Sparkline, useWatchlist } from "@/components/terminal/watchlist";
import { Button, cx, Empty, Panel, Tag } from "@/components/ui";
import { Api } from "@/lib/api";
import { fmtPrice, fmtQty, money, num, time } from "@/lib/format";
import { useTradingPoll } from "@/lib/hooks";
import { dayRange, useIntraday } from "@/lib/intraday";
import { dayChange, useQuotes } from "@/lib/quotes";
import { useSession } from "@/lib/session";
import type { Quote } from "@/lib/types";

/**
 * Overview: the whole account on one screen. The account readout runs across the top, the
 * markets you follow fill the left, and what you hold and did today sit on the right.
 * Everything links into the Terminal, where the trading happens.
 */
export default function OverviewPage() {
  const router = useRouter();
  const { data: p } = useTradingPoll(Api.portfolio, 3000);
  const { data: orders } = useTradingPoll(() => Api.orders(undefined, 8), 3000);
  const { list } = useWatchlist();
  const symbols = list?.symbols ?? [];
  const quotes = useQuotes(symbols);
  const names = new Map(useInstruments().map((i) => [i.symbol, i.name]));
  // Round before choosing a sign, so a tiny loss shows "0.00%" rather than "−0.00%".
  const dayPct = Math.round((p && num(p.opening_equity) ? (num(p.day_pnl) / num(p.opening_equity)) * 100 : 0) * 100) / 100 || 0;
  const positions = p?.positions.filter((x) => num(x.quantity) !== 0) ?? [];

  return (
    <div className="grid gap-[var(--gap)] lg:grid-cols-[minmax(0,1.7fr)_minmax(20rem,1fr)]">
      {/* Account readout */}
      <section className="flex flex-wrap items-center gap-x-8 gap-y-5 rounded-panel layer-deck p-[var(--panel-pad)] lg:col-span-2">
        <div>
          <div className="flex items-center gap-2 text-[0.8125rem] text-muted">
            Account value
            {p?.mode === "paper" ? <Tag tone="paper">Paper money</Tag> : null}
          </div>
          <p className="mt-1 text-[2.1rem] leading-none font-semibold tracking-[-0.02em]">{money(p?.equity)}</p>
          <p className="mt-2 text-sm font-semibold">
            <Pnl value={p?.day_pnl} />{" "}
            <span className={cx("font-medium", dayPct > 0 ? "text-up" : dayPct < 0 ? "text-down" : "text-muted")}>
              ({dayPct > 0 ? "+" : dayPct < 0 ? "−" : ""}
              {Math.abs(dayPct).toFixed(2)}%)
            </span>{" "}
            <span className="font-normal text-muted">today</span>
          </p>
        </div>

        <dl className="grid w-full grid-cols-2 gap-x-6 gap-y-3 rounded-2xl layer-well px-5 py-4 sm:grid-cols-4 lg:w-auto lg:flex-1">
          <Figure label="Available cash">{money(p?.available_funds)}</Figure>
          <Figure label="In positions">{money(p?.positions_value)}</Figure>
          <Figure label="Unrealised">
            <Pnl value={p?.unrealized_pnl} />
          </Figure>
          <Figure label="Realised">
            <Pnl value={p?.realized_pnl} />
          </Figure>
        </dl>

        <div className="flex flex-col items-end gap-3 max-lg:w-full max-lg:flex-row max-lg:items-center max-lg:justify-between">
          <SystemLine />
          <Button tone="primary" onClick={() => router.push("/terminal")}>
            Open terminal
          </Button>
        </div>
      </section>

      {/* Markets you follow */}
      <Panel
        title="Your watchlist"
        actions={<HeaderLink href="/terminal">Edit in terminal</HeaderLink>}
        bodyClassName="px-2 pb-2"
        className="lg:row-span-2"
      >
        {list === null ? (
          <div className="mx-2 h-64 animate-pulse rounded-2xl bg-accent-soft" />
        ) : symbols.length ? (
          <table className="w-full text-[length:var(--text-row)]">
            <thead>
              <tr className="text-left text-xs text-faint">
                <th className="px-[var(--cell-x)] pb-2 font-medium">Stock</th>
                <th className="px-[var(--cell-x)] pb-2 font-medium max-md:hidden">Today</th>
                <th className="px-[var(--cell-x)] pb-2 text-right font-medium">Last</th>
                <th className="px-[var(--cell-x)] pb-2 text-right font-medium max-sm:hidden">Change</th>
                <th className="px-[var(--cell-x)] pb-2 font-medium max-xl:hidden">Day range</th>
              </tr>
            </thead>
            <tbody>
              {symbols.map((s) => (
                <MarketRow key={s} symbol={s} name={names.get(s)} quote={quotes[s]} onOpen={() => router.push(`/terminal?s=${s}`)} />
              ))}
            </tbody>
          </table>
        ) : (
          <Empty title="Your watchlist is empty">Add stocks from the Terminal to follow them here.</Empty>
        )}
      </Panel>

      {/* What you hold */}
      <Panel
        title={`Positions${positions.length ? ` ${positions.length}` : ""}`}
        actions={<HeaderLink href="/portfolio">Portfolio</HeaderLink>}
        bodyClassName="px-2 pb-2"
      >
        {p === undefined ? (
          <div className="mx-2 h-28 animate-pulse rounded-2xl bg-accent-soft" />
        ) : positions.length ? (
          <ul>
            {positions.slice(0, 6).map((x) => (
              <li key={x.symbol}>
                <Link
                  href={`/terminal?s=${x.symbol}`}
                  className="flex items-center justify-between gap-3 rounded-2xl px-[var(--cell-x)] py-[var(--row-y)] text-[length:var(--text-row)] hover:bg-accent-soft"
                >
                  <span className="min-w-0">
                    <span className="font-semibold">{x.symbol}</span>
                    <span className="ml-2 text-xs text-muted">
                      {fmtQty(x.quantity)} @ {fmtPrice(x.average_price)}
                    </span>
                  </span>
                  <Pnl value={x.unrealized_pnl} className="font-semibold" />
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <Empty title="Nothing held yet">Pick a stock in the Terminal and press B to buy.</Empty>
        )}
      </Panel>

      {/* What you did */}
      <Panel title="Recent orders" actions={<HeaderLink href="/orders">All orders</HeaderLink>} bodyClassName="px-2 pb-2">
        {orders === undefined ? (
          <div className="mx-2 h-28 animate-pulse rounded-2xl bg-accent-soft" />
        ) : orders.length ? (
          <ul>
            {orders.map((o) => (
              <li
                key={o.id}
                className="flex items-center gap-3 rounded-2xl px-[var(--cell-x)] py-[calc(var(--row-y)-0.15rem)] text-[length:var(--text-row)]"
              >
                <span className="w-12 shrink-0 text-xs text-faint">{time(o.created_at).slice(0, 5)}</span>
                <SideTag side={o.side} />
                <span className="min-w-0 flex-1 truncate">
                  <span className="font-semibold">{o.symbol}</span>
                  <span className="ml-1.5 text-muted">× {fmtQty(o.quantity)}</span>
                </span>
                <StatusTag status={o.status} />
              </li>
            ))}
          </ul>
        ) : (
          <Empty title="No orders yet" />
        )}
      </Panel>
    </div>
  );
}

function MarketRow({ symbol, name, quote, onOpen }: { symbol: string; name?: string; quote?: Quote; onOpen: () => void }) {
  const ch = dayChange(quote);
  const range = dayRange(useIntraday(symbol), quote?.last);
  return (
    <tr
      onClick={onOpen}
      className="cursor-pointer [&>td]:px-[var(--cell-x)] [&>td]:py-[var(--row-y)] [&>td:first-child]:rounded-l-2xl [&>td:last-child]:rounded-r-2xl hover:[&>td]:bg-accent-soft"
    >
      <td>
        {/* A real link too, so keyboard and screen-reader users can open the stock. */}
        <Link href={`/terminal?s=${symbol}`} className="font-semibold" onClick={(e) => e.stopPropagation()}>
          {symbol}
        </Link>
        <div className="max-w-48 truncate text-xs text-faint">{name}</div>
      </td>
      <td className="max-md:hidden">
        <Sparkline symbol={symbol} last={quote?.last} trend={ch.abs} width={112} />
      </td>
      <td className="text-right font-medium">
        <LivePrice value={quote?.last} />
        {/* On phones the change column is dropped; its percentage moves under the price. */}
        <Change abs={ch.abs} pct={ch.pct} showAbs={false} className="block text-xs sm:hidden" />
      </td>
      <td className="text-right max-sm:hidden">
        <Change abs={ch.abs} pct={ch.pct} className="text-[0.8125rem]" />
      </td>
      <td className="max-xl:hidden">
        <div className="flex items-center gap-2 text-xs text-faint">
          <span className="w-16 text-right">{fmtPrice(range?.low)}</span>
          <RangeBar low={range?.low} high={range?.high} last={Number(quote?.last)} className="w-24" />
          <span className="w-16">{fmtPrice(range?.high)}</span>
        </div>
      </td>
    </tr>
  );
}

function Figure({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-faint">{label}</dt>
      <dd className="mt-0.5 truncate text-[1.05rem] font-semibold">{children}</dd>
    </div>
  );
}

function HeaderLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link href={href} className="rounded-full px-3 py-1.5 text-[0.8125rem] font-semibold text-muted hover:bg-accent-soft hover:text-text">
      {children}
    </Link>
  );
}

/**
 * System health in one line. When everything is fine it says so and gets out of the way;
 * when something isn't, it names the part that isn't and links to where you can act.
 */
function SystemLine() {
  const { health } = useSession();
  if (!health) return <span className="px-3 text-[0.8125rem] text-faint">Checking systems…</span>;
  const problems = [
    !health.broker.connected && "Broker disconnected",
    health.market_feed.problem ?? (!health.market_feed.fresh && "Prices are stale"),
    health.risk_engine.emergency_stop && "Emergency stop on",
    !health.risk_engine.operational && "Risk engine down",
    health.market_loop !== "running" && "Order matching stopped",
  ].filter((x): x is string => Boolean(x));
  const feed = health.market_feed;
  const prices = feed.simulated
    ? "simulated"
    : `live from FYERS${feed.poll_seconds ? `, updated every ${Math.round(feed.poll_seconds)} s` : ""}`;
  const detail = `Broker: ${health.broker.broker}, ${health.broker.connected ? "connected" : "disconnected"}. Prices: ${prices}, ${
    feed.fresh ? "fresh" : "stale"
  }. Order matching: ${health.market_loop}.`;
  return (
    <Link
      href={!problems.length ? "/activity" : health.broker.broker === "fyers" ? "/brokers" : "/risk"}
      title={detail}
      className="flex items-center gap-2 rounded-full px-3 py-1.5 text-[0.8125rem] font-medium hover:bg-accent-soft"
    >
      <span aria-hidden className={cx("size-2 rounded-full", problems.length ? "bg-danger" : "bg-up")} />
      {problems.length ? <span className="text-danger">{problems.join(", ")}</span> : <span className="text-muted">All systems normal</span>}
    </Link>
  );
}
