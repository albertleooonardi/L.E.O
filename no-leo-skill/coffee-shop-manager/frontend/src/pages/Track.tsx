import { Link, useParams } from "react-router";
import { dateTime, money, place, time, useApi, type Order } from "../api";
import { Glass } from "../Glass";
import { useSession } from "../session";
import { Notice, Shell, StatusTag } from "../ui";

function headline(order: Order) {
  const made = order.drinks.filter((d) => d.completed_at).length;
  switch (order.status) {
    case "awaiting_payment":
      return ["Pay at the counter", `Give them order number ${order.id}. We start on your drinks as soon as you have paid.`];
    case "paid":
      return ["We're making your drinks", made ? `${made} of ${order.drinks.length} ready so far.` : "Each glass fills when that drink is ready."];
    case "ready":
      return ["Your order is ready", "Collect it at the counter."];
    case "closed":
      return ["Order complete", "Thanks for stopping by."];
  }
}

function OrderProgress({ order }: { order: Order }) {
  const [title, detail] = headline(order);
  const steps: [string, string | null][] = [
    ["Ordered", order.created_at],
    ["Paid", order.paid_at],
    ["Ready", order.ready_at],
    ["Collected", order.closed_at],
  ];
  return (
    <>
      <p className="text-lg text-soft">Order {order.id}, {place(order)}</p>
      <div aria-live="polite">
        <h1 className="mt-1 text-4xl font-extrabold tracking-tight sm:text-5xl">{title}</h1>
        <p className="mt-2 max-w-prose text-lg">{detail}</p>
      </div>
      <ul className="mt-10 grid grid-cols-3 gap-y-8 sm:grid-cols-5">
        {order.drinks.map((drink) => (
          <li key={drink.id}>
            <div className="shelf px-2"><Glass slug={drink.slug} full={!!drink.completed_at} className="h-28 max-w-full sm:h-36" /></div>
            <p className="pt-2 pr-3 leading-tight font-bold">{drink.name}</p>
            <p className={drink.completed_at ? "font-semibold text-done" : "text-soft"}>{drink.completed_at ? "Ready" : "Not made yet"}</p>
          </li>
        ))}
      </ul>
      <ol className="mt-10 grid grid-cols-4 gap-1">
        {steps.map(([label, at]) => (
          <li key={label} className={`border-t-4 pt-2 ${at ? "border-enamel" : "border-line text-soft"}`}>
            <span className={at ? "font-semibold" : ""}>{label}</span>
            {at && <span className="block text-soft">{time(at)}</span>}
          </li>
        ))}
      </ol>
      <p className="mt-6 text-lg">{order.paid_at ? "Paid" : "To pay"} <strong>{money(order.total_cents)}</strong></p>
    </>
  );
}

function Live({ path, children }: { path: string; children?: React.ReactNode }) {
  const { data: order, error } = useApi<Order>(path, 3000);
  return (
    <Shell>
      {error && (
        <div className="mb-6">
          <Notice tone="error">{order ? `${error.message} This page shows the last update we received.` : error.message}</Notice>
        </div>
      )}
      {order && <OrderProgress order={order} />}
      {!order && !error && <p>Loading your order</p>}
      {order && children}
    </Shell>
  );
}

export function GuestTracking() {
  const { token = "" } = useParams();
  const { user } = useSession();
  return (
    <Live path={`/track/${encodeURIComponent(token)}`}>
      <p className="mt-10 max-w-prose text-soft">
        This page's link is private to your order. Keep it to come back; anyone you share it with can see the order too.{" "}
        {!user && <Link className="text-enamel underline" to="/register?next=/">Become a member to order pickup</Link>}
      </p>
    </Live>
  );
}

export function MemberOrder() {
  const { id = "" } = useParams();
  return <Live path={`/member/orders/${encodeURIComponent(id)}`} />;
}

export function MemberHistory() {
  const { data: orders, error } = useApi<Order[]>("/member/orders", 5000);
  return (
    <Shell>
      <h1 className="mb-6 text-4xl font-extrabold tracking-tight">My orders</h1>
      {error && <Notice tone="error">{error.message}</Notice>}
      {orders?.length === 0 && (
        <p className="text-lg">You haven't ordered yet. <Link className="text-enamel underline" to="/">Order a pickup</Link></p>
      )}
      <ul className="grid gap-2">
        {orders?.map((order) => (
          <li key={order.id}>
            <Link to={`/orders/${order.id}`} className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg bg-white p-4 ring-line hover:ring-2">
              <span className="flex gap-1">
                {order.drinks.slice(0, 5).map((d) => <Glass key={d.id} slug={d.slug} full={!!d.completed_at} className="h-10" />)}
              </span>
              <span className="grow">
                <span className="block font-bold">Order {order.id}, {order.kind === "table" ? order.table_label : "Pickup"}</span>
                <span className="text-soft">{dateTime(order.created_at)}, {order.drinks.length} {order.drinks.length === 1 ? "drink" : "drinks"}</span>
              </span>
              <span className="font-semibold">{money(order.total_cents)}</span>
              <StatusTag status={order.status} />
            </Link>
          </li>
        ))}
      </ul>
    </Shell>
  );
}
