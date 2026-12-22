"use client";

import { useState, type FormEvent } from "react";

import { PageHeader } from "@/components/app-shell";
import { Metric } from "@/components/market";
import { Button, Empty, Input, Panel, PillGroup, useToast } from "@/components/ui";
import { Api, ApiError } from "@/lib/api";
import { fmtPrice, fmtQty } from "@/lib/format";
import { usePoll } from "@/lib/hooks";
import type { DailyBar, PriceHistory } from "@/lib/types";

const day = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" });
const fmtDay = (iso: string | null | undefined) => (iso ? day.format(new Date(`${iso}T00:00:00`)) : "—");

export default function PriceHistoryPage() {
  // Poll fast while an import runs so the progress bar moves; slowly otherwise.
  const [fast, setFast] = useState(false);
  const history = usePoll(
    async () => {
      const h = await Api.priceHistory();
      setFast(h.job.running);
      return h;
    },
    fast ? 2_000 : 30_000,
    [fast],
  );

  return (
    <>
      <PageHeader title="Price history" />
      <div className="grid gap-[var(--gap)] xl:grid-cols-[26rem_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-[var(--gap)]">
          <Coverage h={history.data} onChange={history.refresh} />
          <About />
        </div>
        <Lookup hasData={!!history.data?.last_date} />
      </div>
    </>
  );
}

/* ------------------------------------------------------------------ Coverage and import */

