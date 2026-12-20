"use client";

import type { Quote } from "./types";

/**
 * The browser end of /api/v1/stream: one WebSocket per tab, shared by every screen.
 *
 * Polling asks "anything new?" every second whether or not anything changed. A WebSocket is
 * one long-lived connection the server pushes down as soon as something happens: each price
 * tick, and each order event (filled, cancelled, emergency stop) for your workspace.
 *
 * Connections drop (laptop sleeps, Wi-Fi changes, the server redeploys), so this reconnects on
 * its own, waiting a little longer after each failure (1s, 2s, 4s… up to 30s, with some
 * randomness so a hundred tabs don't all reconnect in the same instant). While it's down the
 * app falls back to polling, so nothing on screen goes stale.
 */
export type StreamStatus = "connecting" | "live" | "offline";

export type TradingEvent = {
  event_id: string;
  event_type: string;
  workspace_id: string;
  timestamp: string;
  payload: Record<string, unknown>;
};

type Listener<T> = (value: T) => void;

const CLOSE_UNAUTHORIZED = 4401;
const MAX_BACKOFF_MS = 30_000;

class Stream {
  private ws: WebSocket | null = null;
  private symbols = new Set<string>();
  private attempts = 0;
  private retryTimer: ReturnType<typeof setTimeout> | undefined;
  private running = false;
  status: StreamStatus = "offline";

  private quoteListeners = new Set<Listener<Quote[]>>();
  private eventListeners = new Set<Listener<TradingEvent[]>>();
  private statusListeners = new Set<() => void>();

  start() {
    if (this.running) return;
    this.running = true;
    this.connect();
  }

  stop() {
    this.running = false;
    clearTimeout(this.retryTimer);
    this.ws?.close(1000);
    this.ws = null;
    this.setStatus("offline");
  }

  /** The full set of symbols any screen currently shows; sent whenever it changes. */
  setSymbols(symbols: string[]) {
    const next = new Set(symbols);
    if (next.size === this.symbols.size && [...next].every((s) => this.symbols.has(s))) return;
    this.symbols = next;
    this.sendSubscription();
  }

  onQuotes(fn: Listener<Quote[]>) {
    this.quoteListeners.add(fn);
    return () => void this.quoteListeners.delete(fn);
  }

  onEvents(fn: Listener<TradingEvent[]>) {
    this.eventListeners.add(fn);
    return () => void this.eventListeners.delete(fn);
  }

  /** For useSyncExternalStore: re-render when the connection status changes. */
  subscribeStatus = (fn: () => void) => {
    this.statusListeners.add(fn);
    return () => void this.statusListeners.delete(fn);
  };

  getStatus = () => this.status;

  private connect() {
    if (!this.running) return;
    this.setStatus("connecting");
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${scheme}://${location.host}/api/v1/stream`);
    this.ws = ws;

    ws.onmessage = (e) => {
      let msg: { type: string; quotes?: Quote[]; events?: TradingEvent[] };
      try {
        msg = JSON.parse(e.data as string);
      } catch {
        return;
      }
      if (msg.type === "hello") {
        this.attempts = 0;
        this.setStatus("live");
        this.sendSubscription();
      } else if (msg.type === "quotes" && msg.quotes) {
        for (const fn of this.quoteListeners) fn(msg.quotes);
      } else if (msg.type === "events" && msg.events) {
        for (const fn of this.eventListeners) fn(msg.events);
      }
    };

    ws.onclose = (e) => {
      if (this.ws !== ws) return; // an old socket closing after a reconnect
      this.ws = null;
      if (!this.running) return;
      this.setStatus("offline");
      // Signed out or session expired: retrying can't help. The session check sends you to sign-in.
      if (e.code === CLOSE_UNAUTHORIZED) return;
      const base = Math.min(MAX_BACKOFF_MS, 1000 * 2 ** this.attempts++);
      this.retryTimer = setTimeout(() => this.connect(), base / 2 + Math.random() * (base / 2));
    };
  }

  private sendSubscription() {
    if (this.ws?.readyState === WebSocket.OPEN && this.status === "live") {
      this.ws.send(JSON.stringify({ op: "subscribe", symbols: [...this.symbols] }));
    }
  }

  private setStatus(status: StreamStatus) {
    if (this.status === status) return;
    this.status = status;
    for (const fn of this.statusListeners) fn();
  }
}

let instance: Stream | null = null;

/** The tab's one stream. Created on first use; started by QuotesProvider inside the app shell. */
export function getStream(): Stream {
  instance ??= new Stream();
  return instance;
}

/** True while the stream is connected. Polls use it to back off. */
export const streamIsLive = () => instance?.status === "live";
