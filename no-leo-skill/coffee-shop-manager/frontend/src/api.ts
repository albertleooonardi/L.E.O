import { useCallback, useEffect, useRef, useState } from "react";

export type User = {
  id: number;
  name: string;
  email: string;
  role: "manager" | "staff" | "member";
  assignment: "cashier" | "barista" | null;
};
export type MenuItem = {
  id: number;
  slug: string;
  name: string;
  description: string;
  category: string;
  price_cents: number;
};
export type Drink = {
  id: number;
  name: string;
  slug: string;
  price_cents: number;
  completed_at: string | null;
  completed_by?: string | null;
};
export type Status = "awaiting_payment" | "paid" | "ready" | "closed";
export type Order = {
  id: number;
  kind: "table" | "pickup" | "walk_in";
  status: Status;
  table_label: string | null;
  customer_name: string;
  total_cents: number;
  created_at: string;
  paid_at: string | null;
  ready_at: string | null;
  closed_at: string | null;
  drinks: Drink[];
  // Sent to staff only.
  created_by?: string | null;
  paid_by?: string | null;
  payment_method?: "cash" | "card" | null;
  closed_by?: string | null;
};
export type Line = { menu_item_id: number; quantity: number };

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, body?: unknown, method = body === undefined ? "GET" : "POST"): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Can't reach the shop. Check your connection and try again.");
  }
  const data = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(response.status, data?.detail ?? "Something went wrong on our side. Try again.");
  }
  return data as T;
}

/** Loads a path and, given an interval, keeps it fresh. A failed refresh keeps the last data and sets `error`. */
export function useApi<T>(path: string, everyMs?: number) {
  const [state, setState] = useState<{ path: string; data?: T; error?: ApiError }>({ path });
  const latest = useRef(0);

  const reload = useCallback(async () => {
    const request = ++latest.current;
    try {
      const data = await api<T>(path);
      if (request === latest.current) setState({ path, data });
    } catch (error) {
      if (request === latest.current) {
        setState((old) => ({ path, data: old.path === path ? old.data : undefined, error: error as ApiError }));
      }
    }
  }, [path]);

  useEffect(() => {
    reload();
    const timer = everyMs ? setInterval(reload, everyMs) : undefined;
    return () => {
      latest.current++;
      clearInterval(timer);
    };
  }, [reload, everyMs]);

  const current = state.path === path ? state : { data: undefined, error: undefined };
  return { data: current.data, error: current.error, reload };
}

/** Runs one action at a time and keeps its error message for display. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const running = useRef(false);
  const run = async (action: () => Promise<unknown>) => {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError(undefined);
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      running.current = false;
      setBusy(false);
    }
  };
  return { busy, error, run };
}

export const money = (cents: number) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(cents / 100);

export const time = (iso: string) =>
  new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });

export const place = (order: Order) =>
  order.kind === "table"
    ? order.table_label!
    : `${order.kind === "pickup" ? "Pickup" : "Walk-in"}${order.customer_name ? ` for ${order.customer_name}` : ""}`;
