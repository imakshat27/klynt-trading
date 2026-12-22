"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";

import { Api } from "@/lib/api";
import { money } from "@/lib/format";
import { useTradingPoll } from "@/lib/hooks";
import { useStreamStatus } from "@/lib/quotes";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

import { Logo } from "./logo";
import { Pnl } from "./market";
import { SymbolSearch } from "./symbol-search";
import { Button, ConfirmDialog, cx, Menu, MenuItem, MenuLabel, Tag, useToast } from "./ui";

const TABS: { href: string; label: string; also?: string }[] = [
  { href: "/overview", label: "Overview" },
  { href: "/terminal", label: "Terminal" },
  { href: "/orders", label: "Orders" },
  { href: "/portfolio", label: "Portfolio" },
  { href: "/strategies", label: "Strategies", also: "/backtest" },
  { href: "/risk", label: "Risk" },
  { href: "/activity", label: "Activity" },
];

export function TopBar() {
  const pathname = usePathname();
  const router = useRouter();
  const toast = useToast();
  const { me, mode, emergencyStop, refreshHealth } = useSession();
  const { theme, setTheme, density, setDensity } = usePrefs();
  const suggestions = useTradingPoll(Api.suggestions, 60_000);
  const waiting = suggestions.data?.filter((s) => s.state === "open").length ?? 0;
  const [confirmStop, setConfirmStop] = useState(false);
  const [busy, setBusy] = useState(false);

  async function engageStop() {
    setBusy(true);
    try {
      const r = await Api.emergencyStop(true);
      toast({
        tone: "danger",
        title: "Emergency stop engaged",
        body: `Automated orders are blocked. ${r.cancelled.length} pending automated order${r.cancelled.length === 1 ? "" : "s"} cancelled.`,
      });
      await refreshHealth();
    } catch (e) {
      toast({ tone: "danger", title: "Couldn't engage the stop", body: (e as Error).message });
    } finally {
      setBusy(false);
      setConfirmStop(false);
    }
  }

  async function logout() {
    await Api.logout().catch(() => undefined);
    router.replace("/");
  }

  return (
    <>
      {/* Paper mode: an amber stripe across the very top of every screen. Live will be red. */}
      <div
        aria-hidden
        className={cx("h-1 w-full", mode === "paper" ? "bg-paper" : "bg-danger")}
      />
      <header className="sticky top-0 z-30 bg-bg/70 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-[1800px] items-center gap-3 px-4 lg:px-6">
          <Link href="/overview" className="flex items-center gap-2.5 rounded-full pr-2" aria-label="Klynt overview">
            <Logo />
            <span className="text-lg font-bold tracking-tight">Klynt</span>
          </Link>

          {/* Navigation is a groove with the current page raised out of it. */}
          <nav aria-label="Main" className="hidden items-center gap-0.5 overflow-x-auto rounded-full layer-well p-1 md:flex">
            {TABS.map((t) => {
              const active = pathname === t.href || pathname === t.also || pathname.startsWith(`${t.href}/`);
              return (
                <Link
                  key={t.href}
                  href={t.href}
                  aria-current={active ? "page" : undefined}
                  className={cx(
                    "rounded-full px-3 py-1.5 text-[0.8125rem] 2xl:px-3.5 font-semibold whitespace-nowrap transition-colors",
                    active ? "layer-lift text-text" : "text-muted hover:text-text",
                  )}
                >
                  {t.label}
                  {t.href === "/strategies" && waiting ? <Waiting count={waiting} /> : null}
                </Link>
              );
            })}
          </nav>

          <AccountStrip />

          <div className="ml-auto flex items-center gap-2">
            <SymbolSearch
              hotkey
              className="hidden w-40 min-[1360px]:block 2xl:w-56"
              onPick={(i) => router.push(`/terminal?s=${encodeURIComponent(i.symbol)}`)}
            />
            <Button
              size="sm"
              tone="ghost"
              className="size-9 !px-0 max-2xl:hidden" // the View menu has it too
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
              aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              title={theme === "dark" ? "Light theme" : "Dark theme"}
            >
              <span aria-hidden className="text-base">{theme === "dark" ? "☀" : "☾"}</span>
            </Button>

            <Menu
              label="View"
              trigger={({ open, toggle }) => (
                <Button size="sm" tone="ghost" onClick={toggle} aria-expanded={open} className="max-sm:hidden">
                  View <span aria-hidden className="text-faint">▾</span>
                </Button>
              )}
            >
              {(close) => (
                <>
                  <MenuLabel>Density</MenuLabel>
                  <MenuItem checked={density === "comfortable"} onSelect={() => (setDensity("comfortable"), close())}>
                    Comfortable
                  </MenuItem>
                  <MenuItem checked={density === "compact"} onSelect={() => (setDensity("compact"), close())}>
                    Compact
                  </MenuItem>
                  <MenuLabel>Theme</MenuLabel>
                  <MenuItem checked={theme === "dark"} onSelect={() => (setTheme("dark"), close())}>
                    Dark
                  </MenuItem>
                  <MenuItem checked={theme === "light"} onSelect={() => (setTheme("light"), close())}>
                    Light
                  </MenuItem>
                </>
              )}
            </Menu>

            <StreamDot />

            {mode === "paper" ? (
              <Tag tone="paper" className="max-sm:hidden">
                Paper
              </Tag>
            ) : (
              <Tag tone="danger">Live</Tag>
            )}

            <Menu
              label="Account"
              trigger={({ open, toggle }) => (
                <Button size="sm" tone="ghost" onClick={toggle} aria-expanded={open} className="max-w-48">
                  <span className="grid size-6 place-items-center rounded-full layer-lift text-xs font-bold">
                    {me.email[0]?.toUpperCase()}
                  </span>
                  <span className="hidden truncate lg:inline">{me.email.split("@")[0]}</span>
                </Button>
              )}
            >
              {(close) => (
                <>
                  <MenuLabel>{me.email}</MenuLabel>
                  <div className="md:hidden">
                    {TABS.map((t) => (
                      <MenuItem key={t.href} onSelect={() => (router.push(t.href), close())}>
                        {t.label}
                        {t.href === "/strategies" && waiting ? <Waiting count={waiting} /> : null}
                      </MenuItem>
                    ))}
                    <div className="my-1 border-t border-line-soft" />
                  </div>
                  <MenuItem onSelect={() => (router.push("/brokers"), close())}>Brokers</MenuItem>
                  <MenuItem onSelect={() => (router.push("/history"), close())}>Price history</MenuItem>
                  <div className="my-1 border-t border-line-soft" />
                  <MenuItem tone="danger" onSelect={logout}>
                    Log out
                  </MenuItem>
                </>
              )}
            </Menu>

            {emergencyStop ? (
              <Button size="sm" tone="danger-solid" onClick={() => router.push("/risk")}>
                Stopped
              </Button>
            ) : (
              <Button size="sm" tone="danger" onClick={() => setConfirmStop(true)}>
                <span aria-hidden className="size-2 rounded-[2px] bg-current" />
                Stop
              </Button>
            )}
          </div>
        </div>
      </header>

      {emergencyStop ? (
        <div role="alert" className="border-b border-danger/30 bg-danger/12">
          <div className="mx-auto flex max-w-[1800px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 text-sm lg:px-6">
            <p>
              <span className="font-semibold text-danger">Emergency stop is on.</span>{" "}
              <span className="text-muted">Strategies and agents can&apos;t place orders. Your manual orders still work.</span>
            </p>
            <Button size="sm" tone="outline" onClick={() => router.push("/risk")}>
              Review and release
            </Button>
          </div>
        </div>
      ) : null}

      <ConfirmDialog
        open={confirmStop}
        title="Engage emergency stop?"
        confirmLabel="Engage stop"
        tone="danger-solid"
        busy={busy}
        onConfirm={engageStop}
        onCancel={() => setConfirmStop(false)}
      >
        New orders from strategies and AI agents will be blocked, and their open orders cancelled. Your
        positions stay as they are, and you can still trade manually. You can release the stop from the
        Risk page.
      </ConfirmDialog>
    </>
  );
}

