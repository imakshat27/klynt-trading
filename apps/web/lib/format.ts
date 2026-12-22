/** Display formatting. Converts API decimal strings to numbers for display only. */

const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2 });
const inrWhole = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const inrCompact = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  notation: "compact",
  maximumFractionDigits: 2,
});
const plain = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
const price = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pct = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: "always" });
const timeIst = new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
const dateTimeIst = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

export const num = (v: string | number | null | undefined): number => (v === null || v === undefined ? NaN : Number(v));

export const money = (v: string | number | null | undefined) => (Number.isFinite(num(v)) ? inr.format(num(v)) : "—");
export const moneyWhole = (v: string | number | null | undefined) => (Number.isFinite(num(v)) ? inrWhole.format(num(v)) : "—");
export const moneyCompact = (v: string | number | null | undefined) =>
  Number.isFinite(num(v)) ? inrCompact.format(num(v)) : "—";
export const fmtPrice = (v: string | number | null | undefined) => (Number.isFinite(num(v)) ? price.format(num(v)) : "—");
export const fmtQty = (v: string | number | null | undefined) => (Number.isFinite(num(v)) ? plain.format(num(v)) : "—");
export const fmtPct = (v: number) => (Number.isFinite(v) ? `${pct.format(v)}%` : "—");

/** Signed money: +₹1,234.50 / −₹980.00 (a true minus sign). */
export const signedMoney = (v: string | number | null | undefined) => {
  const n = num(v);
  if (!Number.isFinite(n)) return "—";
  return `${n > 0 ? "+" : n < 0 ? "−" : ""}${inr.format(Math.abs(n))}`;
};

export const trend = (v: string | number | null | undefined): "up" | "down" | "flat" => {
  const n = num(v);
  return n > 0 ? "up" : n < 0 ? "down" : "flat";
};

const dayFmt = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" });
/** A trading date such as "2026-12-18", which has no time or time zone. */
export const fmtDay = (iso: string | null | undefined) => (iso ? dayFmt.format(new Date(`${iso}T00:00:00`)) : "—");
const share = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 1 });
/** A percentage that isn't a change, such as a win rate: "58%", no sign. */
export const plainPct = (v: number | null | undefined) =>
  v === null || v === undefined || !Number.isFinite(v) ? "—" : `${share.format(v)}%`;
export const time = (iso: string) => timeIst.format(new Date(iso));
export const dateTime = (iso: string) => dateTimeIst.format(new Date(iso));

const units: [Intl.RelativeTimeFormatUnit, number][] = [
  ["day", 86400],
  ["hour", 3600],
  ["minute", 60],
  ["second", 1],
];
const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
export const ago = (iso: string) => {
  const s = (new Date(iso).getTime() - Date.now()) / 1000;
  for (const [unit, size] of units) if (Math.abs(s) >= size || unit === "second") return rtf.format(Math.round(s / size), unit);
  return "";
};

/** Human labels for API enums. */
export const ORDER_TYPE_LABEL = { MARKET: "Market", LIMIT: "Limit", STOP: "Stop", STOP_LIMIT: "Stop-limit" } as const;
export const STATUS_LABEL: Record<string, string> = {
  PENDING_RISK: "Checking",
  REJECTED: "Rejected",
  SUBMITTING: "Sending",
  UNKNOWN: "Unconfirmed",
  OPEN: "Open",
  PARTIALLY_FILLED: "Part filled",
  FILLED: "Filled",
  CANCELLED: "Cancelled",
};
export const ORIGIN_LABEL: Record<string, string> = {
  manual: "You",
  strategy: "Strategy",
  agent: "AI agent",
  external: "Broker app",
};

/** NSE's regular session: Monday to Friday, 9:15 to 15:30 IST. Exchange holidays aren't modelled. */
export function nseOpen(at: Date = new Date()): boolean {
  const ist = new Date(at.getTime() + 330 * 60_000); // IST is UTC+5:30, no daylight saving
  const minutes = ist.getUTCHours() * 60 + ist.getUTCMinutes();
  const day = ist.getUTCDay();
  return day >= 1 && day <= 5 && minutes >= 9 * 60 + 15 && minutes <= 15 * 60 + 30;
}
