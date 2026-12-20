"use client";

import { useState, type ReactNode } from "react";

import { Api } from "@/lib/api";
import { dateTime, fmtPrice, fmtQty, money, num, ORDER_TYPE_LABEL, time } from "@/lib/format";
import { notifyTradingChanged } from "@/lib/hooks";
import { useQuotes } from "@/lib/quotes";
import type { Execution, Order, Position } from "@/lib/types";

import { type Column, DataTable, useColumns } from "./data-table";
import { LivePrice, OriginTag, Pnl, SideTag, StatusTag } from "./market";
import { Button, ConfirmDialog, Empty, Field, Input, useToast } from "./ui";

/** A slim row above a table for its view controls (the Columns menu). */
function TableTools({ children }: { children: ReactNode }) {
  return <div className="-mt-1 mb-1 flex justify-end">{children}</div>;
}

const WORKING = new Set(["OPEN", "PARTIALLY_FILLED", "UNKNOWN", "SUBMITTING", "PENDING_RISK"]);
export const isWorking = (o: Order) => WORKING.has(o.status);

/* ------------------------------------------------------------------ Positions */

export function PositionsTable({
  positions,
  onSelect,
  tableId = "positions",
}: {
  positions: Position[] | undefined;
  onSelect?: (symbol: string) => void;
  tableId?: string;
}) {
  const toast = useToast();
  const quotes = useQuotes(positions?.map((p) => p.symbol) ?? []);
  const [closing, setClosing] = useState<Position | null>(null);
  const [busy, setBusy] = useState(false);

  // Unrealised P&L recomputed from the live quote, so it moves with the price between refreshes.
  const live = (p: Position) => {
    const last = num(quotes[p.symbol]?.last ?? p.last_price);
    return Number.isFinite(last) ? (last - num(p.average_price)) * num(p.quantity) : num(p.unrealized_pnl);
  };

  const columns: Column<Position>[] = [
    { key: "symbol", header: "Stock", essential: true, cell: (p) => <span className="font-semibold">{p.symbol}</span> },
    { key: "qty", header: "Qty", essential: true, align: "right", cell: (p) => fmtQty(p.quantity) },
    { key: "avg", header: "Avg price", essential: true, align: "right", cell: (p) => fmtPrice(p.average_price) },
    {
      key: "ltp",
      header: "Last",
      essential: true,
      align: "right",
      cell: (p) => <LivePrice value={quotes[p.symbol]?.last ?? p.last_price} />,
    },
    { key: "value", header: "Value", align: "right", cell: (p) => money(num(quotes[p.symbol]?.last ?? p.last_price) * num(p.quantity)) },
    { key: "pnl", header: "P&L", essential: true, align: "right", cell: (p) => <Pnl value={live(p)} className="font-semibold" /> },
    {
      key: "pnlpct",
      header: "P&L %",
      align: "right",
      cell: (p) => {
        const cost = num(p.average_price) * Math.abs(num(p.quantity));
        const v = cost ? (live(p) / cost) * 100 : 0;
        return <span className={v > 0 ? "text-up" : v < 0 ? "text-down" : "text-muted"}>{v.toFixed(2)}%</span>;
      },
    },
    { key: "realized", header: "Realised", align: "right", cell: (p) => <Pnl value={p.realized_pnl} /> },
    {
      key: "actions",
      header: "",
      essential: true,
      align: "right",
      cell: (p) =>
        num(p.quantity) !== 0 ? (
          <Button
            size="sm"
            tone="ghost"
            onClick={(e) => {
              e.stopPropagation();
              setClosing(p);
            }}
          >
            Exit
          </Button>
        ) : null,
    },
  ];
  const { shown, menu } = useColumns(tableId, columns);

  async function close() {
    if (!closing) return;
    setBusy(true);
    try {
      const o = await Api.closePosition(closing.symbol);
      toast(
        o.status === "REJECTED"
          ? { tone: "danger", title: `Couldn't exit ${o.symbol}`, body: o.rejection_reason ?? undefined }
          : { tone: "neutral", title: `Exit order sent for ${o.symbol}`, body: `${o.side === "SELL" ? "Selling" : "Buying"} ${fmtQty(o.quantity)} at market.` },
      );
      notifyTradingChanged();
    } catch (e) {
      toast({ tone: "danger", title: "Exit failed", body: (e as Error).message });
    } finally {
      setBusy(false);
      setClosing(null);
    }
  }

  return (
    <>
      <TableTools>{menu}</TableTools>
      <DataTable
        columns={shown}
        rows={positions?.filter((p) => num(p.quantity) !== 0)}
        rowKey={(p) => p.symbol}
        onRowClick={onSelect ? (p) => onSelect(p.symbol) : undefined}
        empty={<Empty title="No open positions">Buy a stock from the Terminal and it shows up here.</Empty>}
      />
      <ConfirmDialog
        open={closing !== null}
        title={`Exit ${closing?.symbol ?? ""}?`}
        confirmLabel="Exit at market"
        tone="primary"
        busy={busy}
        onConfirm={close}
        onCancel={() => setClosing(null)}
      >
        This sends a market order to {num(closing?.quantity) > 0 ? "sell" : "buy back"} all{" "}
        {fmtQty(Math.abs(num(closing?.quantity)))} shares. Market orders fill at the best available price, which can
        differ from the last price shown.
      </ConfirmDialog>
    </>
  );
}

