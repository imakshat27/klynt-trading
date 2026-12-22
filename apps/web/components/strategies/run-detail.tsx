"use client";

import { useMemo, useState } from "react";

import { EquityChart } from "@/components/backtest/equity-chart";
import { describeParams } from "@/components/backtest/result";
import { DataTable, type Column } from "@/components/data-table";
import { Metric, Pnl } from "@/components/market";
import { Button, ConfirmDialog, cx, Empty, Panel, Tag } from "@/components/ui";
import { fmtDay, fmtPct, fmtPrice, fmtQty, money, num, plainPct } from "@/lib/format";
import type { OrderSuggestion, StrategyRun, StrategyRunDay, StrategyRunDetail, StrategyRunEvent, StrategyTemplate } from "@/lib/types";

import { LivePanel } from "./live-panel";

export const STATUS = {
  running: { label: "Running", tone: "up" },
  paused: { label: "Paused", tone: "paper" },
  stopping: { label: "Ending", tone: "paper" },
  stopped: { label: "Ended", tone: "neutral" },
} as const;

export const returnPct = (r: StrategyRun) => (num(r.equity) / num(r.capital) - 1) * 100;

const shares = (n: number | null) => `${fmtQty(n)} ${n === 1 ? "share" : "shares"}`;

/** What it holds and what happens next, in a sentence or two. */
function situation(r: StrategyRun): string {
  const holds = r.position
    ? `Holding ${shares(r.position.quantity)} of ${r.symbol}, bought at ${money(r.position.entry_price)}.`
    : `Holding no shares, only ${money(r.cash)} of pretend cash.`;
  if (r.status === "stopped") return `Finished with ${money(r.equity)}.`;
  if (r.status === "stopping")
    return r.position
      ? `${holds} It sells at the next open and then ends.`
      : "It ends once the last day's prices arrive from NSE.";
  if (r.status === "paused") return `${holds} It won't trade until you resume it.`;
  const next = { BUY: `It buys at the next open.`, SELL: "It sells at the next open.", HOLD: r.position ? "It is waiting for a signal to sell." : "It is waiting for a signal to buy." };
  return `${holds} ${next[r.next_order]}`;
}

export function RunDetail({
  run,
  template,
  suggestions,
  busy,
  onAction,
  onBudget,
}: {
  run: StrategyRunDetail;
  template?: StrategyTemplate;
  suggestions: OrderSuggestion[];
  busy: boolean;
  onBudget: (budget: string | null) => Promise<void>;
  onAction: (action: "pause" | "resume" | "stop" | "delete") => Promise<void>;
}) {
  const [confirm, setConfirm] = useState<"stop" | "delete" | null>(null);
  const name = template?.name ?? run.strategy;
  const status = STATUS[run.status];
  const curve = useMemo(
    () => run.days.map((d): [string, number, number, number] => [d.trading_date, num(d.equity), num(d.benchmark), d.drawdown_pct]),
    [run.days],
  );
  const sales = run.events.filter((e) => e.kind === "SOLD");
  const charges = run.events.reduce((sum, e) => sum + (num(e.charges) || 0), 0);
  const quiet = (new Date(run.last_day).getTime() - new Date(run.last_price_day).getTime()) / 86_400_000;

  return (
    <div className="flex min-w-0 flex-col gap-[var(--gap)]">
      <Panel
        title={
          <span className="flex flex-wrap items-center gap-2">
            {name} on {run.symbol} <Tag tone={status.tone}>{status.label}</Tag>
          </span>
        }
        actions={
          <>
            {run.status === "running" ? (
              <Button size="sm" busy={busy} onClick={() => onAction("pause")}>
                Pause
              </Button>
            ) : null}
            {run.status === "paused" ? (
              <Button size="sm" tone="primary" busy={busy} onClick={() => onAction("resume")}>
                Resume
              </Button>
            ) : null}
            {run.status === "running" || run.status === "paused" ? (
              <Button size="sm" tone="ghost" disabled={busy} onClick={() => setConfirm("stop")}>
                End
              </Button>
            ) : null}
            {run.status === "stopped" ? (
              <Button size="sm" tone="ghost" disabled={busy} onClick={() => setConfirm("delete")}>
                Delete
              </Button>
            ) : null}
          </>
        }
      >
        <p className="text-[0.8125rem] text-muted">{describeParams(template, run.params)}.</p>
        <p className="mt-4 max-w-[65ch] text-[1.0625rem] leading-relaxed">{situation(run)}</p>
        {run.problem ? <p className="mt-2 max-w-[65ch] text-sm text-paper">{run.problem}</p> : null}
        {quiet > 7 && run.status !== "stopped" ? (
          <p className="mt-2 max-w-[65ch] text-sm text-paper">
            {run.symbol} hasn&apos;t traded since {fmtDay(run.last_price_day)}. It may be suspended, or its ticker may have changed.
          </p>
        ) : null}

        <div className="mt-6 grid grid-cols-2 gap-x-5 gap-y-6 md:grid-cols-4">
          <Metric label="Worth now" sub={<span className="text-muted">Started with {money(run.capital)}</span>}>
            {money(run.equity)}
          </Metric>
          <Metric label="Return" sub={<span className="text-muted">{fmtPct(returnPct(run))}</span>}>
            <Pnl value={num(run.equity) - num(run.capital)} />
          </Metric>
          <Metric
            label="Buy and hold"
            sub={<span className="text-muted">{fmtPct((num(run.benchmark) / num(run.capital) - 1) * 100)}</span>}
          >
            {money(run.benchmark)}
          </Metric>
          <Metric
            label="Finished trades"
            sub={
              <span className="text-muted">
                {sales.length ? `${plainPct((sales.filter((e) => num(e.pnl) > 0).length / sales.length) * 100)} made money. ` : ""}
                {money(charges)} in charges
              </span>
            }
          >
            {fmtQty(sales.length)}
          </Metric>
        </div>
      </Panel>

      <LivePanel run={run} suggestions={suggestions} busy={busy} onBudget={onBudget} />

      <Panel title="Value over time">
        {curve.length ? (
          <EquityChart curve={curve} />
        ) : (
          <Empty title={`Starts on ${fmtDay(run.begins)}`}>
            The first result appears that evening, once NSE publishes the day&apos;s prices (after about 6:30 pm). If the market is
            closed that day, it&apos;s the next one it opens.
          </Empty>
        )}
      </Panel>

      <Panel title="What happened">
        <DataTable columns={EVENT_COLUMNS} rows={run.events} rowKey={(e) => String(e.id)} empty={<Empty title="Nothing yet" />} />
      </Panel>

      {run.days.length ? <Decisions days={run.days} /> : null}

      <ConfirmDialog
        open={confirm !== null}
        title={confirm === "delete" ? "Delete this strategy's history?" : `End ${name} on ${run.symbol}?`}
        confirmLabel={confirm === "delete" ? "Delete" : "End strategy"}
        tone="danger"
        busy={busy}
        onCancel={() => setConfirm(null)}
        onConfirm={async () => {
          await onAction(confirm!);
          setConfirm(null);
        }}
      >
        {confirm === "delete"
          ? "Its results, trades and decisions are removed. This can't be undone."
          : `${run.live_shares ? `The ${fmtQty(run.live_shares)} real shares you bought through it are not sold: do that yourself from the Terminal. ` : ""}Any pretend shares it holds are sold at the next open, and it can't be started again. Its history stays. To stop trading for a while instead, pause it.`}
      </ConfirmDialog>
    </div>
  );
}

