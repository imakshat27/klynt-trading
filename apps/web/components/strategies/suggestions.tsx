"use client";

import { useEffect, useState } from "react";

import { Button, ConfirmDialog, Field, Input, Panel, useToast } from "@/components/ui";
import { Api, ApiError } from "@/lib/api";
import { fmtDay, fmtPct, fmtQty, money, num } from "@/lib/format";
import { notifyTradingChanged } from "@/lib/hooks";
import type { OrderSuggestion, StrategyTemplate, SuggestionPreview } from "@/lib/types";

const message = (e: unknown) => (e instanceof ApiError ? e.message : String(e));
export const verb = (side: string) => (side === "BUY" ? "Buy" : "Sell");

/** "today at 3:30 pm" or "Wed 23 Dec at 3:30 pm", in India's time wherever the browser is. */
function deadline(iso: string): string {
  const ist = { timeZone: "Asia/Kolkata" } as const;
  const day = new Date(iso).toLocaleDateString("en-IN", { ...ist, weekday: "short", day: "numeric", month: "short" });
  const today = new Date().toLocaleDateString("en-IN", { ...ist, weekday: "short", day: "numeric", month: "short" });
  return `${day === today ? "today" : day} at 3:30 pm`;
}

/** Real orders strategies would like to place. Nothing is sent until one is reviewed and approved. */
export function SuggestionsPanel({
  suggestions,
  byKey,
  onChanged,
}: {
  suggestions: OrderSuggestion[];
  byKey: (key: string) => StrategyTemplate | undefined;
  onChanged: () => Promise<unknown>;
}) {
  const toast = useToast();
  const [reviewing, setReviewing] = useState<OrderSuggestion | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const open = suggestions.filter((s) => s.state === "open");

  async function dismiss(s: OrderSuggestion) {
    setBusy(s.id);
    try {
      await Api.dismissSuggestion(s.id);
    } catch (e) {
      toast({ tone: "danger", title: "Couldn't dismiss it", body: message(e) });
    } finally {
      await onChanged();
      setBusy(null);
    }
  }

  return (
    <>
      {open.length ? (
        <Panel title="Waiting for your approval" className="mb-[var(--gap)]">
          <ul className="flex flex-col divide-y divide-line-soft">
            {open.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 py-3 first:pt-0 last:pb-0">
                <div className="min-w-0">
                  <p className="font-semibold">
                    <span className={s.side === "BUY" ? "text-up" : "text-down"}>{verb(s.side)}</span> {s.symbol}{" "}
                    <span className="font-normal text-muted">with real money</span>
                  </p>
                  <p className="mt-0.5 text-[0.8125rem] text-muted">
                    {byKey(s.strategy)?.name ?? s.strategy} decided this after the {fmtDay(s.signal_date)} close of {money(s.close)}
                    {s.note ? ` (${s.note})` : ""}. Expires {deadline(s.expires_at)}.
                  </p>
                  {s.problem ? <p className="mt-1 text-[0.8125rem] text-danger">Last try was refused: {s.problem}</p> : null}
                </div>
                <div className="flex gap-2">
                  <Button size="sm" tone="ghost" busy={busy === s.id} onClick={() => dismiss(s)}>
                    Dismiss
                  </Button>
                  <Button size="sm" tone="primary" onClick={() => setReviewing(s)}>
                    Review
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        </Panel>
      ) : null}
      {reviewing ? (
        <Review key={reviewing.id} suggestion={reviewing} onChanged={onChanged} onClose={() => setReviewing(null)} />
      ) : null}
    </>
  );
}

function Review({
  suggestion: s,
  onChanged,
  onClose,
}: {
  suggestion: OrderSuggestion;
  onChanged: () => Promise<unknown>;
  onClose: () => void;
}) {
  const toast = useToast();
  const [preview, setPreview] = useState<SuggestionPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [quantity, setQuantity] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    Api.previewSuggestion(s.id).then(
      (p) => (setPreview(p), setQuantity(String(p.quantity))),
      (e) => setError(message(e)),
    );
  }, [s.id]);

  const blocked = error ?? preview?.blocked;
  const ready = preview && !blocked && preview.limit_price && preview.last_price;
  const n = Number(quantity);
  const valid = Number.isInteger(n) && n >= 1 && n <= (preview?.quantity ?? 0);
  const moved = ready ? (num(preview.last_price) / num(s.close) - 1) * 100 : 0;

  async function approve() {
    if (!ready || !valid) return;
    setBusy(true);
    try {
      const r = await Api.approveSuggestion(s.id, { quantity: n, limit_price: preview.limit_price! });
      if (r.status === "REJECTED") {
        toast({ tone: "danger", title: "The order was refused", body: r.rejection_reason ?? undefined });
      } else if (r.status === "UNKNOWN") {
        toast({ tone: "danger", title: "Fyers didn't answer", body: "The order may have gone through. Check the Orders page." });
      } else {
        toast({ tone: "up", title: "Order sent to Fyers", body: `${verb(s.side)} ${fmtQty(n)} ${s.symbol} at ${money(preview.limit_price)} or better` });
      }
    } catch (e) {
      toast({ tone: "danger", title: "The order wasn't sent", body: message(e) });
    } finally {
      notifyTradingChanged();
      await onChanged();
      setBusy(false);
      onClose();
    }
  }

  return (
    <ConfirmDialog
      open
      title={`${verb(s.side)} ${s.symbol} with real money?`}
      confirmLabel="Send to Fyers"
      tone={s.side === "BUY" ? "primary" : "danger"}
      busy={busy}
      confirmDisabled={!ready || !valid}
      onConfirm={approve}
      onCancel={onClose}
    >
      {blocked ? (
        <p>{blocked}</p>
      ) : !ready ? (
        <div className="h-32 animate-pulse rounded-xl bg-sunken/60" aria-label="Getting the current price" />
      ) : (
        <>
          <Field label="Shares" hint={`Up to ${fmtQty(preview.quantity)}`}>
            <Input inputMode="numeric" value={quantity} onChange={(e) => setQuantity(e.target.value.replace(/\D/g, ""))} />
          </Field>
          <dl className="mt-4 grid grid-cols-[1fr_auto] gap-y-1.5">
            <dt>Price now</dt>
            <dd className="text-right text-text">
              {money(preview.last_price)} <span className="text-muted">({fmtPct(moved)} since it decided)</span>
            </dd>
            <dt>{s.side === "BUY" ? "Pay at most" : "Accept at least"}</dt>
            <dd className="text-right text-text">{money(preview.limit_price)} a share</dd>
            <dt className="font-semibold text-text">{s.side === "BUY" ? "Total, at most" : "Total, at least"}</dt>
            <dd className="text-right font-semibold text-text">{valid ? money(n * num(preview.limit_price)) : ""}</dd>
          </dl>
          <p className="mt-2 text-[0.8125rem]">
            Fyers&apos; charges are extra{n === preview.quantity ? `, about ${money(preview.charges)}` : ""}. Delivery order, for today only.
          </p>
          {preview.warnings.map((w) => (
            <p key={w} className="mt-2 text-paper">
              {w}
            </p>
          ))}
        </>
      )}
    </ConfirmDialog>
  );
}
