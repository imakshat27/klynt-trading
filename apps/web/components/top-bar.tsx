"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";

import { Api } from "@/lib/api";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

import { Logo } from "./logo";
import { SymbolSearch } from "./symbol-search";
import { Button, ConfirmDialog, cx, Menu, MenuItem, MenuLabel, Tag, useToast } from "./ui";

const TABS = [
  { href: "/overview", label: "Overview" },
  { href: "/terminal", label: "Terminal" },
  { href: "/orders", label: "Orders" },
  { href: "/portfolio", label: "Portfolio" },
  { href: "/risk", label: "Risk" },
  { href: "/activity", label: "Activity" },
];

export function TopBar() {
  const pathname = usePathname();
  const router = useRouter();
  const toast = useToast();
  const { me, mode, emergencyStop, refreshHealth } = useSession();
  const { theme, setTheme, density, setDensity } = usePrefs();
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
      <header className="sticky top-0 z-30 border-b border-line-soft bg-bg/85 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-[1800px] items-center gap-4 px-4 lg:px-6">
          <Link href="/overview" className="flex items-center gap-2.5 rounded-full pr-2" aria-label="Klynt overview">
            <Logo />
            <span className="text-lg font-bold tracking-tight">Klynt</span>
          </Link>

          <nav aria-label="Main" className="hidden flex-1 items-center gap-1 overflow-x-auto md:flex">
            {TABS.map((t) => {
              const active = pathname === t.href || pathname.startsWith(`${t.href}/`);
              return (
                <Link
                  key={t.href}
                  href={t.href}
                  aria-current={active ? "page" : undefined}
                  className={cx(
                    "rounded-full px-4 py-2 text-sm font-semibold transition-colors",
                    active ? "bg-accent-soft text-accent-strong" : "text-muted hover:text-text",
                  )}
                >
                  {t.label}
                </Link>
              );
            })}
          </nav>

          <div className="ml-auto flex items-center gap-2">
            <SymbolSearch
              hotkey
              className="hidden w-56 xl:block"
              onPick={(i) => router.push(`/terminal?s=${encodeURIComponent(i.symbol)}`)}
            />
            <Button
              size="sm"
              tone="ghost"
              className="size-9 !px-0"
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
                  <span className="grid size-6 place-items-center rounded-full bg-accent-soft text-xs font-bold text-accent-strong">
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
                      </MenuItem>
                    ))}
                    <div className="my-1 border-t border-line-soft" />
                  </div>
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
