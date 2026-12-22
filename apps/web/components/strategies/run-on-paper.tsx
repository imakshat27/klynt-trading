"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button, ConfirmDialog, useToast } from "@/components/ui";
import { Api, ApiError } from "@/lib/api";
import { money } from "@/lib/format";
import type { Backtest } from "@/lib/types";

/** Take the settings of a backtest and let them run from tomorrow, with pretend money. */
export function RunOnPaper({ run, name }: { run: Backtest; name: string }) {
  const router = useRouter();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  async function start() {
    setBusy(true);
    try {
      const r = await Api.startStrategy({
        strategy: run.strategy,
        params: run.params,
        symbol: run.symbol,
        capital: String(Number(run.capital)),
        slippage_pct: String(Number(run.slippage_pct)),
      });
      router.push(`/strategies?run=${r.id}`);
    } catch (e) {
      setOpen(false);
      toast({ tone: "danger", title: "Couldn't start the strategy", body: e instanceof ApiError ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Button size="sm" tone="primary" onClick={() => setOpen(true)}>
        Run on paper
      </Button>
      <ConfirmDialog
        open={open}
        title={`Run ${name} on ${run.symbol}?`}
        confirmLabel="Start on paper"
        busy={busy}
        onConfirm={start}
        onCancel={() => setOpen(false)}
      >
        <p>
          It starts with {money(run.capital)} of pretend money, separate from your paper account. Each evening Klynt gets
          the day&apos;s real prices from NSE, and the strategy decides whether to trade at the next open.
        </p>
        <p className="mt-2">Nothing is sent to your broker.</p>
      </ConfirmDialog>
    </>
  );
}