/* --------------------------------------------------------------------- Orders */

export function OrdersTable({
  orders,
  tableId = "orders",
  onSelect,
  emptyTitle = "No orders",
  emptyBody,
}: {
  orders: Order[] | undefined;
  tableId?: string;
  onSelect?: (o: Order) => void;
  emptyTitle?: string;
  emptyBody?: string;
}) {
  const toast = useToast();
  const [modifying, setModifying] = useState<Order | null>(null);

  async function cancel(o: Order) {
    try {
      await Api.cancelOrder(o.id);
      toast({ tone: "neutral", title: `Cancelled ${o.side === "BUY" ? "buy" : "sell"} ${o.symbol}` });
      notifyTradingChanged();
    } catch (e) {
      toast({ tone: "danger", title: "Couldn't cancel", body: (e as Error).message });
    }
  }

  const columns: Column<Order>[] = [
    { key: "time", header: "Time", essential: true, cell: (o) => <span className="text-muted">{time(o.created_at)}</span> },
    { key: "date", header: "Placed", cell: (o) => <span className="text-muted">{dateTime(o.created_at)}</span> },
    { key: "side", header: "Side", essential: true, cell: (o) => <SideTag side={o.side} /> },
    { key: "symbol", header: "Stock", essential: true, cell: (o) => <span className="font-semibold">{o.symbol}</span> },
    { key: "type", header: "Type", essential: true, cell: (o) => ORDER_TYPE_LABEL[o.order_type] },
    {
      key: "qty",
      header: "Filled / Qty",
      essential: true,
      align: "right",
      cell: (o) => (
        <span>
          <span className="text-muted">{fmtQty(o.filled_quantity)} / </span>
          {fmtQty(o.quantity)}
        </span>
      ),
    },
    {
      key: "price",
      header: "Price",
      essential: true,
      align: "right",
      cell: (o) =>
        o.average_price ? (
          fmtPrice(o.average_price)
        ) : o.limit_price ? (
          fmtPrice(o.limit_price)
        ) : (
          <span className="text-muted">Market</span>
        ),
    },
    { key: "trigger", header: "Trigger", align: "right", cell: (o) => (o.trigger_price ? fmtPrice(o.trigger_price) : "—") },
    { key: "status", header: "Status", essential: true, cell: (o) => <StatusTag status={o.status} /> },
    { key: "origin", header: "Placed by", cell: (o) => <OriginTag origin={o.origin} /> },
    {
      key: "reason",
      header: "Reason",
      cell: (o) => <span className="block max-w-64 truncate text-muted" title={o.rejection_reason ?? ""}>{o.rejection_reason ?? ""}</span>,
    },
    { key: "id", header: "Order ID", cell: (o) => <span className="text-xs text-faint">{o.id}</span> },
    {
      key: "actions",
      header: "",
      essential: true,
      align: "right",
      cell: (o) =>
        o.status === "OPEN" || o.status === "PARTIALLY_FILLED" ? (
          <span className="inline-flex gap-1" onClick={(e) => e.stopPropagation()}>
            {o.order_type !== "MARKET" ? (
              <Button size="sm" tone="ghost" onClick={() => setModifying(o)}>
                Modify
              </Button>
            ) : null}
            <Button size="sm" tone="ghost" className="hover:!text-down" onClick={() => cancel(o)}>
              Cancel
            </Button>
          </span>
        ) : null,
    },
  ];
  const { shown, menu } = useColumns(tableId, columns);

  return (
    <>
      <TableTools>{menu}</TableTools>
      <DataTable
        columns={shown}
        rows={orders}
        rowKey={(o) => o.id}
        onRowClick={onSelect}
        empty={<Empty title={emptyTitle}>{emptyBody}</Empty>}
      />
      {modifying ? <ModifyDialog order={modifying} onClose={() => setModifying(null)} /> : null}
    </>
  );
}

