"use client";

import { useEffect, useState, type FormEvent, type ReactNode } from "react";

import { PageHeader } from "@/components/app-shell";
import { DataTable, type Column } from "@/components/data-table";
import { Button, ConfirmDialog, cx, Empty, Field, Input, Panel, PillGroup, Tag, useToast } from "@/components/ui";
import { Api, ApiError } from "@/lib/api";
import { dateTime, fmtPrice, fmtQty, money, signedMoney, time, trend } from "@/lib/format";
import { usePoll } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Brokers, FyersAccount, FyersStatus } from "@/lib/types";

const STATUS: Record<FyersStatus, { label: string; tone: "neutral" | "up" | "paper" | "danger" }> = {
  not_configured: { label: "Not set up", tone: "neutral" },
  needs_login: { label: "Logged out", tone: "paper" },
  expired: { label: "Login expired", tone: "paper" },
  connected: { label: "Connected", tone: "up" },
};

export default function BrokersPage() {
  const toast = useToast();
  const brokers = usePoll(Api.brokers, 30_000);
  const fyers = brokers.data?.fyers;

  // FYERS sends the browser back to /brokers?fyers=connected|error. Say what happened once, then
  // tidy the address bar so a reload doesn't repeat the message.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const outcome = params.get("fyers");
    if (!outcome) return;
    if (outcome === "connected") {
      toast({ tone: "neutral", title: "FYERS connected", body: "Your funds, holdings and positions are below." });
    } else {
      toast({ tone: "danger", title: "FYERS login didn't finish", body: params.get("reason") ?? "Try logging in again." });
    }
    window.history.replaceState(null, "", "/brokers");
  }, [toast]);

  return (
    <>
      <PageHeader title="Brokers" />
      <div className="grid gap-[var(--gap)] xl:grid-cols-[26rem_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-[var(--gap)]">
          <ModeCard brokers={brokers.data} />
          <FyersCard fyers={fyers} onChange={brokers.refresh} />
        </div>
        <div className="flex min-w-0 flex-col gap-[var(--gap)]">
          {fyers?.status === "connected" ? (
            <FyersAccountView onExpired={brokers.refresh} />
          ) : (
            <HowItWorks redirectUri={fyers?.redirect_uri} />
          )}
        </div>
      </div>
    </>
  );
}

/* ------------------------------------------------------------------ Mode */

/**
 * Paper or live, side by side. Going live needs a logged-in FYERS account and the word LIVE typed
 * in; going back to paper is one click. The page reloads after a switch so nothing on screen mixes
 * simulated and real prices.
 */
function ModeCard({ brokers }: { brokers: Brokers | undefined }) {
  const toast = useToast();
  const { health } = useSession();
  const [asking, setAsking] = useState(false);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);

  if (!brokers) return <Panel title="Trading mode"><div className="h-24 animate-pulse rounded-xl bg-sunken/60" /></Panel>;

  const live = brokers.connections.some((c) => c.broker === "fyers" && c.is_default);
  const canGoLive = brokers.fyers.status === "connected";
  const feed = health?.market_feed;

  async function switchTo(mode: "paper" | "live") {
    setBusy(true);
    try {
      await Api.setMode(mode, mode === "live" ? typed : undefined);
      window.location.reload();
    } catch (err) {
      toast({ tone: "danger", title: "Couldn't switch mode", body: (err as Error).message });
      setBusy(false);
    }
  }

  return (
    <Panel title="Trading mode" actions={live ? <Tag tone="danger">Live</Tag> : <Tag tone="paper">Paper</Tag>}>
      <div className="flex flex-col gap-4">
        <PillGroup
          label="Trading mode"
          className="w-full"
          value={live ? "live" : "paper"}
          tones={{ paper: "bg-paper-soft text-paper", live: "bg-danger text-white" }}
          options={[
            { value: "paper", label: "Paper" },
            { value: "live", label: "Live" },
          ]}
          onChange={(v) => {
            if (v === "paper" && live) void switchTo("paper");
            if (v === "live" && !live) {
              if (canGoLive) {
                setTyped("");
                setAsking(true);
              } else {
                toast({ tone: "neutral", title: "Log in to FYERS first", body: "Live mode shows your real FYERS account." });
              }
            }
          }}
        />
        {live ? (
          <p className="text-sm text-muted">
            Real prices, your real FYERS account and real orders. Klynt asks you to confirm every order before
            it goes to FYERS.
            {feed?.poll_seconds ? (
              <>
                {" "}Prices update about every {Math.round(feed.poll_seconds)} seconds, paced so FYERS&apos; daily
                allowance lasts the whole session ({feed.requests_used_today?.toLocaleString("en-IN")} of{" "}
                {feed.daily_limit?.toLocaleString("en-IN")} requests used today).
              </>
            ) : null}
          </p>
        ) : (
          <p className="text-sm text-muted">
            Practice money and simulated prices. Every order you place in Klynt goes here, so nothing you do can
            touch real money.
          </p>
        )}
      </div>

      <ConfirmDialog
        open={asking}
        title="Switch to live?"
        confirmLabel="Switch to live"
        tone="danger-solid"
        busy={busy}
        confirmDisabled={typed.trim() !== "LIVE"}
        onConfirm={() => switchTo("live")}
        onCancel={() => setAsking(false)}
      >
        <p>
          Orders you place in Klynt will go to your FYERS account with real money, and you&apos;ll see real
          prices, funds, holdings and positions. Your paper account is kept, and you can switch back any time.
        </p>
        <div className="mt-4">
          <Field label="Type LIVE to confirm">
            <Input value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus spellCheck={false} autoComplete="off" />
          </Field>
        </div>
      </ConfirmDialog>
    </Panel>
  );
}

