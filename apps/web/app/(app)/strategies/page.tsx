"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { PageHeader } from "@/components/app-shell";
import { returnPct, RunDetail, STATUS } from "@/components/strategies/run-detail";
import { SuggestionsPanel } from "@/components/strategies/suggestions";
import { StrategyTabs } from "@/components/strategies/tabs";
import { Button, cx, Empty, Panel, Tag, useToast } from "@/components/ui";
import { Api, ApiError } from "@/lib/api";
import { fmtPct, money, trend } from "@/lib/format";
import { usePoll, useTradingPoll } from "@/lib/hooks";
import type { StrategyRun, StrategyRunDetail, StrategyTemplate } from "@/lib/types";

const message = (e: unknown) => (e instanceof ApiError ? e.message : String(e));

export default function StrategiesPage() {
  const router = useRouter();
  const toast = useToast();
  const templates = usePoll(Api.strategyTemplates, 600_000);
  const runs = usePoll(Api.strategyRuns, 30_000);
  const suggestions = useTradingPoll(Api.suggestions, 30_000);
  const [picked, setPicked] = useState<string | null>(null);
  const [detail, setDetail] = useState<StrategyRunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // /strategies?run=<id> opens that one, e.g. right after starting it from a backtest.
  useEffect(() => setPicked(new URLSearchParams(window.location.search).get("run")), []);
  const selected = runs.data?.find((r) => r.id === picked) ?? runs.data?.[0];
  const byKey = (key: string) => templates.data?.find((t) => t.key === key);

  // Reload the detail when another is picked, or when the list shows this one has moved on.
  const id = selected?.id;
  const mine = (suggestions.data ?? []).filter((s) => s.run_id === id);
  const fills = mine.map((s) => s.filled_quantity).join();
  const version = selected && `${selected.last_day} ${selected.status} ${selected.problem} ${fills}`;
  useEffect(() => {
    if (!id) return setDetail(null);
    let stale = false;
    Api.strategyRun(id).then(
      (r) => !stale && (setDetail(r), setError(null)),
      (e) => !stale && setError(message(e)),
    );
    return () => {
      stale = true;
    };
  }, [id, version]);

  const act = (action: "pause" | "resume" | "stop" | "delete") =>
    change((id) => (action === "delete" ? Api.deleteStrategy(id) : Api.controlStrategy(id, action)));

  async function change(send: (id: string) => Promise<StrategyRunDetail | void>) {
    if (!id) return;
    setBusy(true);
    try {
      const updated = await send(id);
      if (updated) setDetail(updated);
      await Promise.all([runs.refresh(), suggestions.refresh()]);
    } catch (e) {
      toast({ tone: "danger", title: "That didn't work", body: message(e) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title="Strategies">
        <StrategyTabs />
      </PageHeader>
      <SuggestionsPanel suggestions={suggestions.data ?? []} byKey={byKey} onChanged={suggestions.refresh} />
      {!runs.data ? (
        <Panel>
          {runs.error ? (
            <Empty title="Couldn't load your strategies">{message(runs.error)}</Empty>
          ) : (
            <div className="h-40 animate-pulse rounded-xl bg-sunken/60" aria-label="Loading" />
          )}
        </Panel>
      ) : !runs.data.length ? (
        <Panel>
          <Empty title="No strategies running">
            <p>
              Backtest one first. If you like the result, press Run on paper and it carries on from tomorrow with pretend
              money.
            </p>
            <Button tone="primary" className="mt-4" onClick={() => router.push("/backtest")}>
              Open Backtest
            </Button>
          </Empty>
        </Panel>
      ) : (
        <div className="grid items-start gap-[var(--gap)] xl:grid-cols-[23rem_minmax(0,1fr)]">
          <RunList runs={runs.data} current={id} byKey={byKey} onPick={setPicked} />
          {detail && detail.id === id ? (
            <RunDetail
              key={detail.id}
              run={detail}
              template={byKey(detail.strategy)}
              suggestions={mine}
              busy={busy}
              onAction={act}
              onBudget={(budget) => change((id) => Api.setLiveBudget(id, budget))}
            />
          ) : (
            <Panel>
              {error ? (
                <Empty title="Couldn't load this strategy">{error}</Empty>
              ) : (
                <div className="h-40 animate-pulse rounded-xl bg-sunken/60" aria-label="Loading" />
              )}
            </Panel>
          )}
        </div>
      )}
    </>
  );
}

function RunList({
  runs,
  current,
  byKey,
  onPick,
}: {
  runs: StrategyRun[];
  current?: string;
  byKey: (key: string) => StrategyTemplate | undefined;
  onPick: (id: string) => void;
}) {
  return (
    <Panel title="On paper">
      <ul className="-mx-2 flex flex-col">
        {runs.map((r) => (
          <li key={r.id}>
            <button
              type="button"
              aria-current={r.id === current || undefined}
              onClick={() => onPick(r.id)}
              className={cx("w-full rounded-xl px-2 py-2.5 text-left hover:bg-accent-soft/60", r.id === current && "bg-accent-soft")}
            >
              <span className="flex items-center justify-between gap-3 text-sm">
                <span className="truncate font-semibold">
                  {r.symbol} <span className="font-normal text-muted">{byKey(r.strategy)?.name ?? r.strategy}</span>
                </span>
                <Tag tone={STATUS[r.status].tone}>{STATUS[r.status].label}</Tag>
              </span>
              <span className="mt-1 flex justify-between gap-3 text-xs text-muted">
                <span>{r.problem ? "Waiting for prices" : r.position ? "Holding shares" : "In cash"}</span>
                <span className="tabular-nums">
                  {money(r.equity)}{" "}
                  <span className={{ up: "text-up", down: "text-down", flat: "text-muted" }[trend(returnPct(r))]}>{fmtPct(returnPct(r))}</span>
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