function ModifyDialog({ order, onClose }: { order: Order; onClose: () => void }) {
  const toast = useToast();
  const [qty, setQty] = useState(order.quantity);
  const [limit, setLimit] = useState(order.limit_price ?? "");
  const [trigger, setTrigger] = useState(order.trigger_price ?? "");
  const [busy, setBusy] = useState(false);
  const hasLimit = order.order_type === "LIMIT" || order.order_type === "STOP_LIMIT";
  const hasTrigger = order.order_type === "STOP" || order.order_type === "STOP_LIMIT";

  async function save() {
    setBusy(true);
    try {
      await Api.modifyOrder(order.id, {
        quantity: qty !== order.quantity ? qty : undefined,
        limit_price: hasLimit && limit !== order.limit_price ? limit : undefined,
        trigger_price: hasTrigger && trigger !== order.trigger_price ? trigger : undefined,
      });
      toast({ tone: "neutral", title: `Modified ${order.symbol} order` });
      notifyTradingChanged();
      onClose();
    } catch (e) {
      toast({ tone: "danger", title: "Couldn't modify", body: (e as Error).message });
      setBusy(false);
    }
  }

  return (
    <ConfirmDialog open title={`Modify ${order.side === "BUY" ? "buy" : "sell"} ${order.symbol}`} confirmLabel="Save changes" busy={busy} onConfirm={save} onCancel={onClose}>
      <div className="mt-3 grid gap-3 text-text">
        <Field label="Quantity">
          <Input inputMode="decimal" value={qty} onChange={(e) => setQty(e.target.value)} />
        </Field>
        {hasLimit ? (
          <Field label="Limit price">
            <Input inputMode="decimal" value={limit} onChange={(e) => setLimit(e.target.value)} suffix="₹" />
          </Field>
        ) : null}
        {hasTrigger ? (
          <Field label="Trigger price">
            <Input inputMode="decimal" value={trigger} onChange={(e) => setTrigger(e.target.value)} suffix="₹" />
          </Field>
        ) : null}
        <p className="text-xs text-faint">The change is checked against your risk limits again before it reaches the broker.</p>
      </div>
    </ConfirmDialog>
  );
}

/* --------------------------------------------------------------------- Trades */

export function TradesTable({ trades }: { trades: Execution[] | undefined }) {
  const columns: Column<Execution>[] = [
    { key: "time", header: "Time", cell: (t) => <span className="text-muted">{time(t.executed_at)}</span> },
    { key: "side", header: "Side", cell: (t) => <SideTag side={t.side} /> },
    { key: "symbol", header: "Stock", cell: (t) => <span className="font-semibold">{t.symbol}</span> },
    { key: "qty", header: "Qty", align: "right", cell: (t) => fmtQty(t.quantity) },
    { key: "price", header: "Price", align: "right", cell: (t) => fmtPrice(t.price) },
    { key: "value", header: "Value", align: "right", cell: (t) => money(num(t.price) * num(t.quantity)) },
  ];
  return (
    <DataTable
      columns={columns}
      rows={trades}
      rowKey={(t) => t.id}
      empty={<Empty title="No trades yet">Every fill appears here, including partial fills.</Empty>}
    />
  );
}
