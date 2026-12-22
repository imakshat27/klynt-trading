"use client";

import { DataTable, useColumns, type Column } from "@/components/data-table";
import { Metric, Pnl } from "@/components/market";
import { cx, Empty, Panel, Tag } from "@/components/ui";
import { fmtDay, fmtPct, fmtPrice, fmtQty, money, num, plainPct, trend } from "@/lib/format";
import type { BacktestDetail, BacktestTrade, StrategyTemplate } from "@/lib/types";

import { RunOnPaper } from "../strategies/run-on-paper";
import { EquityChart } from "./equity-chart";

const tone = { up: "text-up", down: "text-down", flat: "text-muted" } as const;
const ratio = (v: number | null) => (v === null ? "—" : v.toFixed(2));

/** "Fast average 20 days, slow average 50 days" */
export function describeParams(t: StrategyTemplate | undefined, params: Record<string, number>) {
  if (!t) return "";
  const text = t.params
    .map((p) => `${p.label.replace(/^[A-Z](?=[a-z ])/, (c) => c.toLowerCase())} ${params[p.key]}${p.unit === "%" ? "%" : p.unit ? ` ${p.unit}` : ""}`)
    .join(", ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function BacktestResult({ run, template }: { run: BacktestDetail; template?: StrategyTemplate }) {
  const s = run.summary;
  const ahead = num(s.final) - num(s.benchmark_final);
  return (
    <div className="flex min-w-0 flex-col gap-[var(--gap)]">
      <Panel title={`${template?.name ?? run.strategy} on ${run.symbol}`} actions={
          <>
            <Tag tone="paper">Simulated</Tag>
            <RunOnPaper run={run} name={template?.name ?? run.strategy} />
          </>
        }>
        <p className="text-[0.8125rem] text-muted">
          {describeParams(template, run.params)}. {fmtDay(run.start_date)} to {fmtDay(run.end_date)}.
        </p>
        <p className="mt-4 max-w-[65ch] text-[1.0625rem] leading-relaxed">
          {money(run.capital)} would have become <b className="font-semibold">{money(s.final)}</b>. Buying {run.symbol} on the
          first day and holding it would have left you with {money(s.benchmark_final)}
          {ahead === 0 ? ", the same." : `, so the strategy did ${ahead > 0 ? "better" : "worse"} by ${money(Math.abs(ahead))}.`}
        </p>

        <div className="mt-6 grid grid-cols-2 gap-x-5 gap-y-6 md:grid-cols-4">
          <Metric
            label="Total return"
            sub={
              <span className="text-muted">
                {s.annual_return_pct === null ? "After charges" : `${fmtPct(s.annual_return_pct)} a year`}
              </span>
            }
          >
            <span className={tone[trend(s.return_pct)]}>{fmtPct(s.return_pct)}</span>
          </Metric>
          <Metric label="Buy and hold" sub={<span className="text-muted">Same money, one purchase</span>}>
            <span className={tone[trend(s.benchmark_return_pct)]}>{fmtPct(s.benchmark_return_pct)}</span>
          </Metric>
          <Metric label="Worst fall" sub={<span className="text-muted">Holding: {plainPct(Math.abs(s.benchmark_max_drawdown_pct))}</span>}>
            {plainPct(Math.abs(s.max_drawdown_pct))}
          </Metric>
          <Metric label="Charges paid" sub={<span className="text-muted">Brokerage and taxes</span>}>
            {money(s.total_costs)}
          </Metric>
          <Metric label="Finished trades" sub={<span className="text-muted">{s.open_trade ? "And one still held" : "None still held"}</span>}>
            {fmtQty(s.trades)}
          </Metric>
          <Metric label="Win rate" sub={<span className="text-muted">Trades that made money</span>}>
            {plainPct(s.win_rate_pct)}
          </Metric>
          <Metric label="Profit factor" sub={<span className="text-muted">Won ÷ lost, above 1 is a gain</span>}>
            {ratio(s.profit_factor)}
          </Metric>
          <Metric label="Sharpe ratio" sub={<span className="text-muted">Return for the bumpiness</span>}>
            {ratio(s.sharpe)}
          </Metric>
        </div>
      </Panel>

      <Panel title="Value over time">
        <EquityChart curve={run.curve} />
        <p className="mt-3 text-[0.8125rem] text-muted">
          The strategy held {run.symbol} on {plainPct(s.time_invested_pct)} of days and sat in cash for the rest.
        </p>
      </Panel>

      <Caveats run={run} />
      <Trades key={run.id} trades={run.trades} />
    </div>
  );
}

function Caveats({ run }: { run: BacktestDetail }) {
  return (
    <Panel title="Before you trust this">
      <ul className="flex max-w-[75ch] list-disc flex-col gap-2 pl-4 text-sm leading-relaxed marker:text-faint">
        {run.warnings.map((w) => (
          <li key={w}>{w}</li>
        ))}
        {run.adjustments.map((a) => (
          <li key={a.date}>
            Klynt read the price jump on {fmtDay(a.date)} as a {a.ratio} split or bonus issue and scaled the earlier prices
            to match. NSE&apos;s files don&apos;t say so directly, so check it if it looks wrong.
          </li>
        ))}
        <li className="text-muted">
          Dividends aren&apos;t counted, so both results are slightly low. Income tax isn&apos;t either.
        </li>
        <li className="text-muted">
          You picked this stock knowing how it turned out. Try the same settings on several others before believing them.
        </li>
      </ul>
    </Panel>
  );
}

const COLUMNS: Column<BacktestTrade>[] = [
  { key: "bought", header: "Bought", essential: true, cell: (t) => fmtDay(t.entry_date) },
  { key: "buy", header: "Buy price", essential: true, align: "right", cell: (t) => fmtPrice(t.entry_price) },
  { key: "sold", header: "Sold", essential: true, cell: (t) => (t.exit_date ? fmtDay(t.exit_date) : <Tag tone="accent">Still held</Tag>) },
  { key: "sell", header: "Sell price", essential: true, align: "right", cell: (t) => fmtPrice(t.exit_price) },
  { key: "qty", header: "Quantity", align: "right", cell: (t) => fmtQty(t.quantity) },
  { key: "days", header: "Days held", align: "right", cell: (t) => fmtQty(t.days) },
  { key: "costs", header: "Charges", align: "right", cell: (t) => money(t.costs) },
  { key: "pnl", header: "Profit or loss", essential: true, align: "right", cell: (t) => <Pnl value={t.pnl} /> },
  {
    key: "pct",
    header: "Return",
    essential: true,
    align: "right",
    cell: (t) => <span className={cx("tabular-nums", tone[trend(t.return_pct)])}>{fmtPct(t.return_pct)}</span>,
  },
];

function Trades({ trades }: { trades: BacktestTrade[] }) {
  const { shown, menu } = useColumns("backtest-trades", COLUMNS);
  return (
    <Panel title="Every trade" actions={menu}>
      <DataTable
        columns={shown}
        rows={[...trades].reverse()}
        rowKey={(t) => t.entry_date}
        empty={<Empty title="No trades">The strategy never bought in this period.</Empty>}
      />
    </Panel>
  );
}
