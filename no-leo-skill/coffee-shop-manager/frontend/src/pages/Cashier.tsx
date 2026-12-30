import { useState } from "react";
import { useNavigate } from "react-router";
import { api, money, place, time, useAction, useApi, type Order } from "../api";
import { DrinkPicker } from "../DrinkPicker";
import { Glass } from "../Glass";
import { Button, Notice, Shell } from "../ui";

function OrderCard({ order, reload }: { order: Order; reload: () => Promise<void> }) {
  const { busy, error, run } = useAction();
  const send = (path: string, body?: unknown) =>
    run(async () => {
      try {
        await api(`/cashier/orders/${order.id}/${path}`, body, "POST");
      } finally {
        await reload();
      }
    });
  const made = order.drinks.filter((d) => d.completed_at).length;
  return (
    <li className="rounded-xl bg-white p-4">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="text-lg leading-tight font-bold">Order {order.id}, {place(order)}</h3>
        <span className="text-soft">{time(order.created_at)}</span>
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-2">
        {order.drinks.map((drink) => (
          <li key={drink.id} className="flex items-center gap-1.5">
            <Glass slug={drink.slug} full={!!drink.completed_at} className="h-8" /> {drink.name}
          </li>
        ))}
      </ul>
      {error && <div className="mt-3"><Notice tone="error">{error}</Notice></div>}
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <strong className="mr-auto text-xl">{money(order.total_cents)}</strong>
        {order.status === "awaiting_payment" && (
          <>
            <Button disabled={busy} onClick={() => send("payment", { method: "cash" })}>Paid cash</Button>
            <Button disabled={busy} onClick={() => send("payment", { method: "card" })}>Paid card</Button>
          </>
        )}
        {order.status === "paid" && <span className="text-soft">{made} of {order.drinks.length} ready</span>}
        {order.status === "ready" && <Button disabled={busy} onClick={() => send("close")}>Close order</Button>}
      </div>
    </li>
  );
}

const COLUMNS = [
  { status: "awaiting_payment", title: "Take payment", color: "border-pay", empty: "No one is waiting to pay." },
  { status: "paid", title: "Being made", color: "border-enamel", empty: "Nothing with the barista." },
  { status: "ready", title: "Hand over and close", color: "border-done", empty: "No orders to hand over." },
] as const;

export function CashierOrders() {
  const { data: orders, error, reload } = useApi<Order[]>("/cashier/orders", 3000);
  return (
    <Shell wide>
      <h1 className="mb-6 text-3xl font-extrabold tracking-tight">Open orders</h1>
      {error && <div className="mb-6"><Notice tone="error">{error.message}{orders && " Showing the last update."}</Notice></div>}
      {orders && (
        <div className="grid items-start gap-8 lg:grid-cols-3 lg:gap-5">
          {COLUMNS.map(({ status, title, color, empty }) => {
            const list = orders.filter((order) => order.status === status);
            return (
              <section key={status} aria-label={title}>
                <h2 className={`mb-3 flex justify-between border-b-4 pb-1 text-xl font-bold ${color}`}>
                  {title} <span>{list.length}</span>
                </h2>
                {list.length === 0 && <p className="text-soft">{empty}</p>}
                <ul className="grid gap-3">
                  {list.map((order) => <OrderCard key={order.id} order={order} reload={reload} />)}
                </ul>
              </section>
            );
          })}
        </div>
      )}
    </Shell>
  );
}

export function WalkInOrder() {
  const [name, setName] = useState("");
  const navigate = useNavigate();
  return (
    <Shell>
      <h1 className="mb-8 text-3xl font-extrabold tracking-tight">New walk-in order</h1>
      <DrinkPicker
        basketKey="basket:walk-in"
        action="Create order"
        extra={
          <label className="flex flex-wrap items-center gap-3">
            <span className="font-semibold">Customer name (optional)</span>
            <input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} className="min-h-11 grow rounded-lg px-3 ring-1 ring-line ring-inset" />
          </label>
        }
        onPlace={async (lines) => {
          await api("/cashier/orders", { lines, customer_name: name });
          navigate("/cashier");
        }}
      />
    </Shell>
  );
}
