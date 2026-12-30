import QRCode from "qrcode";
import { useEffect, useState, type ReactNode } from "react";
import { api, dateTime, money, place, useAction, useApi, type Order, type Status } from "../api";
import { Glass } from "../Glass";
import { amount, LowStock, StockActivity, type StockReport } from "./Stock";
import { Button, Notice, Shell, STATUS, StatusTag } from "../ui";

type Report = {
  sales_cents: number;
  paid_orders: number;
  open_orders: Partial<Record<Status, number>>;
  by_day: { day: string; orders: number; sales_cents: number }[];
  by_item: { slug: string; name: string; drinks: number; sales_cents: number }[];
  cashiers: { id: number; name: string; payments: number; cash_cents: number; card_cents: number; sales_cents: number }[];
  baristas: { id: number; name: string; drinks: number }[];
  stock: StockReport;
};
const PERIODS = [["today", "Today"], ["week", "Last 7 days"], ["all", "All time"]] as const;
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
// A plain date: midday keeps it on the same day in every time zone.
const dayName = (day: string) =>
  new Date(`${day}T12:00`).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });

function Bars({ rows }: { rows: { key: string; label: ReactNode; note: string; cents: number }[] }) {
  const max = Math.max(1, ...rows.map((row) => row.cents));
  return (
    <ul className="grid gap-3">
      {rows.map((row) => (
        <li key={row.key}>
          <div className="flex items-end justify-between gap-3">
            <span className="flex items-center gap-2 font-semibold">{row.label}</span>
            <span><span className="mr-3 text-soft">{row.note}</span><strong>{money(row.cents)}</strong></span>
          </div>
          <div className="mt-1 h-2 rounded-r bg-enamel" style={{ width: `${(row.cents / max) * 100}%` }} />
        </li>
      ))}
    </ul>
  );
}

