/**
 * Every request to the Klynt API goes through `api()`. Authentication is the HttpOnly session
 * cookie the API sets at login: the browser attaches it automatically and scripts can't read
 * it. All requests are same-origin (/api/...): Caddy routes them in production, and Next.js
 * rewrites them to the local API in development.
 */

import type {
  AuditEvent,
  Backtest,
  BacktestDetail,
  BacktestInput,
  Brokers,
  Candle,
  DailyBar,
  Execution,
  FyersAccount,
  HistoryImportJob,
  Instrument,
  Me,
  Order,
  OrderDetail,
  OrderInput,
  Portfolio,
  Position,
  PriceHistory,
  Quote,
  RiskPolicy,
  RiskViolation,
  OrderSuggestion,
  StrategyRun,
  StrategyRunDetail,
  StrategyRunInput,
  StrategyTemplate,
  SuggestionPreview,
  SuggestionResult,
  SystemHealth,
  Watchlist,
} from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly retryAfter?: number,
  ) {
    super(message);
  }
}

/** FastAPI errors are {detail: string} or {detail: [{msg, loc}]} for validation failures. */
function describe(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    return detail
      .map((d: { msg?: string; loc?: unknown[] }) => {
        const field = Array.isArray(d.loc) ? d.loc.filter((x) => x !== "body").join(".") : "";
        return field ? `${field}: ${d.msg}` : d.msg;
      })
      .join("; ");
  }
  return `Request failed (${status})`;
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init;
  const res = await fetch(`/api${path}`, {
    credentials: "same-origin",
    cache: "no-store",
    ...rest,
    headers: { ...(json !== undefined ? { "content-type": "application/json" } : {}), ...headers },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const retry = Number(res.headers.get("retry-after")) || undefined;
    throw new ApiError(res.status, describe(body, res.status), retry);
  }
  return body as T;
}

const v1 = "/v1";

