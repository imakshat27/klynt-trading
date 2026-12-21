"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";

import { Api } from "@/lib/api";
import { useDismiss } from "@/lib/hooks";
import type { Instrument } from "@/lib/types";

import { cx } from "./ui";

// Names and details of stocks already looked up, so a symbol is fetched once per page load.
const known = new Map<string, Instrument>();
const pending = new Set<string>();

/** Details (name, exchange) for the given symbols, fetched on first use. */
export function useInstrumentsFor(symbols: string[]): Map<string, Instrument> {
  const [, bump] = useState(0);
  const key = symbols.join(",");
  useEffect(() => {
    const missing = key.split(",").filter((s) => s && !known.has(s) && !pending.has(s));
    if (!missing.length) return;
    missing.forEach((s) => pending.add(s));
    Api.instruments("", missing.length, missing)
      .then((rows) => rows.forEach((i) => known.set(i.symbol, i)))
      .catch(() => undefined)
      .finally(() => {
        missing.forEach((s) => pending.delete(s));
        bump((n) => n + 1);
      });
  }, [key]);
  return known;
}

/** Ask the server as the user types: live mode has a couple of thousand stocks. */
function useSearch(q: string, open: boolean, count: number): Instrument[] {
  const [results, setResults] = useState<Instrument[]>([]);
  useEffect(() => {
    if (!open) return;
    let stale = false;
    const t = setTimeout(
      () => {
        Api.instruments(q.trim(), count).then(
          (rows) => {
            if (stale) return;
            rows.forEach((i) => known.set(i.symbol, i));
            setResults(rows);
          },
          () => undefined,
        );
      },
      q ? 150 : 0, // wait for a pause in typing
    );
    return () => {
      stale = true; // an older, slower answer must not replace a newer one
      clearTimeout(t);
    };
  }, [q, open, count]);
  return results;
}

/**
 * Type-ahead symbol picker (a combobox). Arrow keys move, Enter picks, Escape closes.
 * Pressing "/" anywhere focuses the one marked `hotkey`.
 */
export function SymbolSearch({
  onPick,
  placeholder = "Search stocks",
  hotkey,
  exclude = [],
  className,
}: {
  onPick: (i: Instrument) => void;
  placeholder?: string;
  hotkey?: boolean;
  exclude?: string[];
  className?: string;
}) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const found = useSearch(q, open, 8 + exclude.length);
  const [active, setActive] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();
  useDismiss(open, () => setOpen(false), box);

  // The server ranks the matches; only drop the ones already in the list.
  const results = useMemo(() => found.filter((i) => !exclude.includes(i.symbol)).slice(0, 8), [found, exclude]);

  useEffect(() => {
    if (!hotkey) return;
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName) && !t.isContentEditable) {
        e.preventDefault();
        input.current?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [hotkey]);

  function pick(i: Instrument) {
    onPick(i);
    setQ("");
    setOpen(false);
    input.current?.blur();
  }

  return (
    <div ref={box} className={cx("relative", className)}>
      <div className="flex h-9 items-center gap-2 rounded-full layer-well px-3.5 focus-within:shadow-[var(--shadow-well),0_0_0_1.5px_var(--text-faint)]">
        <svg viewBox="0 0 16 16" aria-hidden className="size-3.5 shrink-0 text-faint">
          <circle cx="7" cy="7" r="4.75" fill="none" stroke="currentColor" strokeWidth="1.6" />
          <path d="m10.5 10.5 3 3" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
        </svg>
        <input
          ref={input}
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={open && results[active] ? `${listId}-${active}` : undefined}
          value={q}
          placeholder={placeholder}
          onChange={(e) => {
            setQ(e.target.value);
            setActive(0);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") (e.preventDefault(), setActive((a) => Math.min(a + 1, results.length - 1)));
            if (e.key === "ArrowUp") (e.preventDefault(), setActive((a) => Math.max(a - 1, 0)));
            if (e.key === "Enter" && results[active]) (e.preventDefault(), pick(results[active]));
            if (e.key === "Escape") (setOpen(false), input.current?.blur());
          }}
          className="w-full min-w-0 bg-transparent text-sm outline-none focus-visible:outline-none placeholder:text-faint"
        />
        {hotkey && !q ? (
          <kbd className="hidden rounded-md border border-line px-1.5 text-[0.7rem] text-faint lg:inline">/</kbd>
        ) : null}
      </div>
      {open && results.length ? (
        <ul
          id={listId}
          role="listbox"
          className="absolute top-full right-0 left-0 z-40 mt-2 rounded-2xl layer-float p-1.5"
        >
          {results.map((i, n) => (
            <li
              key={i.id}
              id={`${listId}-${n}`}
              role="option"
              aria-selected={n === active}
              onMouseDown={(e) => (e.preventDefault(), pick(i))}
              onMouseEnter={() => setActive(n)}
              className={cx(
                "flex cursor-pointer items-center justify-between gap-3 rounded-full px-3 py-2",
                n === active && "bg-accent-soft",
              )}
            >
              <span className="flex min-w-0 items-baseline gap-2">
                <span className="shrink-0 text-sm font-semibold">{i.symbol}</span>
                <span className="truncate text-xs text-muted">{i.name}</span>
              </span>
              <span className="shrink-0 text-[0.7rem] text-faint">{i.exchange}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
