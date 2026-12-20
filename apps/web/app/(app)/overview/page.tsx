"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";

import { PageHeader } from "@/components/app-shell";
import { Change, LivePrice, Metric, Pnl, SideTag, StatusTag } from "@/components/market";
import { useWatchlist } from "@/components/terminal/watchlist";
import { Button, cx, Empty, Panel, Tag } from "@/components/ui";
import { Api } from "@/lib/api";
import { fmtQty, money, num, time } from "@/lib/format";
import { useTradingPoll } from "@/lib/hooks";
import { dayChange, useQuotes } from "@/lib/quotes";
import { useSession } from "@/lib/session";

function greeting() {
  const h = Number(new Intl.DateTimeFormat("en-IN", { hour: "numeric", hour12: false, timeZone: "Asia/Kolkata" }).format(new Date()));
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export default function OverviewPage() {
  const router = useRouter();
  const { me, health } = useSession();
  const { data: p } = useTradingPoll(Api.portfolio, 3000);
  const { data: orders } = useTradingPoll(() => Api.orders(undefined, 8), 3000);
  const { list } = useWatchlist();
  const symbols = list?.symbols ?? [];
  const quotes = useQuotes(symbols);
  const movers = symbols
    .map((s) => ({ s, q: quotes[s], ch: dayChange(quotes[s]) }))
    .filter((m) => m.q)
    .sort((a, b) => Math.abs(b.ch.pct) - Math.abs(a.ch.pct));
  const dayPct = p && num(p.opening_equity) ? (num(p.day_pnl) / num(p.opening_equity)) * 100 : 0;
  const positions = p?.positions.filter((x) => num(x.quantity) !== 0) ?? [];

  return (
    <>
      <PageHeader title={`${greeting()}, ${me.email.split("@")[0]}`}>
        <Button tone="primary" onClick={() => router.push("/terminal")}>
          Open terminal
        </Button>
      </PageHeader>

      <div className="grid gap-[var(--gap)] lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <Panel>
          <div className="flex flex-wrap items-end justify-between gap-6">
            <div>
              <p className="text-sm text-muted">Account value</p>
              <p className="mt-1 text-[2.6rem] leading-tight font-bold tracking-tight">{money(p?.equity)}</p>
              <p className="mt-1 text-base font-semibold">
                <Pnl value={p?.day_pnl} /> <span className={cx("text-sm", dayPct >= 0 ? "text-up" : "text-down")}>({dayPct.toFixed(2)}%)</span>{" "}
                <span className="text-sm font-normal text-muted">today</span>
              </p>
            </div>
            {p?.mode === "paper" ? <Tag tone="paper">Paper money</Tag> : null}
          </div>
          <div className="mt-6 grid grid-cols-2 gap-6 border-t border-line-soft pt-5 md:grid-cols-4">
            <Metric label="Available cash">{money(p?.available_funds)}</Metric>
            <Metric label="In positions">{money(p?.positions_value)}</Metric>
            <Metric label="Unrealised">
              <Pnl value={p?.unrealized_pnl} />
            </Metric>
            <Metric label="Realised">
              <Pnl value={p?.realized_pnl} />
            </Metric>
          </div>
        </Panel>

        <Panel title="System">
          <ul className="flex flex-col gap-3 text-sm">
            <Status ok={health?.broker.connected} label="Broker" detail={health ? `${health.broker.broker === "paper" ? "Paper broker" : health.broker.broker}, ${health.broker.connected ? "connected" : "disconnected"}` : "Checking"} />
            <Status ok={health?.market_feed.fresh} label="Prices" detail={health ? `${health.market_feed.simulated ? "Simulated feed" : "Live feed"}, ${health.market_feed.fresh ? "up to date" : "stale"}` : "Checking"} />
            <Status ok={health?.risk_engine.operational && !health.risk_engine.emergency_stop} warn={health?.risk_engine.emergency_stop} label="Risk engine" detail={health ? (health.risk_engine.emergency_stop ? "Emergency stop on" : "Checking every order") : "Checking"} />
            <Status ok={health?.market_loop === "running"} label="Order matching" detail={health?.market_loop === "running" ? "Running" : (health?.market_loop ?? "Checking")} />
          </ul>
        </Panel>

        <Panel
          title="Watchlist movers"
          actions={
            <Link href="/terminal" className="rounded-full px-3 py-1.5 text-sm font-semibold text-muted hover:text-text">
              Edit
            </Link>
          }
          bodyClassName="px-2 pb-2"
        >
          {movers.length ? (
            <ul>
              {movers.slice(0, 6).map(({ s, q, ch }) => (
                <li key={s}>
                  <Link
                    href={`/terminal?s=${s}`}
                    className="flex items-center justify-between rounded-full px-[var(--cell-x)] py-[var(--row-y)] text-[length:var(--text-row)] hover:bg-sunken"
                  >
                    <span className="font-semibold">{s}</span>
                    <span className="flex items-baseline gap-4">
                      <Change abs={ch.abs} pct={ch.pct} showAbs={false} className="text-xs" />
                      <LivePrice value={q?.last} className="min-w-20 text-right" />
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <div className="h-40 animate-pulse rounded-xl bg-sunken/60" />
          )}
        </Panel>

        <Panel
          title="Positions"
          actions={
            <Link href="/portfolio" className="rounded-full px-3 py-1.5 text-sm font-semibold text-muted hover:text-text">
              All
            </Link>
          }
          bodyClassName="px-2 pb-2"
        >
          {p === undefined ? (
            <div className="h-40 animate-pulse rounded-xl bg-sunken/60" />
          ) : positions.length ? (
            <ul>
              {positions.slice(0, 6).map((x) => (
                <li key={x.symbol}>
                  <Link
                    href={`/terminal?s=${x.symbol}`}
                    className="flex items-center justify-between rounded-full px-[var(--cell-x)] py-[var(--row-y)] text-[length:var(--text-row)] hover:bg-sunken"
                  >
                    <span>
                      <span className="font-semibold">{x.symbol}</span>
                      <span className="ml-2 text-xs text-muted">{fmtQty(x.quantity)} shares</span>
                    </span>
                    <Pnl value={x.unrealized_pnl} />
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <Empty title="No positions yet">Pick a stock in the Terminal and place your first paper trade.</Empty>
          )}
        </Panel>

        <Panel
          title="Recent orders"
          actions={
            <Link href="/orders" className="rounded-full px-3 py-1.5 text-sm font-semibold text-muted hover:text-text">
              All
            </Link>
          }
          className="lg:col-span-2"
          bodyClassName="px-2 pb-2"
        >
          {orders === undefined ? (
            <div className="h-32 animate-pulse rounded-xl bg-sunken/60" />
          ) : orders.length ? (
            <ul>
              {orders.map((o) => (
                <li
                  key={o.id}
                  className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-full px-[var(--cell-x)] py-[var(--row-y)] text-[length:var(--text-row)]"
                >
                  <span className="w-16 text-muted">{time(o.created_at)}</span>
                  <SideTag side={o.side} />
                  <span className="font-semibold">{o.symbol}</span>
                  <span className="text-muted">{fmtQty(o.quantity)} shares</span>
                  <span className="ml-auto">
                    <StatusTag status={o.status} />
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <Empty title="No orders yet" />
          )}
        </Panel>
      </div>
    </>
  );
}

function Status({ ok, warn, label, detail }: { ok: boolean | undefined; warn?: boolean; label: string; detail: string }) {
  return (
    <li className="flex items-center justify-between gap-4">
      <span className="flex items-center gap-2.5">
        <span
          aria-hidden
          className={cx("size-2 rounded-full", ok === undefined ? "bg-faint" : warn ? "bg-danger" : ok ? "bg-up" : "bg-paper")}
        />
        <span className="font-medium">{label}</span>
      </span>
      <span className="text-right text-muted">{detail}</span>
    </li>
  );
}
