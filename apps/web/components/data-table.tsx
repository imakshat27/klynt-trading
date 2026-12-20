"use client";

import type { ReactNode } from "react";

import { useStoredState } from "@/lib/prefs";

import { Button, cx, Menu, MenuItem, MenuLabel } from "./ui";

export type Column<T> = {
  key: string;
  header: string;
  cell: (row: T) => ReactNode;
  align?: "left" | "right";
  /** Shown by default. Columns without it are available from the Columns menu. */
  essential?: boolean;
};

/**
 * Friendly by default, Kite-dense on demand: only essential columns show until the user adds
 * more from the Columns menu. The choice is remembered per table (`id`) in this browser.
 */
export function useColumns<T>(id: string, columns: Column<T>[]) {
  const [visible, setVisible] = useStoredState<string[]>(
    `klynt.columns.${id}`,
    columns.filter((c) => c.essential).map((c) => c.key),
  );
  const shown = columns.filter((c) => visible.includes(c.key));
  const menu = (
    <Menu
      label="Visible columns"
      trigger={({ open, toggle }) => (
        <Button size="sm" tone="ghost" onClick={toggle} aria-expanded={open}>
          Columns
          <span aria-hidden className="text-faint">▾</span>
        </Button>
      )}
    >
      {() => (
        <>
          <MenuLabel>Show columns</MenuLabel>
          {columns.map((c) => (
            <MenuItem
              key={c.key}
              checked={visible.includes(c.key)}
              onSelect={() =>
                setVisible(visible.includes(c.key) ? visible.filter((k) => k !== c.key) : [...visible, c.key])
              }
            >
              {c.header}
            </MenuItem>
          ))}
          <div className="mt-1 flex gap-1 border-t border-line-soft px-1 pt-2">
            <Button size="sm" tone="ghost" onClick={() => setVisible(columns.map((c) => c.key))}>
              Show all
            </Button>
            <Button
              size="sm"
              tone="ghost"
              onClick={() => setVisible(columns.filter((c) => c.essential).map((c) => c.key))}
            >
              Essentials
            </Button>
          </div>
        </>
      )}
    </Menu>
  );
  return { shown, menu };
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  empty,
  onRowClick,
  rowClassName,
}: {
  columns: Column<T>[];
  rows: T[] | undefined;
  rowKey: (row: T) => string;
  empty: ReactNode;
  onRowClick?: (row: T) => void;
  rowClassName?: (row: T) => string | undefined;
}) {
  if (rows === undefined) {
    return <div className="h-24 animate-pulse rounded-xl bg-sunken/60" aria-label="Loading" />;
  }
  if (!rows.length) return <>{empty}</>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-[length:var(--text-row)]">
        <thead>
          <tr className="text-left text-xs text-faint">
            {columns.map((c) => (
              <th
                key={c.key}
                scope="col"
                className={cx("px-[var(--cell-x)] pb-2 font-medium whitespace-nowrap", c.align === "right" && "text-right")}
              >
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr
              key={rowKey(r)}
              onClick={onRowClick ? () => onRowClick(r) : undefined}
              className={cx(
                "border-t border-line-soft",
                onRowClick && "cursor-pointer hover:bg-accent-soft/60",
                rowClassName?.(r),
              )}
            >
              {columns.map((c) => (
                <td
                  key={c.key}
                  className={cx("px-[var(--cell-x)] py-[var(--row-y)] whitespace-nowrap", c.align === "right" && "text-right")}
                >
                  {c.cell(r)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