/* ------------------------------------------------------------------ FYERS */

function FyersCard({ fyers, onChange }: { fyers: Brokers["fyers"] | undefined; onChange: () => Promise<void> }) {
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState<null | "login" | "logout" | "remove">(null);
  const [confirmRemove, setConfirmRemove] = useState(false);

  if (!fyers) return <Panel title="FYERS"><div className="h-24 animate-pulse rounded-xl bg-sunken/60" /></Panel>;

  const status = STATUS[fyers.status];
  const showForm = editing || fyers.status === "not_configured";

  async function login() {
    setBusy("login");
    try {
      const { url } = await Api.fyersLogin();
      window.location.assign(url); // off to FYERS; it sends the browser back to /brokers
    } catch (err) {
      toast({ tone: "danger", title: "Couldn't start the FYERS login", body: (err as Error).message });
      setBusy(null);
    }
  }

  async function run(kind: "logout" | "remove") {
    setBusy(kind);
    try {
      await (kind === "logout" ? Api.fyersLogout() : Api.removeFyers());
      await onChange();
      toast({ tone: "neutral", title: kind === "logout" ? "Logged out of FYERS" : "FYERS removed" });
    } catch (err) {
      toast({ tone: "danger", title: "That didn't work", body: (err as Error).message });
    } finally {
      setBusy(null);
      setConfirmRemove(false);
    }
  }

  return (
    <Panel title="FYERS" actions={<Tag tone={status.tone}>{status.label}</Tag>}>
      {showForm ? (
        <KeysForm
          fyers={fyers}
          onSaved={async () => {
            setEditing(false);
            await onChange();
          }}
          onCancel={fyers.status === "not_configured" ? undefined : () => setEditing(false)}
        />
      ) : (
        <div className="flex flex-col gap-4">
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
            <dt className="text-faint">App ID</dt>
            <dd className="font-medium tabular-nums">{fyers.app_id}</dd>
            {fyers.status === "connected" ? (
              <>
                <dt className="text-faint">Account</dt>
                <dd className="font-medium">{fyers.connected_as ?? "—"}</dd>
                <dt className="text-faint">Login ends</dt>
                <dd className="font-medium">{fyers.token_expires_at ? dateTime(fyers.token_expires_at) : "—"}</dd>
              </>
            ) : null}
          </dl>

          {fyers.status === "connected" ? (
            <p className="text-sm text-muted">FYERS ends every API login at 6:30 in the morning, so you log in once each day.</p>
          ) : (
            <p className="text-sm text-muted">
              {fyers.status === "expired"
                ? "Today's FYERS login has ended. Log in again to see your account."
                : "Log in on FYERS' own page. Klynt never sees your FYERS password or PIN."}
            </p>
          )}

          <div className="flex flex-wrap gap-2">
            {fyers.status === "connected" ? (
              <Button tone="outline" size="sm" busy={busy === "logout"} onClick={() => run("logout")}>
                Log out of FYERS
              </Button>
            ) : (
              <Button tone="primary" busy={busy === "login"} onClick={login}>
                Log in to FYERS
              </Button>
            )}
            <Button tone="ghost" size="sm" onClick={() => setEditing(true)}>
              Change keys
            </Button>
            <Button tone="ghost" size="sm" className="text-danger hover:text-danger" onClick={() => setConfirmRemove(true)}>
              Remove
            </Button>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={confirmRemove}
        title="Remove FYERS?"
        confirmLabel="Remove FYERS"
        tone="danger-solid"
        busy={busy === "remove"}
        onConfirm={() => run("remove")}
        onCancel={() => setConfirmRemove(false)}
      >
        Klynt logs out of FYERS and deletes the saved App ID and Secret Key. Your FYERS account itself isn&apos;t
        affected.
      </ConfirmDialog>
    </Panel>
  );
}

function KeysForm({
  fyers,
  onSaved,
  onCancel,
}: {
  fyers: Brokers["fyers"];
  onSaved: () => Promise<void>;
  onCancel?: () => void;
}) {
  const toast = useToast();
  const [appId, setAppId] = useState(fyers.app_id ?? "");
  const [secret, setSecret] = useState("");
  const [saving, setSaving] = useState(false);

  async function save(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await Api.saveFyers(appId.trim(), secret.trim());
      setSecret("");
      toast({ tone: "neutral", title: "FYERS keys saved", body: "Next, log in to FYERS." });
      await onSaved();
    } catch (err) {
      toast({ tone: "danger", title: "Couldn't save the keys", body: (err as Error).message });
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={save} className="flex flex-col gap-4">
      <Field label="App ID" hint="ends in -200">
        <Input value={appId} onChange={(e) => setAppId(e.target.value)} placeholder="ABC123XYZ-200" autoComplete="off" spellCheck={false} required />
      </Field>
      <Field label="Secret Key" hint="stored encrypted">
        <Input type="password" value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="off" spellCheck={false} required />
      </Field>
      <div className="flex gap-2">
        <Button tone="primary" type="submit" busy={saving} disabled={!appId.trim() || !secret.trim()}>
          Save keys
        </Button>
        {onCancel ? (
          <Button tone="ghost" type="button" onClick={onCancel}>
            Cancel
          </Button>
        ) : null}
      </div>
    </form>
  );
}

function RedirectUrl({ url }: { url: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="mt-2 rounded-field layer-well py-2 pr-2 pl-3 text-sm text-text">
      <div className="flex items-center gap-2">
        <code className="min-w-0 flex-1 truncate font-medium" title={url}>
          {url}
        </code>
        <Button
          size="sm"
          tone="outline"
          type="button"
          onClick={async () => {
            await navigator.clipboard.writeText(url);
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          }}
        >
          {copied ? "Copied" : "Copy"}
        </Button>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ Account (read-only) */

type Holding = FyersAccount["holdings"][number];
type Position = FyersAccount["positions"][number];

const pnl = (v: string) => <span className={cx("tabular-nums", trend(v) === "up" && "text-up", trend(v) === "down" && "text-down")}>{signedMoney(v)}</span>;

const HOLDING_COLUMNS: Column<Holding>[] = [
  { key: "symbol", header: "Stock", essential: true, cell: (h) => <span className="font-semibold">{h.symbol}</span> },
  { key: "qty", header: "Qty", align: "right", essential: true, cell: (h) => fmtQty(h.quantity) },
  { key: "avg", header: "Avg. cost", align: "right", essential: true, cell: (h) => fmtPrice(h.average_price) },
  { key: "ltp", header: "Last", align: "right", essential: true, cell: (h) => fmtPrice(h.last_price) },
  { key: "value", header: "Value", align: "right", cell: (h) => money(h.market_value) },
  { key: "pnl", header: "P&L", align: "right", essential: true, cell: (h) => pnl(h.pnl) },
];

const POSITION_COLUMNS: Column<Position>[] = [
  { key: "symbol", header: "Instrument", essential: true, cell: (p) => <span className="font-semibold">{p.symbol}</span> },
  { key: "product", header: "Product", essential: true, cell: (p) => <span className="text-muted">{p.product ?? "—"}</span> },
  { key: "qty", header: "Qty", align: "right", essential: true, cell: (p) => fmtQty(p.quantity) },
  { key: "avg", header: "Avg.", align: "right", essential: true, cell: (p) => fmtPrice(p.average_price) },
  { key: "ltp", header: "Last", align: "right", essential: true, cell: (p) => fmtPrice(p.last_price) },
  { key: "pnl", header: "P&L", align: "right", essential: true, cell: (p) => pnl(p.pnl) },
];

function FyersAccountView({ onExpired }: { onExpired: () => Promise<void> }) {
  // 15 s keeps well inside FYERS' limits (3 calls per refresh; the server also caches for 5 s).
  const account = usePoll(Api.fyersAccount, 15_000);
  const a = account.data;
  const expired = account.error instanceof ApiError && account.error.status === 409;

  useEffect(() => {
    if (expired) void onExpired();
  }, [expired, onExpired]);

  if (account.error && !expired) {
    return (
      <Panel title="Your FYERS account">
        <Empty title="Couldn't load your FYERS account">{account.error.message}</Empty>
      </Panel>
    );
  }

  return (
    <>
      <section className="rounded-panel layer-deck p-[var(--panel-pad)]">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-[0.95rem] font-semibold tracking-tight">Your FYERS account</h2>
          <span className="text-xs text-faint">{a ? `Updated ${time(a.fetched_at)} · view only` : "Loading…"}</span>
        </div>
        <div className="mt-3 grid grid-cols-2 gap-2 rounded-field layer-well p-2 sm:grid-cols-4">
          <Figure label="Available">{a?.funds ? money(a.funds.available) : "—"}</Figure>
          <Figure label="Used margin">{a?.funds ? money(a.funds.utilized) : "—"}</Figure>
          <Figure label="Holdings value">{a ? money(a.holdings_value) : "—"}</Figure>
          <Figure label="Holdings P&L">{a ? pnl(a.holdings_pnl) : "—"}</Figure>
        </div>
        {a?.unavailable.funds ? <Missing what="Funds" reason={a.unavailable.funds} /> : null}
      </section>

      <Panel title="Holdings" actions={a ? <span className="text-xs text-faint">{a.holdings.length} stocks</span> : null}>
        {a?.unavailable.holdings ? (
          <Missing what="Holdings" reason={a.unavailable.holdings} />
        ) : (
          <DataTable
            columns={HOLDING_COLUMNS}
            rows={a?.holdings}
            rowKey={(h) => `${h.exchange}:${h.symbol}`}
            empty={<Empty title="No holdings">Stocks you buy for delivery on FYERS appear here.</Empty>}
          />
        )}
      </Panel>

      <Panel title="Today's positions" actions={a ? pnl(a.positions_pnl) : null}>
        {a?.unavailable.positions ? (
          <Missing what="Positions" reason={a.unavailable.positions} />
        ) : (
          <DataTable
            columns={POSITION_COLUMNS}
            rows={a?.positions}
            rowKey={(p) => `${p.exchange}:${p.symbol}:${p.product}`}
            empty={<Empty title="No positions today">Intraday and F&O trades you take on FYERS today appear here.</Empty>}
          />
        )}
      </Panel>
    </>
  );
}

/** One part of the account FYERS didn't return this time. The rest still shows. */
function Missing({ what, reason }: { what: string; reason: string }) {
  return (
    <p role="status" className="mb-3 rounded-field bg-paper-soft px-3 py-2 text-sm text-paper">
      {what} didn&apos;t load from FYERS just now: {reason}. Klynt tries again in a few seconds.
    </p>
  );
}

function Figure({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="rounded-xl px-3 py-2">
      <div className="text-xs text-faint">{label}</div>
      <div className="mt-0.5 text-[1.05rem] font-semibold tabular-nums">{children}</div>
    </div>
  );
}

/* ------------------------------------------------------------------ Explainer */

function HowItWorks({ redirectUri }: { redirectUri: string | undefined }) {
  return (
    <Panel title="Connecting FYERS">
      <ol className="flex list-decimal flex-col gap-2.5 pl-5 text-sm text-muted marker:text-faint">
        <li>
          In the FYERS API dashboard, open your app and set its Redirect URL to exactly this:
          {redirectUri ? <RedirectUrl url={redirectUri} /> : null}
        </li>
        <li>Copy the App ID and Secret Key from that app into the form, then save.</li>
        <li>Choose Log in to FYERS and sign in on FYERS&apos; page. You come straight back here.</li>
      </ol>
      <p className="mt-4 text-sm text-muted">
        Klynt then shows your real funds, holdings and today&apos;s positions, view only. Orders keep going to paper
        trading, and paper trading keeps its simulated prices: FYERS&apos; API terms don&apos;t allow its market data to
        be used for practice trading.
      </p>
    </Panel>
  );
}