export const Api = {
  setupStatus: () => api<{ needs_setup: boolean }>(`${v1}/setup/status`),
  setup: (body: { email: string; password: string; setup_token?: string; workspace_name?: string }) =>
    api(`${v1}/setup`, { method: "POST", json: body }),
  login: (email: string, password: string) => api(`${v1}/auth/login`, { method: "POST", json: { email, password } }),
  logout: () => api<void>(`${v1}/auth/logout`, { method: "POST" }),
  me: () => api<Me>(`${v1}/auth/me`),

  instruments: (q = "", limit = 20, symbols: string[] = []) =>
    api<Instrument[]>(`${v1}/instruments?${new URLSearchParams({ q, limit: String(limit), symbols: symbols.join(",") })}`),
  quotes: (symbols: string[]) =>
    api<Quote[]>(`${v1}/market/quotes?${new URLSearchParams({ symbols: symbols.join(",") })}`),
  candles: (symbol: string, interval: number, limit = 300) =>
    api<Candle[]>(`${v1}/market/candles?${new URLSearchParams({ symbol, interval: String(interval), limit: String(limit) })}`),

  watchlists: () => api<Watchlist[]>(`${v1}/watchlists`),
  createWatchlist: (name: string, symbols: string[]) =>
    api<Watchlist>(`${v1}/watchlists`, { method: "POST", json: { name, symbols } }),
  updateWatchlist: (id: string, name: string, symbols: string[]) =>
    api<Watchlist>(`${v1}/watchlists/${id}`, { method: "PUT", json: { name, symbols } }),

  orders: (status?: string, limit = 200) =>
    api<Order[]>(`${v1}/orders?${new URLSearchParams({ limit: String(limit), ...(status ? { status } : {}) })}`),
  order: (id: string) => api<OrderDetail>(`${v1}/orders/${id}`),
  placeOrder: (body: OrderInput) => api<Order>(`${v1}/orders`, { method: "POST", json: body }),
  modifyOrder: (id: string, changes: { quantity?: string; limit_price?: string; trigger_price?: string }) =>
    api<Order>(`${v1}/orders/${id}`, { method: "PATCH", json: changes }),
  cancelOrder: (id: string) => api<Order>(`${v1}/orders/${id}/cancel`, { method: "POST" }),
  closePosition: (symbol: string) => api<Order>(`${v1}/positions/${symbol}/close`, { method: "POST" }),

  executions: (limit = 100) => api<Execution[]>(`${v1}/executions?limit=${limit}`),

  portfolio: () => api<Portfolio>(`${v1}/portfolio`),
  positions: () => api<Position[]>(`${v1}/positions`),

  risk: () => api<RiskPolicy>(`${v1}/risk`),
  updateRisk: (changes: Partial<RiskPolicy>) => api<RiskPolicy>(`${v1}/risk`, { method: "PATCH", json: changes }),
  emergencyStop: (engaged: boolean) =>
    api<{ engaged: boolean; cancelled: string[]; failed: { order_id: string; error: string }[] }>(
      `${v1}/risk/emergency-stop`,
      { method: "POST", json: { engaged } },
    ),
  violations: (limit = 50) => api<RiskViolation[]>(`${v1}/risk/violations?limit=${limit}`),

  audit: (params: { action?: string; limit?: number } = {}) =>
    api<AuditEvent[]>(
      `${v1}/audit?${new URLSearchParams({ limit: String(params.limit ?? 200), ...(params.action ? { action: params.action } : {}) })}`,
    ),
  auditVerify: () => api<{ intact: boolean; first_broken_seq: number | null }>(`${v1}/audit/verify`),
  health: () => api<SystemHealth>(`${v1}/system/health`),

  brokers: () => api<Brokers>(`${v1}/brokers`),
  saveFyers: (app_id: string, secret: string) =>
    api<Brokers["fyers"]>(`${v1}/brokers/fyers`, { method: "PUT", json: { app_id, secret } }),
  fyersLogin: () => api<{ url: string }>(`${v1}/brokers/fyers/login`, { method: "POST" }),
  fyersLogout: () => api<void>(`${v1}/brokers/fyers/logout`, { method: "POST" }),
  removeFyers: () => api<void>(`${v1}/brokers/fyers`, { method: "DELETE" }),
  fyersAccount: () => api<FyersAccount>(`${v1}/brokers/fyers/account`),
  setMode: (mode: "paper" | "live", confirm?: string) =>
    api<{ mode: "paper" | "live"; connection_id: string }>(`${v1}/brokers/mode`, { method: "POST", json: { mode, confirm } }),

  priceHistory: () => api<PriceHistory>(`${v1}/history`),
  importHistory: (years: number) => api<PriceHistory>(`${v1}/history/import`, { method: "POST", json: { years } }),
  stopHistoryImport: () => api<HistoryImportJob>(`${v1}/history/import/stop`, { method: "POST" }),
  dailyBars: (symbol: string) => api<DailyBar[]>(`${v1}/history/bars?${new URLSearchParams({ symbol, adjusted: "true" })}`),
  storedSymbols: (q: string) => api<string[]>(`${v1}/history/symbols?${new URLSearchParams({ q })}`),

  strategyTemplates: () => api<StrategyTemplate[]>(`${v1}/strategies/templates`),
  runBacktest: (body: BacktestInput) => api<BacktestDetail>(`${v1}/backtests`, { method: "POST", json: body }),
  backtests: (limit = 20) => api<Backtest[]>(`${v1}/backtests?limit=${limit}`),
  backtest: (id: string) => api<BacktestDetail>(`${v1}/backtests/${id}`),
  strategyRuns: () => api<StrategyRun[]>(`${v1}/strategies/runs`),
  strategyRun: (id: string) => api<StrategyRunDetail>(`${v1}/strategies/runs/${id}`),
  startStrategy: (body: StrategyRunInput) => api<StrategyRunDetail>(`${v1}/strategies/runs`, { method: "POST", json: body }),
  controlStrategy: (id: string, action: "pause" | "resume" | "stop") =>
    api<StrategyRunDetail>(`${v1}/strategies/runs/${id}/${action}`, { method: "POST" }),
  deleteStrategy: (id: string) => api<void>(`${v1}/strategies/runs/${id}`, { method: "DELETE" }),
  setLiveBudget: (id: string, budget: string | null) =>
    api<StrategyRunDetail>(`${v1}/strategies/runs/${id}/live`, { method: "POST", json: { budget } }),
  suggestions: () => api<OrderSuggestion[]>(`${v1}/suggestions?limit=100`),
  previewSuggestion: (id: string) => api<SuggestionPreview>(`${v1}/suggestions/${id}/preview`),
  approveSuggestion: (id: string, body: { quantity: number; limit_price: string }) =>
    api<SuggestionResult>(`${v1}/suggestions/${id}/approve`, { method: "POST", json: body }),
  dismissSuggestion: (id: string) => api<void>(`${v1}/suggestions/${id}/dismiss`, { method: "POST" }),
  deleteBacktest: (id: string) => api<void>(`${v1}/backtests/${id}`, { method: "DELETE" }),
};
