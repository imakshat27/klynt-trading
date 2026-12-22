"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { PageHeader } from "@/components/app-shell";
import { BacktestResult, describeParams } from "@/components/backtest/result";
import { StrategyTabs } from "@/components/strategies/tabs";
import { Button, cx, Empty, Field, Input, Panel, PillGroup, useToast } from "@/components/ui";
import { Api, ApiError } from "@/lib/api";
import { fmtDay, fmtPct, trend } from "@/lib/format";
import { usePoll } from "@/lib/hooks";
import type { Backtest, BacktestDetail, PriceHistory, StrategyTemplate } from "@/lib/types";

const message = (e: unknown) => (e instanceof ApiError ? e.message : String(e));

function yearsBefore(iso: string, years: number) {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCFullYear(d.getUTCFullYear() - years);
  return d.toISOString().slice(0, 10);
}

export default function BacktestPage() {
  const toast = useToast();
  const templates = usePoll(Api.strategyTemplates, 600_000);
  const history = usePoll(Api.priceHistory, 60_000);
  const runs = usePoll(() => Api.backtests(), 60_000);
  const [run, setRun] = useState<BacktestDetail | null>(null);

  const byKey = (key: string) => templates.data?.find((t) => t.key === key);
  // On a phone the result is below the form, so bring it into view.
  const result = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (run) result.current?.scrollIntoView({ block: "start" });
  }, [run]);

  async function open(id: string) {
    try {
      setRun(await Api.backtest(id));
    } catch (e) {
      toast({ tone: "danger", title: "Couldn't open that backtest", body: message(e) });
    }
  }

  async function remove(id: string) {
    try {
      await Api.deleteBacktest(id);
      if (run?.id === id) setRun(null);
      runs.refresh();
    } catch (e) {
      toast({ tone: "danger", title: "Couldn't delete that backtest", body: message(e) });
    }
  }

  const loadError = templates.error ?? history.error;
  const ready = templates.data && history.data;
  return (
    <>
      <PageHeader title="Strategies">
        <StrategyTabs />
      </PageHeader>
      {!ready ? (
        <Panel>
          {loadError ? (
            <Empty title="Couldn't load this page">{message(loadError)}</Empty>
          ) : (
            <div className="h-40 animate-pulse rounded-xl bg-sunken/60" aria-label="Loading" />
          )}
        </Panel>
      ) : !history.data?.last_date ? (
        <Panel>
          <Empty title="No past prices yet">
            Backtests replay stored daily prices.{" "}
            <Link href="/history" className="font-semibold text-text underline underline-offset-2">
              Download some price history
            </Link>{" "}
            first.
          </Empty>
        </Panel>
      ) : (
        <div className="grid items-start gap-[var(--gap)] xl:grid-cols-[23rem_minmax(0,1fr)]">
          <div className="flex min-w-0 flex-col gap-[var(--gap)]">
            <Setup
              templates={templates.data!}
              history={history.data}
              onDone={(r) => {
                setRun(r);
                runs.refresh();
              }}
            />
            <PastRuns runs={runs.data} current={run?.id} byKey={byKey} onOpen={open} onDelete={remove} />
          </div>
          {run ? (
            <div ref={result} className="min-w-0 scroll-mt-20">
              <BacktestResult run={run} template={byKey(run.strategy)} />
            </div>
          ) : (
            <Panel>
              <Empty title="See how a strategy would have done">
                Pick a strategy and a stock. Klynt replays the past day by day: the strategy decides after each close and trades at
                the next day&apos;s open, paying real charges.
              </Empty>
            </Panel>
          )}
        </div>
      )}
    </>
  );
}

/* ------------------------------------------------------------------ Setup */