function Table({ head, rows }: { head: string[]; rows: ReactNode[][] }) {
  return (
    <table className="w-full">
      <thead>
        <tr className="border-b-2 border-ink">
          {head.map((h, i) => <th key={h} scope="col" className={`pb-1 font-semibold ${i ? "pl-3 text-right" : "text-left"}`}>{h}</th>)}
        </tr>
      </thead>
      <tbody>
        {rows.map((row, r) => (
          <tr key={r} className="border-b border-line">
            {row.map((cell, i) => <td key={i} className={`py-2 ${i ? "pl-3 text-right" : "font-semibold"}`}>{cell}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title}>
      <h2 className="mb-3 text-xl font-bold">{title}</h2>
      {children}
    </section>
  );
}

function Activity({ order }: { order: Order }) {
  const events: [string, string][] = [
    [order.created_at, order.created_by ? `Created by ${order.created_by}` : "Placed by the customer"],
    ...(order.paid_at ? [[order.paid_at, `${money(order.total_cents)} ${order.payment_method} payment recorded by ${order.paid_by}`] as [string, string]] : []),
    ...order.drinks.filter((d) => d.completed_at)
      .map((d): [string, string] => [d.completed_at!, `${d.name} made by ${d.completed_by}`])
      .sort(([a], [b]) => a.localeCompare(b)),
    ...(order.closed_at ? [[order.closed_at, `Closed by ${order.closed_by}`] as [string, string]] : []),
  ];
  return (
    <ol className="grid gap-1 pb-4 sm:pl-4">
      {events.map(([at, text], i) => (
        <li key={i} className="flex flex-col sm:flex-row sm:gap-4"><span className="w-40 shrink-0 whitespace-nowrap text-soft">{dateTime(at)}</span> {text}</li>
      ))}
    </ol>
  );
}

type Page = { orders: Order[]; more: boolean };

function AllOrders() {
  const { data, error } = useApi<Page>("/manager/orders", 5000);
  const [older, setOlder] = useState<Page>();
  const { busy, error: moreError, run } = useAction();
  if (!data) return error ? <Notice tone="error">{error.message}</Notice> : <p>Loading orders</p>;
  // New orders can push the first page forward past what was loaded as "older".
  const shown = new Map([...(older?.orders ?? []), ...data.orders].map((order) => [order.id, order]));
  const list = [...shown.values()].sort((a, b) => b.id - a.id);
  const more = older ? older.more : data.more;
  return (
    <>
      {list.length === 0 && <p className="text-soft">No orders yet.</p>}
      <div className="overflow-hidden rounded-xl">
      {list.map((order) => (
        <details key={order.id} className="group border-b border-line bg-white px-4 last:border-0">
          <summary className="flex cursor-pointer flex-wrap items-center gap-x-4 gap-y-1 py-3">
            <span className="grow font-semibold">Order {order.id}, {place(order)}</span>
            <span className="text-soft">{dateTime(order.created_at)}</span>
            <span className="w-16 text-right font-semibold">{money(order.total_cents)}</span>
            <span className="sm:w-36"><StatusTag status={order.status} /></span>
            <svg viewBox="0 0 12 8" aria-hidden="true" className="w-3 group-open:rotate-180"><path d="M1 1l5 5 5-5" fill="none" stroke="currentColor" strokeWidth="2" /></svg>
          </summary>
          <Activity order={order} />
        </details>
      ))}
      </div>
      {moreError && <Notice tone="error">{moreError}</Notice>}
      {more && (
        <Button
          kind="quiet" className="mt-4" disabled={busy}
          onClick={() => run(async () => {
            const page = await api<Page>(`/manager/orders?before=${list[list.length - 1].id}`);
            setOlder({ orders: [...list, ...page.orders], more: page.more });
          })}
        >
          Show older orders
        </Button>
      )}
    </>
  );
}

export function ManagerDashboard() {
  const [period, setPeriod] = useState<(typeof PERIODS)[number][0]>("today");
  const { data: report, error } = useApi<Report>(`/manager/dashboard?period=${period}`, 5000);
  return (
    <Shell wide>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-3xl font-extrabold tracking-tight">Dashboard</h1>
        <div role="group" aria-label="Report period" className="flex rounded-lg bg-white p-1">
          {PERIODS.map(([value, label]) => (
            <button key={value} aria-pressed={period === value} onClick={() => setPeriod(value)}
              className={`min-h-10 rounded-md px-3 font-semibold ${period === value ? "bg-ink text-white" : "hover:bg-room"}`}>
              {label}
            </button>
          ))}
        </div>
      </div>
      {error && <div className="mb-6"><Notice tone="error">{error.message}{report && " Showing the last update."}</Notice></div>}
      {report && (
        <>
          <LowStock ingredients={report.stock.ingredients} />
          <section aria-label="Open orders right now" className="mb-10 grid grid-cols-3 overflow-hidden rounded-xl">
            {(["awaiting_payment", "paid", "ready"] as const).map((status) => (
              <p key={status} className={`flex flex-col px-4 py-3 sm:flex-row sm:items-baseline sm:gap-3 ${STATUS[status].className}`}>
                <strong className="text-3xl">{report.open_orders[status] ?? 0}</strong> {STATUS[status].label.toLowerCase()} now
              </p>
            ))}
          </section>
          <div className="grid gap-x-12 gap-y-10 lg:grid-cols-2">
            <Panel title="Paid sales by day">
              <p className="mb-4 text-lg">
                <strong className="text-4xl font-extrabold tracking-tight">{money(report.sales_cents)}</strong> from {plural(report.paid_orders, "paid order")}
              </p>
              {report.by_day.length === 0 && <p className="text-soft">No payments recorded in this period.</p>}
              <Bars rows={report.by_day.map((d) => ({ key: d.day, label: dayName(d.day), note: plural(d.orders, "order"), cents: d.sales_cents }))} />
            </Panel>
            <Panel title="Paid sales by drink">
              {report.by_item.length === 0 && <p className="text-soft">No drinks sold in this period.</p>}
              <Bars rows={report.by_item.map((i) => ({
                key: i.slug, note: `${i.drinks} sold`, cents: i.sales_cents,
                label: <><Glass slug={i.slug} className="h-8" /> {i.name}</>,
              }))} />
            </Panel>
            <Panel title="Payments by cashier">
              <Table head={["Cashier", "Payments", "Cash", "Card", "Total"]}
                rows={report.cashiers.map((c) => [c.name, c.payments, money(c.cash_cents), money(c.card_cents), money(c.sales_cents)])} />
            </Panel>
            <Panel title="Drinks completed by barista">
              <Table head={["Barista", "Drinks"]} rows={report.baristas.map((b) => [b.name, b.drinks])} />
            </Panel>
            <Panel title="Inventory">
              <ul className="grid gap-6">
                {report.stock.ingredients.map((i) => (
                  <li key={i.id}>
                    <div className="flex items-baseline justify-between gap-3 border-b-2 border-ink pb-1">
                      <span className="font-semibold">{i.name}</span>
                      <span>
                        {i.low && <span className="mr-3 rounded bg-pay px-2 py-0.5 text-sm font-semibold">Low</span>}
                        <strong className="text-2xl">{amount(i.quantity, i.unit)}</strong> now
                      </span>
                    </div>
                    <dl className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
                      {([["Used", i.used], ["Received", i.received], ["Wasted", i.wasted], ["Corrected", i.corrected]] as const).map(([label, n]) => (
                        <div key={label}><dt className="text-soft">{label}</dt><dd>{amount(n, i.unit)}</dd></div>
                      ))}
                    </dl>
                  </li>
                ))}
              </ul>
              <p className="mt-4 text-soft">Used, received, wasted and corrected cover the selected period.</p>
            </Panel>
            <Panel title="Latest stock changes"><StockActivity movements={report.stock.movements.slice(0, 5)} /></Panel>
          </div>
        </>
      )}
      <div className="mt-12"><Panel title="All orders"><AllOrders /></Panel></div>
    </Shell>
  );
}

function TableCode({ label, qr_token }: { label: string; qr_token: string }) {
  const url = `${location.origin}/t/${qr_token}`;
  const [image, setImage] = useState<string>();
  useEffect(() => {
    QRCode.toDataURL(url, { width: 480, margin: 4 }).then(setImage);
  }, [url]);
  return (
    <li className="break-inside-avoid rounded-xl bg-white p-5 text-center">
      <h2 className="text-2xl font-extrabold">{label}</h2>
      {image && <img src={image} alt={`QR code for ${label}`} className="mx-auto w-full max-w-60" />}
      <p>Scan to order</p>
      <a href={url} className="no-print break-all text-enamel underline">{url}</a>
    </li>
  );
}

export function TableCodes() {
  const { data: tables, error } = useApi<{ label: string; qr_token: string }[]>("/manager/tables");
  return (
    <Shell wide>
      <div className="no-print mb-6 flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-3xl font-extrabold tracking-tight">Table QR codes</h1>
        <Button onClick={() => window.print()}>Print codes</Button>
      </div>
      {error && <Notice tone="error">{error.message}</Notice>}
      <ul className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
        {tables?.map((table) => <TableCode key={table.qr_token} {...table} />)}
      </ul>
    </Shell>
  );
}
