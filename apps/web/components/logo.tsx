import { cx } from "@/lib/cx";

export function Logo({ className }: { className?: string }) {
  // A rising pill crossing a level line: a price breaking out of its range.
  return (
    <svg viewBox="0 0 28 28" aria-hidden className={cx("size-7", className)}>
      <rect x="1" y="1" width="26" height="26" rx="9" fill="var(--accent)" />
      <rect x="7" y="13" width="14" height="2.2" rx="1.1" fill="var(--accent-ink)" opacity=".45" />
      <rect x="11.5" y="6" width="5" height="16" rx="2.5" fill="var(--accent-ink)" transform="rotate(30 14 14)" />
    </svg>
  );
}
