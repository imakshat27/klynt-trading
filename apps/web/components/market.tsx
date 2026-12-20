"use client";

import { useEffect, useState, type ReactNode } from "react";

import { fmtPct, fmtPrice, num, ORIGIN_LABEL, signedMoney, STATUS_LABEL, trend } from "@/lib/format";
import { usePrevious } from "@/lib/hooks";
import type { Origin, OrderStatus, Side } from "@/lib/types";

import { cx, Tag } from "./ui";

const trendText = { up: "text-up", down: "text-down", flat: "text-muted" } as const;

/** A live price that briefly tints mint/coral when it changes. */
export function LivePrice({ value, className }: { value: string | null | undefined; className?: string }) {
  const prev = usePrevious(value);
  const [flash, setFlash] = useState<"" | "tick-up" | "tick-down">("");
  useEffect(() => {
    if (prev === undefined || value === undefined || value === null || prev === null || prev === value) return;
    setFlash(num(value) > num(prev) ? "tick-up" : "tick-down");
    const t = setTimeout(() => setFlash(""), 900);
    return () => clearTimeout(t);
  }, [value, prev]);
  return (
    <span key={flash ? value ?? "" : "steady"} className={cx("rounded-md", flash, className)}>
      {fmtPrice(value)}
    </span>
  );
}

/** Coloured signed change, e.g. "+12.40 (+0.78%)". */
export function Change({ abs, pct, showAbs = true, className }: { abs: number; pct: number; showAbs?: boolean; className?: string }) {
  const t = trend(abs);
  const arrow = t === "up" ? "▲" : t === "down" ? "▼" : "";
  return (
    <span className={cx(trendText[t], "whitespace-nowrap", className)}>
      {arrow ? <span className="mr-1 text-[0.65em] align-middle">{arrow}</span> : null}
      {showAbs ? `${abs > 0 ? "+" : abs < 0 ? "−" : ""}${fmtPrice(Math.abs(abs))} ` : null}
      <span className={showAbs ? "opacity-80" : undefined}>{showAbs ? `(${fmtPct(pct)})` : fmtPct(pct)}</span>
    </span>
  );
}

export function Pnl({ value, className }: { value: string | number | null | undefined; className?: string }) {
  return <span className={cx(trendText[trend(value)], "whitespace-nowrap", className)}>{signedMoney(value)}</span>;
}

export function SideTag({ side }: { side: Side }) {
  return <Tag tone={side === "BUY" ? "up" : "down"}>{side === "BUY" ? "Buy" : "Sell"}</Tag>;
}

const statusTone: Record<OrderStatus, "up" | "down" | "accent" | "neutral" | "paper" | "danger"> = {
  FILLED: "up",
  PARTIALLY_FILLED: "accent",
  OPEN: "accent",
  SUBMITTING: "neutral",
  PENDING_RISK: "neutral",
  UNKNOWN: "paper",
  REJECTED: "danger",
  CANCELLED: "neutral",
};

export function StatusTag({ status }: { status: OrderStatus }) {
  return <Tag tone={statusTone[status]}>{STATUS_LABEL[status] ?? status}</Tag>;
}

export function OriginTag({ origin }: { origin: Origin }) {
  return <Tag tone={origin === "manual" ? "neutral" : origin === "external" ? "paper" : "accent"}>{ORIGIN_LABEL[origin]}</Tag>;
}

/** Day change for a symbol relative to the day's opening price we saw. */
export function changeFrom(last: string | undefined, reference: number | undefined): { abs: number; pct: number } {
  const l = num(last);
  if (!Number.isFinite(l) || !reference) return { abs: 0, pct: 0 };
  return { abs: l - reference, pct: ((l - reference) / reference) * 100 };
}

export function Metric({ label, children, sub }: { label: string; children: ReactNode; sub?: ReactNode }) {
  return (
    <div className="min-w-0">
      <div className="text-[0.8125rem] text-muted">{label}</div>
      <div className="mt-1 truncate text-xl font-semibold tracking-tight">{children}</div>
      {sub ? <div className="mt-0.5 text-[0.8125rem]">{sub}</div> : null}
    </div>
  );
}

/** Where the price sits in today's range: low on the left, high on the right, the knob is now. */
export function RangeBar({ low, high, last, className }: { low?: number; high?: number; last?: number; className?: string }) {
  const ok = low !== undefined && high !== undefined && last !== undefined && Number.isFinite(last) && high > low;
  const pos = ok ? Math.min(100, Math.max(0, ((last - low) / (high - low)) * 100)) : 50;
  return (
    <div className={cx("relative h-1.5 rounded-full bg-accent-soft", className)} aria-hidden>
      {ok ? <span className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full layer-lift" style={{ left: `${pos}%` }} /> : null}
    </div>
  );
}