/* ------------------------------------------------------------------ Events */

function describeEvent(e: StrategyRunEvent): string {
  const deal = `${shares(e.quantity)} at ${money(e.price)}`;
  switch (e.kind) {
    case "STARTED":
      return "Started. It may trade from this day";
    case "PAUSED":
      return e.detail ? `Paused from this day: ${e.detail.toLowerCase()}` : "Paused from this day";
    case "RESUMED":
      return "Resumed from this day";
    case "STOPPING":
      return "Ending. Shares still held are sold at the open";
    case "STOPPED":
      return "Ended";
    case "BOUGHT":
      return `Bought ${deal}`;
    case "SOLD":
      return `Sold ${deal}`;
    case "WAITING":
      return "Couldn't trade: the stock was locked at its circuit limit all day. Trying again next day";
    case "TOO_EXPENSIVE":
      return `Couldn't buy: one share cost ${money(e.price)}, more than its cash`;
    case "SKIPPED":
      return `Wanted to ${e.detail === "BUY" ? "buy" : "sell"}, but it was paused`;
    case "SPLIT":
      return `${e.detail} split or bonus issue. It now holds ${shares(e.quantity)}`;
    case "LIVE_ON":
      return `Real order suggestions turned on, up to ${money(e.price)} each`;
    case "LIVE_OFF":
      return "Real order suggestions turned off";
    case "GAP":
      return `Opened ${e.detail} from the last close. Check for a bonus issue or demerger, which Klynt couldn't recognise`;
    default:
      return e.kind;
  }
}

const EVENT_COLUMNS: Column<StrategyRunEvent>[] = [
  { key: "day", header: "Day", cell: (e) => fmtDay(e.trading_date) },
  { key: "what", header: "Event", cell: (e) => <span className="block min-w-[12rem] whitespace-normal">{describeEvent(e)}</span> },
  { key: "charges", header: "Charges", align: "right", cell: (e) => (e.charges === null ? "" : money(e.charges)) },
  { key: "pnl", header: "Profit or loss", align: "right", cell: (e) => (e.pnl === null ? "" : <Pnl value={e.pnl} />) },
];

/* ------------------------------------------------------------------ Daily decisions */

const DAY_COLUMNS: Column<StrategyRunDay>[] = [
  { key: "day", header: "Day", cell: (d) => fmtDay(d.trading_date) },
  { key: "close", header: "Close", align: "right", cell: (d) => fmtPrice(d.close) },
  {
    key: "signal",
    header: "Answer",
    cell: (d) => (
      <span className={cx("font-semibold", { BUY: "text-up", SELL: "text-down", HOLD: "text-muted" }[d.signal])}>
        {{ BUY: "Buy", SELL: "Sell", HOLD: "Do nothing" }[d.signal]}
        {d.active ? "" : " (paused)"}
      </span>
    ),
  },
  { key: "why", header: "Based on", cell: (d) => <span className="block min-w-[12rem] whitespace-normal text-muted">{d.note || "Still warming up"}</span> },
  { key: "value", header: "Worth", align: "right", cell: (d) => money(d.equity) },
];

function Decisions({ days }: { days: StrategyRunDay[] }) {
  const [all, setAll] = useState(false);
  const newest = [...days].reverse();
  return (
    <Panel
      title="Every decision"
      actions={
        days.length > 10 ? (
          <Button size="sm" tone="ghost" onClick={() => setAll(!all)}>
            {all ? "Show the last 10" : `Show all ${fmtQty(days.length)}`}
          </Button>
        ) : null
      }
    >
      <DataTable columns={DAY_COLUMNS} rows={all ? newest : newest.slice(0, 10)} rowKey={(d) => d.trading_date} empty={null} />
    </Panel>
  );
}
