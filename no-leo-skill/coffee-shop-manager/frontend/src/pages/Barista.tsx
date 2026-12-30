import { useState } from "react";
import { api, place, time, useAction, useApi, type Drink, type Order } from "../api";
import { Glass } from "../Glass";
import { Button, Notice, Shell } from "../ui";

function DrinkRow({ drink, onReady }: { drink: Drink; onReady: (id: number) => Promise<void> }) {
  const { busy, error, run } = useAction();
  return (
    <li className="py-3">
      <div className="flex items-center gap-4">
        <Glass slug={drink.slug} full={!!drink.completed_at} className="h-16" />
        <span className="grow text-xl font-bold">{drink.name}</span>
        {drink.completed_at ? (
          <span className="font-semibold text-done">Ready</span>
        ) : (
          <Button disabled={busy} onClick={() => run(() => onReady(drink.id))} aria-label={`Mark ${drink.name} ready`}>Mark ready</Button>
        )}
      </div>
      {error && <div className="mt-2"><Notice tone="error">{error}</Notice></div>}
    </li>
  );
}

export function BaristaQueue() {
  const { data: orders, error, reload } = useApi<Order[]>("/barista/queue", 3000);
  const [finished, setFinished] = useState<Order>();
  const markReady = async (id: number) => {
    try {
      const order = await api<Order>(`/barista/drinks/${id}/complete`, undefined, "POST");
      setFinished(order.status === "ready" ? order : undefined);
    } finally {
      await reload();
    }
  };
  return (
    <Shell wide>
      <h1 className="mb-6 text-3xl font-extrabold tracking-tight">Drinks to make</h1>
      <div className="mb-6 grid gap-3 empty:hidden">
        {error && <Notice tone="error">{error.message}{orders && " Showing the last update."}</Notice>}
        {finished && <Notice>Order {finished.id}, {place(finished)}, is ready to hand over.</Notice>}
      </div>
      {orders?.length === 0 && <p className="text-lg">The queue is clear. Paid orders appear here, oldest first.</p>}
      <ul className="grid items-start gap-5 md:grid-cols-2 xl:grid-cols-3">
        {orders?.map((order) => (
          <li key={order.id} className="rounded-xl bg-white p-4">
            <div className="flex items-baseline justify-between gap-3 border-b-4 border-ink pb-2">
              <h2 className="text-xl leading-tight font-bold">Order {order.id}, {place(order)}</h2>
              <span className="whitespace-nowrap text-soft">Paid {time(order.paid_at!)}</span>
            </div>
            <ul className="divide-y divide-line">
              {order.drinks.map((drink) => <DrinkRow key={drink.id} drink={drink} onReady={markReady} />)}
            </ul>
          </li>
        ))}
      </ul>
    </Shell>
  );
}
