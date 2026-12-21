"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { Api, ApiError } from "@/lib/api";
import { fmtPrice, fmtQty, money, nseOpen, num } from "@/lib/format";
import { notifyTradingChanged } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { OrderType, Portfolio, Product, Quote, Side } from "@/lib/types";

import { Button, ConfirmDialog, cx, Field, Input, PillGroup, useToast } from "../ui";

const TYPES: { value: OrderType; label: string }[] = [
  { value: "MARKET", label: "Market" },
  { value: "LIMIT", label: "Limit" },
  { value: "STOP", label: "Stop" },
  { value: "STOP_LIMIT", label: "Stop-limit" },
];

const HELP: Record<OrderType, string> = {
  MARKET: "Fills straight away at the best available price.",
  LIMIT: "Fills only at your price or better. It waits if the market isn't there yet.",
  STOP: "Waits until the price reaches the trigger, then becomes a market order.",
  STOP_LIMIT: "Waits for the trigger, then becomes a limit order at your price.",
};

/** A fresh idempotency key: if the same order is sent twice (double click, retry), the broker places it once. */
const newClientId = () => `web-${crypto.randomUUID().replaceAll("-", "").slice(0, 20)}`;

export function OrderTicket({
  symbol,
  quote,
  portfolio,
  side,
  onSideChange,
  focusSignal = 0,
}: {
  symbol: string;
  quote: Quote | undefined;
  portfolio: Portfolio | undefined;
  side: Side;
  onSideChange: (s: Side) => void;
  /** Bumped by the B/S hotkeys: select the quantity so the user can type straight away. */
  focusSignal?: number;
}) {
  const toast = useToast();
  const { mode } = useSession();
  const live = mode === "live";
  // FYERS' API takes orders only during the session (no after-market orders).
  const closed = live && !nseOpen();
  const [product, setProduct] = useState<Product>("CNC");
  const [confirming, setConfirming] = useState(false);
  const [type, setType] = useState<OrderType>("MARKET");
  const [qty, setQty] = useState("1");
  const [limit, setLimit] = useState("");
  const [trigger, setTrigger] = useState("");
  const [advanced, setAdvanced] = useState(false);
  const [clientId, setClientId] = useState(newClientId);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const needsLimit = type === "LIMIT" || type === "STOP_LIMIT";
  const needsTrigger = type === "STOP" || type === "STOP_LIMIT";

  // Start the price fields at the current price once per stock and order type, without
  // overwriting anything the user types afterwards.
  const prefilled = useRef("");
  useEffect(() => {
    const key = `${symbol}:${type}`;
    if (prefilled.current === key || !quote || quote.symbol !== symbol) return;
    prefilled.current = key;
    setLimit(quote.last);
    setTrigger(quote.last);
  }, [quote, symbol, type]);
  useEffect(() => setError(null), [symbol]);
  const qtyRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (focusSignal) qtyRef.current?.select();
  }, [focusSignal]);

  const holding = portfolio?.positions.find((p) => p.symbol === symbol);
  const refPrice = needsLimit ? num(limit) : side === "BUY" ? num(quote?.ask) : num(quote?.bid);
  const estimate = num(qty) * refPrice;
  const available = num(portfolio?.available_funds);
  const short = side === "BUY" && Number.isFinite(estimate) && estimate > available;

  function submit(e: FormEvent) {
    e.preventDefault();
    // Real money: every live order is confirmed first. Paper orders go straight through.
    if (live) setConfirming(true);
    else void send();
  }

  async function send() {
    setConfirming(false);
    setBusy(true);
    setError(null);
    try {
      const o = await Api.placeOrder({
        symbol,
        side,
        order_type: type,
        quantity: qty,
        limit_price: needsLimit ? limit : undefined,
        trigger_price: needsTrigger ? trigger : undefined,
        client_order_id: clientId,
        product: live ? product : undefined,
      });
      const verb = side === "BUY" ? "Buy" : "Sell";
      if (o.status === "REJECTED") {
        setError(o.rejection_reason ?? "Rejected by the risk engine.");
        toast({ tone: "danger", title: `${verb} ${symbol} rejected`, body: o.rejection_reason ?? undefined });
      } else if (o.status === "FILLED") {
        toast({
          tone: side === "BUY" ? "up" : "down",
          title: `${side === "BUY" ? "Bought" : "Sold"} ${fmtQty(o.filled_quantity)} ${symbol}`,
          body: `at ₹${fmtPrice(o.average_price)}`,
        });
      } else {
        const terms = `${fmtQty(o.quantity)} ${symbol}, ${o.order_type.toLowerCase().replace("_", "-")}`;
        toast({
          tone: "neutral",
          title: live ? `${verb} order sent to FYERS` : `${verb} order placed`,
          body: live ? `${terms}. Klynt shows the fill when the exchange reports it.` : `${terms}. It's waiting for the price.`,
        });
      }
      notifyTradingChanged();
      setClientId(newClientId());
    } catch (err) {
      // 4xx means the order definitely wasn't placed: a fresh key is safe. On a network error
      // we keep the key, so pressing the button again can't create a duplicate.
      if (err instanceof ApiError) setClientId(newClientId());
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <PillGroup
        label="Side"
        className="w-full"
        value={side}
        onChange={onSideChange}
        options={[
          { value: "BUY", label: "Buy" },
          { value: "SELL", label: "Sell" },
        ]}
        tones={{ BUY: "key-buy", SELL: "key-sell" }}
      />

      <div>
        <PillGroup label="Order type" size="sm" className="w-full" value={type} onChange={setType} options={TYPES} />
        <p className="mt-2 min-h-[2.5em] text-xs leading-snug text-faint">{HELP[type]}</p>
      </div>

      {live ? (
        <PillGroup
          label="Product"
          size="sm"
          className="w-full"
          value={product}
          onChange={setProduct}
          options={[
            { value: "CNC", label: "Delivery" },
            { value: "INTRADAY", label: "Intraday" },
          ]}
        />
      ) : null}

      <Field label="Quantity" hint={holding ? `You hold ${fmtQty(holding.quantity)}` : undefined}>
        <Input
          ref={qtyRef}
          inputMode="numeric"
          value={qty}
          onChange={(e) => setQty(e.target.value.replace(/[^\d.]/g, ""))}
          suffix="shares"
          aria-invalid={!(num(qty) > 0)}
        />
      </Field>

      {needsTrigger ? (
        <Field label="Trigger price">
          <Input inputMode="decimal" value={trigger} onChange={(e) => setTrigger(e.target.value.replace(/[^\d.]/g, ""))} suffix="₹" />
        </Field>
      ) : null}
      {needsLimit ? (
        <Field label="Limit price">
          <Input inputMode="decimal" value={limit} onChange={(e) => setLimit(e.target.value.replace(/[^\d.]/g, ""))} suffix="₹" />
        </Field>
      ) : null}

      <dl className="grid grid-cols-2 gap-y-1.5 rounded-2xl layer-well px-4 py-3 text-[0.8125rem]">
        <dt className="text-muted">{type === "MARKET" ? "Approx. value" : "Order value"}</dt>
        <dd className={cx("text-right font-semibold", short && "text-down")}>{Number.isFinite(estimate) ? money(estimate) : "—"}</dd>
        <dt className="text-muted">Available</dt>
        <dd className="text-right">{money(available)}</dd>
        <dt className="text-muted">Bid / Ask</dt>
        <dd className="text-right">
          {fmtPrice(quote?.bid)} <span className="text-faint">/</span> {fmtPrice(quote?.ask)}
        </dd>
      </dl>

      <div>
        <button
          type="button"
          onClick={() => setAdvanced((a) => !a)}
          aria-expanded={advanced}
          className="rounded-full text-[0.8125rem] font-semibold text-muted hover:text-text"
        >
          Advanced <span aria-hidden className="text-faint">{advanced ? "▴" : "▾"}</span>
        </button>
        {advanced ? (
          <div className="mt-3 flex flex-col gap-3">
            <Field label="Client order ID" hint="Prevents duplicates">
              <Input value={clientId} onChange={(e) => setClientId(e.target.value)} spellCheck={false} />
            </Field>
            <p className="text-xs leading-snug text-faint">
              Sending the same ID twice places the order only once. A new ID is generated after each order.
            </p>
          </div>
        ) : null}
      </div>

      {error ? (
        <p role="alert" className="rounded-2xl bg-danger/12 px-4 py-2.5 text-sm text-danger">
          {error}
        </p>
      ) : null}

      {closed ? (
        <p className="rounded-2xl layer-well px-4 py-2.5 text-sm text-muted">
          The market is closed. FYERS takes orders through its API from 9:15 to 3:30 on trading days.
        </p>
      ) : live ? (
        <p className="text-xs leading-snug text-danger">
          Live: this order goes to your FYERS account with real money. Practise in{" "}
          <Link href="/brokers" className="font-semibold underline underline-offset-2">paper mode</Link>.
        </p>
      ) : null}

      <Button
        type="submit"
        size="lg"
        tone={side === "BUY" ? "buy" : "sell"}
        busy={busy}
        disabled={closed || !(num(qty) > 0)}
      >
        {side === "BUY" ? "Buy" : "Sell"} {num(qty) > 0 ? fmtQty(qty) : ""} {symbol}
      </Button>

      <ConfirmDialog
        open={confirming}
        title={`${side === "BUY" ? "Buy" : "Sell"} ${fmtQty(qty)} ${symbol} with real money?`}
        confirmLabel={`Place ${side === "BUY" ? "buy" : "sell"} order`}
        tone={side === "BUY" ? "buy" : "sell"}
        busy={busy}
        onConfirm={() => void send()}
        onCancel={() => setConfirming(false)}
      >
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
          <dt>Order</dt>
          <dd className="font-medium text-text">
            {TYPES.find((t) => t.value === type)?.label}
            {needsTrigger ? `, trigger ₹${fmtPrice(trigger)}` : ""}
            {needsLimit ? `, limit ₹${fmtPrice(limit)}` : ""}
          </dd>
          <dt>Product</dt>
          <dd className="font-medium text-text">{product === "CNC" ? "Delivery (keeps the shares)" : "Intraday (closed today)"}</dd>
          <dt>Approx. value</dt>
          <dd className="font-medium text-text">{Number.isFinite(estimate) ? money(estimate) : "—"}</dd>
        </dl>
        <p className="mt-3">It goes to FYERS and the exchange straight away.</p>
      </ConfirmDialog>
    </form>
  );
}