function Coverage({ h, onChange }: { h?: PriceHistory; onChange: () => void }) {
  const toast = useToast();
  const [years, setYears] = useState(3);
  const [busy, setBusy] = useState(false);
  const job = h?.job;
  const progress = job && job.total ? Math.round((job.done / job.total) * 100) : 0;

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    try {
      await fn();
      onChange();
    } catch (e) {
      toast({ tone: "danger", title: "Couldn't start the download", body: e instanceof ApiError ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title="Stored prices">
      <div className="grid grid-cols-2 gap-5">
        <Metric label="From">{fmtDay(h?.first_date)}</Metric>
        <Metric label="To">{fmtDay(h?.last_date)}</Metric>
        <Metric label="Trading days">{h ? fmtQty(h.trading_days) : "—"}</Metric>
        <Metric label="Stocks">{h ? fmtQty(h.stocks) : "—"}</Metric>
      </div>

      {job?.running ? (
        <div className="mt-6 flex flex-col gap-2">
          <div className="flex items-baseline justify-between text-[0.8125rem]">
            <span>
              Downloading {fmtDay(job.current)} · {fmtQty(job.done)} of {fmtQty(job.total)} days
            </span>
            <span className="tabular-nums text-muted">{progress}%</span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-line-soft" role="progressbar" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100}>
            <div className="h-full rounded-full bg-accent transition-[width] duration-500" style={{ width: `${progress}%` }} />
          </div>
          <p className="text-[0.8125rem] text-muted">
            One file a second, about {Math.max(1, Math.ceil((job.total - job.done) / 50))} min left. You can leave this page.
          </p>
          <Button tone="ghost" size="sm" className="self-start" disabled={busy} onClick={() => act(Api.stopHistoryImport)}>
            Stop
          </Button>
        </div>
      ) : (
        <div className="mt-6 flex flex-col gap-3">
          <PillGroup
            label="How far back"
            options={[1, 3, 5, 10].map((y) => ({ value: y, label: `${y} ${y === 1 ? "year" : "years"}` }))}
            value={years}
            onChange={setYears}
          />
          <Button tone="primary" busy={busy} disabled={busy || !h} onClick={() => act(() => Api.importHistory(years))}>
            Download {years} {years === 1 ? "year" : "years"} of prices
          </Button>
          <p className="text-[0.8125rem] text-muted">
            Days already stored are skipped, so this only fetches what&apos;s missing.
          </p>
          {job?.message ? <p className="text-[0.8125rem] text-paper">{job.message}</p> : null}
          {h && h.failed_days > 0 && !job?.message ? (
            <p className="text-[0.8125rem] text-paper">
              {fmtQty(h.failed_days)} days couldn&apos;t be fetched. Downloading again retries them.
            </p>
          ) : null}
        </div>
      )}
    </Panel>
  );
}

function About() {
  return (
    <Panel title="Where these prices come from">
      <div className="flex flex-col gap-2 text-[0.8125rem] leading-relaxed text-muted">
        <p>
          After every trading day NSE publishes a free file, the bhavcopy, with each stock&apos;s open, high, low,
          close and volume. Klynt downloads one file per day and keeps the regular stocks.
        </p>
        <p>
          Once you&apos;ve downloaded some history, Klynt adds each new day by itself in the evening. Backtests use
          these daily prices; they don&apos;t touch your broker or its data allowance.
        </p>
      </div>
    </Panel>
  );
}

/* ------------------------------------------------------------------ Look up one stock */

function Lookup({ hasData }: { hasData: boolean }) {
  const [q, setQ] = useState("");
  const [symbol, setSymbol] = useState<string | null>(null);
  const [bars, setBars] = useState<DailyBar[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const s = q.trim().toUpperCase();
    if (!s) return;
    setSymbol(s);
    setError(null);
    try {
      setBars(await Api.dailyBars(s));
    } catch (err) {
      setBars(null);
      setError(err instanceof ApiError ? err.message : String(err));
    }
  }

  return (
    <Panel
      title="Look up a stock"
      actions={
        <form onSubmit={submit} className="flex items-center gap-2">
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. SBIN" aria-label="NSE symbol" className="w-36" />
          <Button size="sm" tone="primary" type="submit" disabled={!hasData}>
            Show
          </Button>
        </form>
      }
    >
      {!hasData ? (
        <Empty title="No prices stored yet">Download some history first, then look up any NSE stock here.</Empty>
      ) : error ? (
        <Empty title="Couldn't load prices">{error}</Empty>
      ) : !symbol || !bars ? (
        <Empty title="Pick a stock">Type an NSE symbol to see its daily closing prices.</Empty>
      ) : bars.length === 0 ? (
        <Empty title={`No prices for ${symbol}`}>Check the symbol is the NSE ticker, for example RELIANCE or SBIN.</Empty>
      ) : (
        <BarsView symbol={symbol} bars={bars} />
      )}
    </Panel>
  );
}

function BarsView({ symbol, bars }: { symbol: string; bars: DailyBar[] }) {
  const closes = bars.map((b) => Number(b.close));
  const lo = Math.min(...closes);
  const hi = Math.max(...closes);
  const first = bars[0];
  const last = bars[bars.length - 1];
  const w = 600;
  const h = 180;
  const x = (i: number) => (bars.length === 1 ? w / 2 : (i / (bars.length - 1)) * w);
  const y = (v: number) => (hi === lo ? h / 2 : h - ((v - lo) / (hi - lo)) * h);
  const path = closes.map((c, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(c).toFixed(1)}`).join(" ");
  const up = closes[closes.length - 1] >= closes[0];

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-5 md:grid-cols-4">
        <Metric label={`${symbol} close, ${fmtDay(last.date)}`}>{fmtPrice(last.close)}</Metric>
        <Metric label={`Close, ${fmtDay(first.date)}`}>{fmtPrice(first.close)}</Metric>
        <Metric label="Highest close">{fmtPrice(hi)}</Metric>
        <Metric label="Lowest close">{fmtPrice(lo)}</Metric>
      </div>
      <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" className="h-48 w-full" role="img" aria-label={`${symbol} daily closing prices`}>
        <path d={path} fill="none" strokeWidth={1.5} vectorEffect="non-scaling-stroke" className={up ? "stroke-up" : "stroke-down"} />
      </svg>
      <p className="text-[0.8125rem] text-muted">
        {fmtQty(bars.length)} trading days from {fmtDay(first.date)} to {fmtDay(last.date)}.
      </p>
    </div>
  );
}
