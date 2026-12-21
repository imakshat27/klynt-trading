"use client";

import {
  createContext,
  forwardRef,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
} from "react";

import { cx } from "@/lib/cx";
import { useDismiss } from "@/lib/hooks";

export { cx };

/* ------------------------------------------------------------------ Button (always a pill) */

type Tone = "primary" | "buy" | "sell" | "ghost" | "outline" | "danger" | "danger-solid";
type Size = "sm" | "md" | "lg";

const toneClass: Record<Tone, string> = {
  primary: "bg-accent text-accent-ink shadow-[inset_0_1px_0_#ffffff33,0_6px_16px_-8px_#00000080] hover:bg-accent-strong",
  buy: "key-buy hover:brightness-105 active:translate-y-px",
  sell: "key-sell hover:brightness-105 active:translate-y-px",
  ghost: "text-muted hover:text-text hover:bg-accent-soft",
  outline: "layer-lift text-text hover:text-accent-strong",
  danger: "border border-danger/60 text-danger hover:bg-danger hover:text-white",
  "danger-solid": "bg-danger text-white hover:brightness-110",
};
const sizeClass: Record<Size, string> = {
  sm: "h-8 px-3.5 text-[0.8125rem] gap-1.5",
  md: "h-10 px-5 text-sm gap-2",
  lg: "h-12 px-6 text-[0.95rem] gap-2",
};

export const Button = forwardRef<
  HTMLButtonElement,
  ButtonHTMLAttributes<HTMLButtonElement> & { tone?: Tone; size?: Size; busy?: boolean }
>(function Button({ tone = "outline", size = "md", busy, className, children, disabled, ...rest }, ref) {
  return (
    <button
      ref={ref}
      className={cx(
        "inline-flex shrink-0 select-none items-center justify-center rounded-full font-semibold whitespace-nowrap",
        "transition-[background,color,border-color,filter] duration-150 disabled:cursor-not-allowed disabled:opacity-45",
        toneClass[tone],
        sizeClass[size],
        className,
      )}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...rest}
    >
      {busy ? <Spinner /> : null}
      {children}
    </button>
  );
});

export function Spinner() {
  return (
    <span
      aria-hidden
      className="size-3.5 animate-spin rounded-full border-2 border-current border-r-transparent opacity-80"
    />
  );
}

/* ------------------------------------------------------- PillGroup (segmented choice) */