/** How many suggested orders need an answer. */
function Waiting({ count }: { count: number }) {
  return (
    <span
      aria-label={`${count} waiting for your approval`}
      className="ml-1.5 inline-grid h-[1.1rem] min-w-[1.1rem] place-items-center rounded-full bg-danger px-1 text-[0.6875rem] leading-none font-bold text-white"
    >
      {count}
    </span>
  );
}

/** Funds and today's P&L, visible from every screen, the two numbers a trader checks most. */
function AccountStrip() {
  const { data } = useTradingPoll(Api.portfolio, 3000);
  if (!data) return null;
  return (
    <dl className="ml-2 flex items-center gap-4 text-[0.8125rem] max-xl:hidden">
      <div className="flex items-baseline gap-1.5">
        <dt className="text-faint">Funds</dt>
        <dd className="font-semibold">{money(data.available_funds)}</dd>
      </div>
      <div className="flex items-baseline gap-1.5">
        <dt className="text-faint">Today</dt>
        <dd className="font-semibold">
          <Pnl value={data.day_pnl} />
        </dd>
      </div>
    </dl>
  );
}

/**
 * Connection light: green while prices stream live, amber while reconnecting, grey while the
 * app has fallen back to polling. Hover for what it means.
 */
function StreamDot() {
  const status = useStreamStatus();
  const label = {
    live: "Live: prices stream as they change",
    connecting: "Connecting to the live stream…",
    offline: "Stream offline: refreshing every second instead",
  }[status];
  return (
    <span title={label} aria-label={label} role="status" className="grid size-8 place-items-center max-sm:hidden">
      <span
        className={cx(
          "size-2 rounded-full",
          status === "live" ? "bg-up shadow-[0_0_0_3px_var(--up-soft)]" : status === "connecting" ? "animate-pulse bg-paper" : "bg-faint",
        )}
      />
    </span>
  );
}
