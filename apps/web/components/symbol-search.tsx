"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";

import { Api } from "@/lib/api";
import { useDismiss } from "@/lib/hooks";
import type { Instrument } from "@/lib/types";

import { cx } from "./ui";

let cache: Promise<Instrument[]> | null = null;
/** The instrument list is small and rarely changes: load it once per page load. */
export function loadInstruments() {
  cache ??= Api.instruments("", 100).catch((e) => {
    cache = null;
    throw e;
  });
  return cache;
}

export function useInstruments() {
  const [list, setList] = useState<Instrument[]>([]);
  useEffect(() => {
    loadInstruments().then(setList, () => undefined);
  }, []);
  return list;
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
  const all = useInstruments();
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();
  useDismiss(open, () => setOpen(false), box);

  const results = useMemo(() => {
    const needle = q.trim().toUpperCase();
    return all
      .filter((i) => !exclude.includes(i.symbol))
      .filter((i) => !needle || i.symbol.includes(needle) || i.name.toUpperCase().includes(needle))
      .sort((a, b) => Number(b.symbol.startsWith(needle)) - Number(a.symbol.startsWith(needle)))
      .slice(0, 8);
  }, [all, q, exclude]);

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
      <div className="flex h-9 items-center gap-2 rounded-full bg-sunken px-3.5 focus-within:ring-2 focus-within:ring-accent">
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
          className="absolute top-full right-0 left-0 z-40 mt-2 rounded-2xl border border-line bg-raised p-1.5 shadow-[var(--shadow)]"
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
              <span className="min-w-0">
                <span className="text-sm font-semibold">{i.symbol}</span>
                <span className="ml-2 truncate text-xs text-muted">{i.name}</span>
              </span>
              <span className="text-[0.7rem] text-faint">{i.exchange}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
