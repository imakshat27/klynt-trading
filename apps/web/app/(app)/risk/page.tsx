"use client";

import { useEffect, useState, type FormEvent } from "react";

import { PageHeader } from "@/components/app-shell";
import { Button, ConfirmDialog, cx, Empty, Field, Input, Panel, PillGroup, Tag, useToast } from "@/components/ui";
import { Api } from "@/lib/api";
import { ago, money, num } from "@/lib/format";
import { usePoll, useTradingPoll } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { RiskPolicy } from "@/lib/types";

/** Each limit with a plain-language explanation of what it protects against. */
const LIMITS: { key: keyof RiskPolicy; label: string; help: string; money?: boolean; suffix?: string }[] = [
  { key: "max_order_value", label: "Largest single order", help: "Stops fat-finger mistakes, like an extra zero.", money: true },
  { key: "max_order_quantity", label: "Most shares in one order", help: "A second fat-finger guard, by quantity.", suffix: "shares" },
  { key: "max_position_value", label: "Largest position in one stock", help: "Keeps you from putting too much into one name.", money: true },
  { key: "max_daily_loss", label: "Daily loss limit", help: "After this much loss today, new risk-adding orders are refused.", money: true },
  { key: "max_orders_per_day", label: "Orders per day", help: "Catches a strategy stuck in a loop.", suffix: "orders" },
  { key: "max_orders_per_minute", label: "Orders per minute", help: "Catches bursts of orders.", suffix: "orders" },
  { key: "max_price_deviation_pct", label: "Limit price distance", help: "Limit prices this far from the market are refused.", suffix: "%" },
  { key: "max_quote_age_seconds", label: "Oldest usable price", help: "Orders are refused if the latest price is older than this.", suffix: "sec" },
  { key: "duplicate_window_seconds", label: "Duplicate window", help: "The same order twice within this time is refused.", suffix: "sec" },
];