function Setup({
  templates,
  history,
  onDone,
}: {
  templates: StrategyTemplate[];
  history: PriceHistory;
  onDone: (r: BacktestDetail) => void;
}) {
  const first = history.first_date!;
  const last = history.last_date!;
  const defaults = (t: StrategyTemplate) => Object.fromEntries(t.params.map((p) => [p.key, String(p.default)]));
  const startFor = (years: number) => {
    const from = yearsBefore(last, years);
    return years === 0 || from < first ? first : from;
  };

  const [template, setTemplate] = useState(templates[0]);
  const [params, setParams] = useState<Record<string, string>>(() => defaults(templates[0]));
  const [symbol, setSymbol] = useState("");
  const [start, setStart] = useState(() => startFor(3));
  const [end, setEnd] = useState(last);
  const [capital, setCapital] = useState("100000");
  const [slippage, setSlippage] = useState("0.1");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const years = end === last ? ([1, 3, 5, 0].find((y) => startFor(y) === start) ?? -1) : -1;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onDone(
        await Api.runBacktest({
          strategy: template.key,
          params: Object.fromEntries(Object.entries(params).map(([k, v]) => [k, Number(v)])),
          symbol: symbol.trim(),
          start,
          end,
          capital,
          slippage_pct: slippage,
        }),
      );
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title="Set up">
      <form onSubmit={submit} className="flex flex-col gap-5">
        <Field label="Strategy">
          <select
            value={template.key}
            onChange={(e) => {
              const t = templates.find((x) => x.key === e.target.value)!;
              setTemplate(t);
              setParams(defaults(t));
            }}
            className="h-11 w-full rounded-field layer-well px-3 text-[0.95rem]"
          >
            {templates.map((t) => (
              <option key={t.key} value={t.key}>
                {t.name}
              </option>
            ))}
          </select>
        </Field>
        <div className="-mt-2 flex flex-col gap-2 text-[0.8125rem] leading-relaxed text-muted">
          <p className="text-text">{template.summary}</p>
          <p>{template.idea}</p>
          <p>{template.weakness}</p>
        </div>

        {template.params.map((p) => (
          <Field key={p.key} label={p.label} hint={p.help}>
            <Input
              type="number"
              required
              min={p.min}
              max={p.max}
              step={p.whole ? 1 : "any"}
              value={params[p.key] ?? ""}
              onChange={(e) => setParams({ ...params, [p.key]: e.target.value })}
              suffix={p.unit || undefined}
            />
          </Field>
        ))}

        <SymbolField value={symbol} onChange={setSymbol} />

        <div className="flex flex-col gap-2">
          <PillGroup
            label="Period"
            size="sm"
            options={[1, 3, 5, 0].map((y) => ({ value: y, label: y === 0 ? "All" : `${y}Y` }))}
            value={years}
            onChange={(y) => {
              setStart(startFor(y));
              setEnd(last);
            }}
          />
          <div className="grid grid-cols-2 gap-2">
            <Field label="From">
              <Input type="date" required min={first} max={last} value={start} onChange={(e) => setStart(e.target.value)} />
            </Field>
            <Field label="To">
              <Input type="date" required min={first} max={last} value={end} onChange={(e) => setEnd(e.target.value)} />
            </Field>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <Field label="Starting money">
            <Input type="number" required min={100} step="0.01" value={capital} onChange={(e) => setCapital(e.target.value)} suffix="₹" />
          </Field>
          <Field label="Slippage">
            <Input type="number" required min={0} max={5} step="any" value={slippage} onChange={(e) => setSlippage(e.target.value)} suffix="%" />
          </Field>
        </div>
        <p className="-mt-3 text-xs leading-relaxed text-faint">
          Slippage is how much worse than the opening price each order fills. Every buy uses all the money available.
        </p>

        {error ? (
          <p role="alert" className="text-[0.8125rem] text-danger">
            {error}
          </p>
        ) : null}
        <Button tone="primary" type="submit" busy={busy}>
          Run backtest
        </Button>
      </form>
    </Panel>
  );
}

function SymbolField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [options, setOptions] = useState<string[]>([]);
  useEffect(() => {
    const q = value.trim();
    if (!q) return setOptions([]);
    let stale = false;
    const t = setTimeout(() => {
      Api.storedSymbols(q).then(
        (r) => !stale && setOptions(r),
        () => undefined, // suggestions only; running the backtest reports real problems
      );
    }, 150);
    return () => {
      stale = true;
      clearTimeout(t);
    };
  }, [value]);
  return (
    <Field label="Stock" hint="NSE ticker">
      <Input
        required
        list="stored-symbols"
        autoComplete="off"
        placeholder="e.g. SBIN"
        value={value}
        onChange={(e) => onChange(e.target.value.toUpperCase())}
      />
      <datalist id="stored-symbols">
        {options.map((s) => (
          <option key={s} value={s} />
        ))}
      </datalist>
    </Field>
  );
}

/* ------------------------------------------------------------------ Past runs */

function PastRuns({
  runs,
  current,
  byKey,
  onOpen,
  onDelete,
}: {
  runs?: Backtest[];
  current?: string;
  byKey: (key: string) => StrategyTemplate | undefined;
  onOpen: (id: string) => void;
  onDelete: (id: string) => void;
}) {
  if (!runs?.length) return null;
  return (
    <Panel title="Past runs">
      <ul className="-mx-2 flex flex-col">
        {runs.map((r) => (
          <li key={r.id} className={cx("flex items-center gap-1 rounded-xl", r.id === current && "bg-accent-soft")}>
            <button type="button" onClick={() => onOpen(r.id)} className="min-w-0 flex-1 rounded-xl px-2 py-2 text-left hover:bg-accent-soft/60">
              <span className="flex items-baseline justify-between gap-3 text-sm">
                <span className="truncate font-semibold">
                  {r.symbol} <span className="font-normal text-muted">{byKey(r.strategy)?.name ?? r.strategy}</span>
                </span>
                <span className={cx("tabular-nums", { up: "text-up", down: "text-down", flat: "text-muted" }[trend(r.summary.return_pct)])}>
                  {fmtPct(r.summary.return_pct)}
                </span>
              </span>
              <span className="mt-0.5 flex justify-between gap-3 text-xs text-muted">
                <span className="truncate" title={describeParams(byKey(r.strategy), r.params)}>
                  {Object.values(r.params).join(" / ")}, {fmtDay(r.start_date)} to {fmtDay(r.end_date)}
                </span>
                <span className="shrink-0">holding {fmtPct(r.summary.benchmark_return_pct)}</span>
              </span>
            </button>
            <Button
              size="sm"
              tone="ghost"
              className="size-8 !px-0"
              aria-label={`Delete the ${r.symbol} ${byKey(r.strategy)?.name ?? r.strategy} run`}
              title="Delete"
              onClick={() => onDelete(r.id)}
            >
              ×
            </Button>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
