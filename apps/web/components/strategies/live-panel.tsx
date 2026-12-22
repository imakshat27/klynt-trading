"use client";

import { useState } from "react";

import { DataTable, type Column } from "@/components/data-table";
import { Button, ConfirmDialog, Field, Input, Panel, Tag } from "@/components/ui";
import { fmtDay, fmtQty, money, num } from "@/lib/format";
import type { OrderSuggestion, StrategyRunDetail } from "@/lib/types";

import { verb } from "./suggestions";

/** Whether this strategy may suggest real orders, and what became of the ones it did. */
export function LivePanel({
  run,
  suggestions,
  busy,
  onBudget,
}: {
  run: StrategyRunDetail;
  suggestions: OrderSuggestion[];
  busy: boolean;
  onBudget: (budget: string | null) => Promise<void>;
}) {
  const [asking, setAsking] = useState(false);
  const [budget, setBudget] = useState("");
  const on = run.live_budget !== null;
  const ended = run.status === "stopping" || run.status === "stopped";
  if (ended && !run.live_shares && !suggestions.length) return null;

  return (
    <Panel
      title={
        <span className="flex items-center gap-2">
          Real orders {on && !ended ? <Tag tone="danger">On, with your approval</Tag> : null}
        </span>
      }
      actions={
        ended ? null : on ? (
          <Button size="sm" busy={busy} onClick={() => onBudget(null)}>
            Turn off
          </Button>
        ) : (
          <Button size="sm" onClick={() => setAsking(true)}>
            Suggest real orders
          </Button>
        )
      }
    >
      <p className="max-w-[65ch] text-sm text-muted">
        {ended
          ? "This strategy has ended and won't suggest any more orders."
          : on
            ? `When it wants to trade, Klynt suggests a real order of up to ${money(run.live_budget)}. Nothing is sent to Fyers until you approve it.`
            : "This strategy only trades pretend money. It can also suggest real orders for you to approve one by one."}
      </p>
      {run.live_shares ? (
        <p className="mt-2 max-w-[65ch] text-sm">
          You hold {fmtQty(run.live_shares)} real {run.symbol} {run.live_shares === 1 ? "share" : "shares"} bought through it.
          {on && !ended ? "" : " Klynt won't suggest selling them, so sell them yourself from the Terminal when you want to."}
        </p>
      ) : null}
      {suggestions.length ? (
        <div className="mt-4">
          <DataTable columns={COLUMNS} rows={suggestions} rowKey={(s) => s.id} empty={null} />
        </div>
      ) : null}

      <ConfirmDialog
        open={asking}
        title={`Suggest real ${run.symbol} orders?`}
        confirmLabel="Turn on"
        busy={busy}
        confirmDisabled={num(budget) < 100 || !budget}
        onCancel={() => setAsking(false)}
        onConfirm={async () => {
          await onBudget(budget);
          setAsking(false);
        }}
      >
        <p className="mb-4">
          After a day&apos;s close, if the strategy wants to trade, a suggestion appears here. You can approve it while the market is
          open the next day. If you don&apos;t, it expires at 3:30 pm.
        </p>
        <Field label="Most to spend on a purchase" hint="At least ₹100">
          <Input
            inputMode="decimal"
            placeholder="e.g. 5000"
            value={budget}
            onChange={(e) => setBudget(e.target.value.replace(/[^\d.]/g, ""))}
            suffix="₹"
          />
        </Field>
      </ConfirmDialog>
    </Panel>
  );
}

function outcome(s: OrderSuggestion): string {
  if (s.state !== "sent") {
    return {
      open: s.problem ? `Refused: ${s.problem}` : "Waiting for you",
      sending: "Sending",
      dismissed: "You dismissed it",
      withdrawn: "Withdrawn",
      expired: s.problem ? `Refused: ${s.problem}` : "Expired without an answer",
    }[s.state];
  }
  const filled = num(s.filled_quantity);
  if (filled) return `${s.side === "BUY" ? "Bought" : "Sold"} ${fmtQty(filled)} at ${money(s.average_price)}`;
  return s.order_status === "CANCELLED" ? "Cancelled, nothing traded" : s.order_status === "UNKNOWN" ? "Fyers hasn't confirmed it" : "Sent, not filled yet";
}

const COLUMNS: Column<OrderSuggestion>[] = [
  { key: "day", header: "Decided", cell: (s) => fmtDay(s.signal_date) },
  { key: "side", header: "Order", cell: (s) => <span className={s.side === "BUY" ? "text-up" : "text-down"}>{verb(s.side)}</span> },
  { key: "outcome", header: "Outcome", cell: (s) => <span className="block min-w-[12rem] whitespace-normal">{outcome(s)}</span> },
];