export default function RiskPage() {
  const toast = useToast();
  const { emergencyStop, refreshHealth } = useSession();
  const policy = usePoll(Api.risk, 10_000);
  const violations = usePoll(() => Api.violations(50), 5000);
  const portfolio = useTradingPoll(Api.portfolio, 5000);
  const orders = useTradingPoll(() => Api.orders(undefined, 500), 5000);
  const [form, setForm] = useState<Record<string, string>>({});
  const [marketHours, setMarketHours] = useState(true);
  const [saving, setSaving] = useState(false);
  const [confirm, setConfirm] = useState<"engage" | "release" | null>(null);
  const [stopping, setStopping] = useState(false);

  // Fill the form from the server once (not on every poll, or it would erase edits).
  const loaded = policy.data !== undefined;
  useEffect(() => {
    if (!policy.data) return;
    setForm(Object.fromEntries(LIMITS.map((l) => [l.key, String(policy.data![l.key])])));
    setMarketHours(policy.data.enforce_market_hours);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded]);

  const p = policy.data;
  const dirty = p && (LIMITS.some((l) => num(form[l.key]) !== num(p[l.key] as string)) || marketHours !== p.enforce_market_hours);

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!p) return;
    setSaving(true);
    try {
      const changes: Record<string, unknown> = {};
      for (const l of LIMITS) if (num(form[l.key]) !== num(p[l.key] as string)) changes[l.key] = form[l.key];
      if (marketHours !== p.enforce_market_hours) changes.enforce_market_hours = marketHours;
      await Api.updateRisk(changes as Partial<RiskPolicy>);
      await policy.refresh();
      toast({ tone: "neutral", title: "Risk limits saved", body: "They apply to the next order, manual or automated." });
    } catch (err) {
      toast({ tone: "danger", title: "Couldn't save the limits", body: (err as Error).message });
    } finally {
      setSaving(false);
    }
  }

  async function toggleStop() {
    setStopping(true);
    try {
      const engage = confirm === "engage";
      const r = await Api.emergencyStop(engage);
      toast(
        engage
          ? { tone: "danger", title: "Emergency stop engaged", body: `${r.cancelled.length} automated order(s) cancelled.` }
          : { tone: "neutral", title: "Emergency stop released", body: "Strategies and agents can place orders again." },
      );
      await Promise.all([refreshHealth(), policy.refresh()]);
    } catch (err) {
      toast({ tone: "danger", title: "That didn't work", body: (err as Error).message });
    } finally {
      setStopping(false);
      setConfirm(null);
    }
  }

  // Today's usage, measured from what the risk engine also counts.
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  const ordersToday = orders.data?.filter((o) => new Date(o.created_at).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" }) === today).length ?? 0;
  const lossToday = Math.max(0, -num(portfolio.data?.day_pnl));

  return (
    <>
      <PageHeader title="Risk" />

      <div className="grid gap-[var(--gap)] xl:grid-cols-[minmax(0,1fr)_26rem]">
        <div className="flex min-w-0 flex-col gap-[var(--gap)]">
          <section
            className={cx(
              "flex flex-wrap items-center justify-between gap-4 rounded-panel border p-[var(--panel-pad)]",
              emergencyStop ? "border-danger/40 bg-danger/10" : "border-line-soft bg-panel",
            )}
          >
            <div className="max-w-xl">
              <h2 className="flex items-center gap-2 text-[0.95rem] font-semibold">
                Emergency stop {emergencyStop ? <Tag tone="danger">On</Tag> : <Tag tone="up">Off</Tag>}
              </h2>
              <p className="mt-1 text-sm text-muted">
                {emergencyStop
                  ? "Strategies and AI agents are blocked from placing orders. Your manual orders still go through."
                  : "One switch that blocks every strategy and AI agent and cancels their open orders. It doesn't sell anything you hold."}
              </p>
            </div>
            {emergencyStop ? (
              <Button tone="outline" onClick={() => setConfirm("release")}>
                Release stop
              </Button>
            ) : (
              <Button tone="danger-solid" onClick={() => setConfirm("engage")}>
                Engage stop
              </Button>
            )}
          </section>

          <Panel title="Limits">
            {!p ? (
              <div className="h-64 animate-pulse rounded-xl bg-sunken/60" />
            ) : (
              <form onSubmit={save} className="flex flex-col gap-5">
                <div className="grid gap-x-6 gap-y-5 md:grid-cols-2">
                  {LIMITS.map((l) => (
                    <div key={l.key}>
                      <Field label={l.label}>
                        <Input
                          inputMode="decimal"
                          value={form[l.key] ?? ""}
                          onChange={(e) => setForm({ ...form, [l.key]: e.target.value.replace(/[^\d.]/g, "") })}
                          suffix={l.money ? "₹" : l.suffix}
                        />
                      </Field>
                      <p className="mt-1.5 text-xs text-faint">{l.help}</p>
                    </div>
                  ))}
                  <div>
                    <span className="mb-1.5 block text-[0.8125rem] font-medium text-muted">Trade only in market hours</span>
                    <PillGroup
                      label="Trade only in market hours"
                      value={marketHours ? "on" : "off"}
                      onChange={(v) => setMarketHours(v === "on")}
                      options={[
                        { value: "on", label: "On" },
                        { value: "off", label: "Off" },
                      ]}
                    />
                    <p className="mt-1.5 text-xs text-faint">NSE hours, 9:15 to 15:30 IST, Monday to Friday. Turn off to practise anytime on paper.</p>
                  </div>
                </div>
                <div className="flex items-center justify-end gap-3 border-t border-line-soft pt-4">
                  {dirty ? <span className="text-sm text-muted">Unsaved changes</span> : null}
                  <Button type="submit" tone="primary" busy={saving} disabled={!dirty}>
                    Save limits
                  </Button>
                </div>
              </form>
            )}
          </Panel>
        </div>

        <div className="flex flex-col gap-[var(--gap)]">
          <Panel title="Used today">
            <div className="flex flex-col gap-5">
              <Usage label="Loss" used={lossToday} limit={num(p?.max_daily_loss)} format={money} />
              <Usage label="Orders" used={ordersToday} limit={num(p?.max_orders_per_day)} format={(n) => String(n)} />
            </div>
          </Panel>

          <Panel title="Recent blocks">
            {violations.data === undefined ? (
              <div className="h-24 animate-pulse rounded-xl bg-sunken/60" />
            ) : violations.data.length ? (
              <ul className="flex flex-col gap-2">
                {violations.data.map((v) => (
                  <li key={v.id} className="rounded-2xl bg-sunken px-4 py-2.5 text-sm">
                    <div className="flex items-center justify-between gap-3">
                      <span className="font-semibold capitalize">{v.rule.replaceAll("_", " ")}</span>
                      <span className="text-xs text-faint">{ago(v.created_at)}</span>
                    </div>
                    <p className="mt-0.5 text-muted">{v.detail}</p>
                  </li>
                ))}
              </ul>
            ) : (
              <Empty title="Nothing blocked">When a limit refuses an order, the reason appears here.</Empty>
            )}
          </Panel>
        </div>
      </div>

      <ConfirmDialog
        open={confirm !== null}
        title={confirm === "engage" ? "Engage emergency stop?" : "Release emergency stop?"}
        confirmLabel={confirm === "engage" ? "Engage stop" : "Release stop"}
        tone={confirm === "engage" ? "danger-solid" : "primary"}
        busy={stopping}
        onConfirm={toggleStop}
        onCancel={() => setConfirm(null)}
      >
        {confirm === "engage"
          ? "Strategies and AI agents will be blocked and their open orders cancelled. Your positions stay as they are."
          : "Strategies and AI agents will be able to place orders again, within your limits."}
      </ConfirmDialog>
    </>
  );
}

function Usage({ label, used, limit, format }: { label: string; used: number; limit: number; format: (n: number) => string }) {
  const pct = limit > 0 ? Math.min(100, (used / limit) * 100) : 0;
  const tone = pct >= 90 ? "bg-down" : pct >= 60 ? "bg-paper" : "bg-accent";
  return (
    <div>
      <div className="mb-2 flex items-baseline justify-between text-sm">
        <span className="font-medium">{label}</span>
        <span className="text-muted">
          <span className="font-semibold text-text">{format(used)}</span> of {Number.isFinite(limit) ? format(limit) : "—"}
        </span>
      </div>
      <div
        className="h-2 overflow-hidden rounded-full bg-sunken"
        role="meter"
        aria-label={`${label} used today`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(pct)}
      >
        <div className={cx("h-full rounded-full transition-[width] duration-500", tone)} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
