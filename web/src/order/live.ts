"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { create } from "zustand";
import { useNotice } from "@/account/notice";
import { auth } from "@/auth/client";
import type { Cart } from "@/cart/api";
import { isSending } from "@/cart/use-cart";
import { newsSchema, type Order, type Status } from "./api";

type Live = {
  /** On the way, or finished a moment ago. Newest first. */
  orders: Order[];
  /** How far the server's clock is ahead of this device, in milliseconds. */
  ahead: number;
  hear: (orders: Order[]) => void;
  /** The answer to something this page did, a moment before the news arrives. */
  update: (order: Order) => void;
  tracking: string | null;
  track: (id: string | null) => void;
};

const ahead = (order: Order | undefined, before: number) => (order ? Date.parse(order.now) - Date.now() : before);

export const useLive = create<Live>((set) => ({
  orders: [],
  ahead: 0,
  hear: (orders) => set((s) => ({ orders, ahead: ahead(orders[0], s.ahead) })),
  update: (order) =>
    set((s) => ({
      orders: s.orders.some((o) => o.id === order.id) ? s.orders.map((o) => (o.id === order.id ? order : o)) : [order, ...s.orders],
      ahead: ahead(order, s.ahead),
    })),
  tracking: null,
  track: (tracking) => set({ tracking }),
}));

const LONG_IDLE = 5 * 60_000;
const SIGNS_OF_LIFE = ["pointerdown", "keydown", "focus"] as const;

/** Keeps one line to the server open. It tells us about every new status, and about changes that
 * another device or an AI assistant made. Nobody needs it while the page is out of sight, or when
 * nothing was touched for minutes and no order is on its way, so then it is closed. The first
 * thing a new line brings is everything that was missed. */
export function useNews() {
  const client = useQueryClient();
  const id = auth.useSession().data?.user.id;
  useEffect(() => {
    if (!id) return;
    let line: EventSource | undefined;
    let touched = Date.now();
    let again: ReturnType<typeof setTimeout>;
    const hear = (event: MessageEvent<string>) => {
      const news = newsSchema.safeParse(JSON.parse(event.data));
      if (!news.success) return console.error(news.error);
      const { orders, changed } = news.data;
      useLive.getState().hear(orders);
      const carts = client.getQueriesData<Cart>({ queryKey: ["cart"] }).map(([, cart]) => cart);
      const changing = carts.find((cart) => cart?.changing)?.changing;
      const late = changing && orders.some((o) => o.id === changing.order_id && o.status !== "PLACED" && o.status !== "CANCELLED");
      if (late) useNotice.getState().tell({ text: "Time is up. The kitchen started with your order as it was" });
      if ((changed || late) && !isSending()) void client.invalidateQueries({ queryKey: ["cart"] });
      if (changed || late) for (const what of ["orders", "keys", "apps", "history"]) void client.invalidateQueries({ queryKey: [what] });
    };
    // The browser repairs a broken line by itself, but gives up after an error such as 503.
    const connect = () => {
      const fresh = new EventSource("/api/live");
      line = fresh;
      fresh.onmessage = hear;
      fresh.onerror = () => {
        if (fresh.readyState === EventSource.CLOSED) again = setTimeout(connect, 5000);
      };
    };
    const hangUp = () => {
      clearTimeout(again);
      line?.close();
      line = undefined;
    };
    const wake = () => {
      touched = Date.now();
      if (!line && !document.hidden) connect();
    };
    const look = setInterval(() => {
      const waiting = useLive.getState().orders.some((o) => o.status !== "DELIVERED" && o.status !== "CANCELLED");
      if (document.hidden || (!waiting && Date.now() - touched > LONG_IDLE)) hangUp();
    }, 15_000);
    wake();
    document.addEventListener("visibilitychange", wake);
    for (const sign of SIGNS_OF_LIFE) window.addEventListener(sign, wake);
    return () => {
      hangUp();
      clearInterval(look);
      document.removeEventListener("visibilitychange", wake);
      for (const sign of SIGNS_OF_LIFE) window.removeEventListener(sign, wake);
      useLive.setState({ orders: [], tracking: null });
    };
  }, [id, client]);
}

export type Moment = {
  status: Status;
  /** Until the kitchen starts. */
  secondsToChange: number;
  /** Cooking and riding, in the kitchen's own minutes. */
  minutesLeft: number;
  /** From 0 to 1, how much of the current step is done. */
  done: number;
};

const STEPS = ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"] as const;

/** Where an order is at this moment. The server uses the same times, so both always agree. */
export function momentOf(order: Order, at: number): Moment {
  const now = at || Date.parse(order.now);
  const begins = STEPS.map((step) => Date.parse(order.times[step]));
  const reached = begins.filter((t) => t <= now).length;
  const from = reached ? begins[reached - 1] : Date.parse(order.placed_at);
  const to = begins[reached] ?? from;
  const minute = order.seconds_per_minute * 1000;
  return {
    status: order.status === "CANCELLED" ? "CANCELLED" : reached ? STEPS[reached - 1] : "PLACED",
    secondsToChange: Math.max(0, Math.ceil((begins[0] - now) / 1000)),
    minutesLeft: Math.max(0, Math.min(order.minutes, Math.ceil((begins[3] - now) / minute))),
    done: to > from ? Math.min(1, Math.max(0, (now - from) / (to - from))) : 1,
  };
}

/** The server's time, updated twice a second while something is shown. 0 before the first tick. */
export function useServerNow(running: boolean): number {
  const [now, setNow] = useState(0);
  useEffect(() => {
    if (!running) return;
    const tick = () => setNow(Date.now() + useLive.getState().ahead);
    const first = setTimeout(tick);
    const timer = setInterval(tick, 500);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, [running]);
  return now;
}

export const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