export function PillGroup<T extends string | number>({
  options,
  value,
  onChange,
  label,
  size = "md",
  tones,
  className,
}: {
  options: { value: T; label: ReactNode }[];
  value: T;
  onChange: (v: T) => void;
  label: string;
  size?: "sm" | "md";
  /** Optional per-value selected colour, e.g. Buy=up, Sell=down. */
  tones?: Partial<Record<string, string>>;
  className?: string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const index = options.findIndex((o) => o.value === value);
  const move = (dir: number) => {
    const next = (index + dir + options.length) % options.length;
    onChange(options[next].value);
    refs.current[next]?.focus();
  };
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className={cx("inline-flex rounded-full layer-well p-1", className)}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight" || e.key === "ArrowDown") (e.preventDefault(), move(1));
        if (e.key === "ArrowLeft" || e.key === "ArrowUp") (e.preventDefault(), move(-1));
      }}
    >
      {options.map((o, i) => {
        const selected = o.value === value;
        return (
          <button
            key={String(o.value)}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="radio"
            aria-checked={selected}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(o.value)}
            className={cx(
              "flex-1 rounded-full font-semibold whitespace-nowrap transition-colors duration-150",
              size === "sm" ? "h-7 px-3 text-xs" : "h-8 px-4 text-[0.8125rem]",
              selected
                ? (tones?.[String(o.value)] ?? "layer-lift text-text")
                : "text-muted hover:text-text",
            )}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

/* ---------------------------------------------------------------------- Panel & Tag */

export function Panel({
  title,
  actions,
  children,
  className,
  bodyClassName,
}: {
  title?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  return (
    <section className={cx("flex min-w-0 flex-col rounded-panel layer-deck", className)}>
      {(title || actions) && (
        <header className="flex min-h-12 items-center justify-between gap-3 px-[var(--panel-pad)] pt-3">
          {title ? <h2 className="text-[0.95rem] font-semibold tracking-tight">{title}</h2> : <span />}
          {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
        </header>
      )}
      <div className={cx("min-h-0 flex-1", bodyClassName ?? "p-[var(--panel-pad)]")}>{children}</div>
    </section>
  );
}

type TagTone = "neutral" | "up" | "down" | "accent" | "paper" | "danger";
const tagTone: Record<TagTone, string> = {
  neutral: "bg-accent-soft text-muted",
  up: "bg-up-soft text-up",
  down: "bg-down-soft text-down",
  accent: "bg-accent-soft text-accent-strong",
  paper: "bg-paper-soft text-paper",
  danger: "bg-danger/15 text-danger",
};

export function Tag({ tone = "neutral", children, className }: { tone?: TagTone; children: ReactNode; className?: string }) {
  return (
    <span
      className={cx(
        "inline-flex h-6 items-center gap-1 rounded-full px-2.5 text-xs font-semibold whitespace-nowrap",
        tagTone[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

/* ---------------------------------------------------------------------- Inputs */

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & { suffix?: ReactNode }>(
  function Input({ className, suffix, ...rest }, ref) {
    return (
      <div
        className={cx(
          "flex h-11 items-center gap-2 rounded-field layer-well px-3.5",
          "focus-within:shadow-[var(--shadow-well),0_0_0_1.5px_var(--text-faint)]",
          className,
        )}
      >
        <input
          ref={ref}
          className="w-full min-w-0 bg-transparent text-[0.95rem] outline-none focus-visible:outline-none placeholder:text-faint"
          {...rest}
        />
        {suffix ? <span className="shrink-0 text-sm text-faint">{suffix}</span> : null}
      </div>
    );
  },
);

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  // Wrapping the input in <label> associates them without ids.
  return (
    <label className="flex flex-col gap-1.5">
      <span className="flex items-baseline justify-between text-[0.8125rem] font-medium text-muted">
        {label}
        {hint ? <span className="text-xs font-normal text-faint">{hint}</span> : null}
      </span>
      {children}
    </label>
  );
}

/* ---------------------------------------------------------------------- Menu (dropdown) */

export function Menu({
  trigger,
  children,
  align = "end",
  label,
}: {
  trigger: (props: { open: boolean; toggle: () => void }) => ReactNode;
  children: (close: () => void) => ReactNode;
  align?: "start" | "end";
  label: string;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, close, ref);
  return (
    <div ref={ref} className="relative">
      {trigger({ open, toggle: () => setOpen((o) => !o) })}
      {open ? (
        <div
          role="menu"
          aria-label={label}
          className={cx(
            "absolute top-full z-40 mt-2 min-w-56 rounded-2xl layer-float p-2",
            align === "end" ? "right-0" : "left-0",
          )}
        >
          {children(close)}
        </div>
      ) : null}
    </div>
  );
}

export function MenuLabel({ children }: { children: ReactNode }) {
  return <div className="px-3 pt-2 pb-1 text-xs font-medium text-faint">{children}</div>;
}

export function MenuItem({
  children,
  onSelect,
  checked,
  tone,
}: {
  children: ReactNode;
  onSelect: () => void;
  checked?: boolean;
  tone?: "danger";
}) {
  return (
    <button
      type="button"
      role={checked === undefined ? "menuitem" : "menuitemcheckbox"}
      aria-checked={checked}
      onClick={onSelect}
      className={cx(
        "flex w-full items-center justify-between gap-6 rounded-full px-3 py-2 text-left text-sm hover:bg-accent-soft",
        tone === "danger" ? "text-danger" : "text-text",
      )}
    >
      <span>{children}</span>
      {checked !== undefined ? (
        <span
          aria-hidden
          className={cx(
            "grid size-4 place-items-center rounded-full border text-[0.6rem]",
            checked ? "border-accent bg-accent text-accent-ink" : "border-line",
          )}
        >
          {checked ? "✓" : ""}
        </span>
      ) : null}
    </button>
  );
}

/* ---------------------------------------------------------------- Confirm dialog */

export function ConfirmDialog({
  open,
  title,
  children,
  confirmLabel,
  tone = "primary",
  busy,
  confirmDisabled,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  children: ReactNode;
  confirmLabel: string;
  tone?: Tone;
  busy?: boolean;
  /** e.g. until the user has typed a confirmation word */
  confirmDisabled?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      onCancel={(e) => {
        e.preventDefault();
        onCancel();
      }}
      className="m-auto w-[min(28rem,calc(100vw-2rem))] rounded-3xl layer-float p-6 text-text backdrop:bg-black/45 backdrop:backdrop-blur-[3px]"
    >
      <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
      <div className="mt-2 text-sm leading-relaxed text-muted">{children}</div>
      <div className="mt-6 flex justify-end gap-2">
        {/* type="button": a dialog inside a <form> must not submit that form */}
        <Button type="button" tone="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="button" tone={tone} onClick={onConfirm} busy={busy} disabled={confirmDisabled} autoFocus={!confirmDisabled}>
          {confirmLabel}
        </Button>
      </div>
    </dialog>
  );
}

/* ---------------------------------------------------------------------- Toasts */

type Toast = { id: number; tone: "up" | "down" | "neutral" | "danger"; title: string; body?: string };
const ToastContext = createContext<(t: Omit<Toast, "id">) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((t: Omit<Toast, "id">) => {
    const id = Date.now() + Math.random();
    setToasts((all) => [...all.slice(-3), { ...t, id }]);
    setTimeout(() => setToasts((all) => all.filter((x) => x.id !== id)), t.tone === "danger" ? 9000 : 5000);
  }, []);
  const bar: Record<Toast["tone"], string> = {
    up: "bg-up",
    down: "bg-down",
    neutral: "bg-muted",
    danger: "bg-danger",
  };
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed right-4 bottom-4 z-50 flex w-[min(24rem,calc(100vw-2rem))] flex-col gap-2">
        {toasts.map((t) => (
          <div
            key={t.id}
            className="pointer-events-auto flex gap-3 overflow-hidden rounded-2xl layer-float p-3.5 pr-4 animate-in fade-in slide-in-from-bottom-2"
          >
            <span aria-hidden className={cx("w-1 shrink-0 rounded-full", bar[t.tone])} />
            <div className="min-w-0">
              <p className="text-sm font-semibold">{t.title}</p>
              {t.body ? <p className="mt-0.5 text-[0.8125rem] leading-snug text-muted">{t.body}</p> : null}
            </div>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export const useToast = () => useContext(ToastContext);

/* ------------------------------------------------------------------- Empty state */

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-1 px-6 py-10 text-center">
      <p className="text-sm font-semibold">{title}</p>
      {children ? <div className="max-w-xs text-[0.8125rem] text-muted">{children}</div> : null}
    </div>
  );
}
