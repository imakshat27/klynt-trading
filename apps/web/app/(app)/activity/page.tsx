"use client";

import { Fragment, useState } from "react";

import { PageHeader } from "@/components/app-shell";
import { Button, cx, Empty, Menu, MenuItem, Panel, Tag } from "@/components/ui";
import { Api } from "@/lib/api";
import { dateTime, fmtQty } from "@/lib/format";
import { usePoll } from "@/lib/hooks";
import type { AuditEvent } from "@/lib/types";

/** Plain-language names for audit actions; unknown ones fall back to the raw name. */
const ACTIONS: Record<string, string> = {
  "setup.completed": "Workspace created",
  "auth.login": "Signed in",
  "order.submitted": "Order placed",
  "order.risk_rejected": "Order blocked by risk",
  "order.broker_rejected": "Order rejected by broker",
  "order.submission_unknown": "Order unconfirmed",
  "order.executions_recorded": "Order filled",
  "order.cancel_requested": "Order cancelled",
  "order.modified": "Order modified",
  "order.reconciled_missing": "Unconfirmed order closed",
  "order.external_detected": "Broker order imported",
  "risk.policy_updated": "Risk limits changed",
  "risk.emergency_stop": "Emergency stop engaged",
  "risk.emergency_stop_released": "Emergency stop released",
};
const label = (a: string) => ACTIONS[a] ?? a.replaceAll(".", " ").replaceAll("_", " ");
const ACTOR: Record<string, string> = { user: "You", system: "System", strategy: "Strategy", agent: "AI agent", broker: "Broker" };

export default function ActivityPage() {
  const [action, setAction] = useState<string | undefined>(undefined);
  const [open, setOpen] = useState<number | null>(null);
  const events = usePoll(() => Api.audit({ action, limit: 300 }), 5000, [action]);
  const chain = usePoll(Api.auditVerify, 30_000);

  return (
    <>
      <PageHeader title="Activity">
        {chain.data ? (
          <Tag tone={chain.data.intact ? "up" : "danger"}>
            {chain.data.intact ? "Log intact" : `Log altered at #${chain.data.first_broken_seq}`}
          </Tag>
        ) : null}
        <Menu
          label="Filter by action"
          trigger={({ open: o, toggle }) => (
            <Button size="sm" tone="outline" onClick={toggle} aria-expanded={o}>
              {action ? label(action) : "All actions"} <span aria-hidden className="text-faint">▾</span>
            </Button>
          )}
        >
          {(close) => (
            <>
              <MenuItem checked={!action} onSelect={() => (setAction(undefined), close())}>
                All actions
              </MenuItem>
              {Object.keys(ACTIONS).map((a) => (
                <MenuItem key={a} checked={action === a} onSelect={() => (setAction(a), close())}>
                  {label(a)}
                </MenuItem>
              ))}
            </>
          )}
        </Menu>
      </PageHeader>

      <Panel>
        <p className="mb-4 max-w-2xl text-sm text-muted">
          Everything that changes money or settings is recorded here, by you, the system, strategies or agents. Each
          entry is chained to the one before it, so any edit to past entries is detected.
        </p>
        {events.data === undefined ? (
          <div className="h-40 animate-pulse rounded-xl bg-sunken/60" />
        ) : !events.data.length ? (
          <Empty title="No activity" />
        ) : (
          <table className="w-full text-[length:var(--text-row)]">
            <thead>
              <tr className="text-left text-xs text-faint">
                <th className="px-[var(--cell-x)] pb-2 font-medium">When</th>
                <th className="px-[var(--cell-x)] pb-2 font-medium">What happened</th>
                <th className="px-[var(--cell-x)] pb-2 font-medium">By</th>
                <th className="hidden px-[var(--cell-x)] pb-2 font-medium md:table-cell">Summary</th>
              </tr>
            </thead>
            <tbody>
              {events.data.map((e) => (
                <Fragment key={e.seq}>
                  <tr
                    onClick={() => setOpen(open === e.seq ? null : e.seq)}
                    className={cx("cursor-pointer border-t border-line-soft hover:bg-accent-soft/60", open === e.seq && "bg-accent-soft/40")}
                    aria-expanded={open === e.seq}
                  >
                    <td className="px-[var(--cell-x)] py-[var(--row-y)] whitespace-nowrap text-muted">{dateTime(e.occurred_at)}</td>
                    <td className="px-[var(--cell-x)] py-[var(--row-y)] font-medium">{label(e.action)}</td>
                    <td className="px-[var(--cell-x)] py-[var(--row-y)]">
                      <Tag tone={e.actor_type === "user" ? "neutral" : "accent"}>{ACTOR[e.actor_type] ?? e.actor_type}</Tag>
                    </td>
                    <td className="hidden max-w-md truncate px-[var(--cell-x)] py-[var(--row-y)] text-muted md:table-cell">{summary(e)}</td>
                  </tr>
                  {open === e.seq ? (
                    <tr>
                      <td colSpan={4} className="px-[var(--cell-x)] pb-3">
                        <pre className="overflow-x-auto rounded-2xl bg-sunken p-4 text-xs leading-relaxed text-muted">
                          {JSON.stringify({ entry: e.seq, correlation_id: e.correlation_id, ...e.details }, null, 2)}
                        </pre>
                      </td>
                    </tr>
                  ) : null}
                </Fragment>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
    </>
  );
}

function summary(e: AuditEvent): string {
  const top = e.details as Record<string, unknown>;
  // Order events nest the order under "order"; flatten it for the one-line summary.
  const d = { ...top, ...((top.order as Record<string, unknown> | undefined) ?? {}) };
  const parts = [d.side, d.quantity, d.symbol, d.order_type, d.status, d.reason ?? d.rejection_reason].filter(
    (x) => x !== undefined && x !== null && x !== "",
  );
  return parts.length ? parts.map((x) => {
        const text = String(x);
        // Decimals are stored with full precision ("5.00000000"); show them like people write them.
        return /^-?\d+(\.\d+)?$/.test(text) ? fmtQty(text) : text.toLowerCase().replaceAll("_", " ");
      }).join(" ") : Object.keys(top).slice(0, 4).join(", ");
}
