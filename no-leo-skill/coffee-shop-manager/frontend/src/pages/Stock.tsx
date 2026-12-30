import { useState, type FormEvent } from "react";
import { api, dateTime, useAction, useApi } from "../api";
import { Button, Notice, Shell } from "../ui";

export type Ingredient = {
  id: number;
  name: string;
  unit: string;
  quantity: number;
  low_at: number;
  low: boolean;
  used: number;
  received: number;
  wasted: number;
  corrected: number;
};
export type Movement = {
  id: number;
  ingredient: string;
  unit: string;
  kind: "opening" | "used" | "received" | "waste" | "count";
  change: number;
  note: string;
  at: string;
  person: string | null;
  drink: string | null;
  order_id: number | null;
};
export type StockReport = { ingredients: Ingredient[]; movements: Movement[] };

export const amount = (n: number, unit: string) => `${n.toLocaleString("en-US")} ${unit}`;

/** Names the ingredients that are at or below their low-stock level. */
export function LowStock({ ingredients }: { ingredients: Ingredient[] }) {
  const low = ingredients.filter((i) => i.low);
  if (low.length === 0) return null;
  return (
    <p role="status" className="mb-6 rounded-lg bg-pay px-4 py-3 font-semibold">
      Low stock: {low.map((i) => `${i.name}, ${amount(i.quantity, i.unit)} left`).join("; ")}
    </p>
  );
}

function reason(m: Movement) {
  switch (m.kind) {
    case "opening": return "Opening stock";
    case "used": return `${m.drink} for order ${m.order_id}`;
    case "received": return "Received";
    case "waste": return "Wasted";
    case "count": return "Count corrected";
  }
}

export function StockActivity({ movements }: { movements: Movement[] }) {
  return (
    <ul>
      {movements.map((m) => (
        <li key={m.id} className="flex items-baseline justify-between gap-4 border-b border-line py-2">
          <span>
            <span className="font-semibold">{reason(m)}</span>{m.person && ` by ${m.person}`}
            {m.note && <span className="block break-words">{m.note}</span>}
            <span className="block text-soft">{dateTime(m.at)}</span>
          </span>
          <span className="text-right">
            <strong className="whitespace-nowrap">{m.change > 0 ? "+" : m.change < 0 ? "−" : ""}{amount(Math.abs(m.change), m.unit)}</strong>
            <span className="block text-soft">{m.ingredient}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

const KINDS = {
  received: { tab: "Received", label: "Amount received", action: "Record delivery" },
  waste: { tab: "Wasted", label: "Amount wasted", action: "Record waste" },
  count: { tab: "Counted", label: "Amount on the shelf", action: "Save count" },
} as const;
type Kind = keyof typeof KINDS;

// crypto.randomUUID needs HTTPS, which a shop tablet on the local network may not have.
const newRequestId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");

function StockForm({ ingredients, onSaved }: { ingredients: Ingredient[]; onSaved: () => Promise<void> }) {
  const blank = { ingredient_id: ingredients[0].id, kind: "received" as Kind, amount: "", note: "" };
  const [form, setFormState] = useState(blank);
  // One id per entry: pressing the button again after a lost reply cannot record it twice.
  const [requestId, setRequestId] = useState(newRequestId);
  const [saved, setSaved] = useState<string>();
  const { busy, error, run } = useAction();
  const setForm = (change: Partial<typeof blank>) => {
    setFormState({ ...form, ...change });
    setRequestId(newRequestId());
    setSaved(undefined);
  };
  const unit = ingredients.find((i) => i.id === form.ingredient_id)!.unit;
  const field = "min-h-11 w-full rounded-lg bg-white px-3 ring-1 ring-line ring-inset";

  const submit = (event: FormEvent) => {
    event.preventDefault();
    run(async () => {
      const report = await api<StockReport>("/barista/stock/movements", { ...form, amount: Number(form.amount), request_id: requestId });
      const now = report.ingredients.find((i) => i.id === form.ingredient_id)!;
      setForm({ amount: "", note: "" });
      setSaved(`${now.name}: ${amount(now.quantity, now.unit)} in stock.`);
      await onSaved();
    });
  };

  return (
    <form onSubmit={submit} className="grid gap-4 rounded-xl bg-white p-4">
      <h2 className="text-xl font-bold">Update stock</h2>
      <div role="group" aria-label="What happened" className="grid grid-cols-3 rounded-lg bg-room p-1">
        {(Object.keys(KINDS) as Kind[]).map((kind) => (
          <button key={kind} type="button" aria-pressed={form.kind === kind} onClick={() => setForm({ kind })}
            className={`min-h-10 rounded-md px-2 font-semibold ${form.kind === kind ? "bg-ink text-white" : "hover:bg-white"}`}>
            {KINDS[kind].tab}
          </button>
        ))}
      </div>
      <label className="grid gap-1">
        <span className="font-semibold">Ingredient</span>
        <select value={form.ingredient_id} onChange={(e) => setForm({ ingredient_id: Number(e.target.value) })} className={field}>
          {ingredients.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
        </select>
      </label>
      <label className="grid gap-1">
        <span className="font-semibold">{KINDS[form.kind].label} ({unit})</span>
        <input required type="number" inputMode="numeric" step={1} min={form.kind === "count" ? 0 : 1} max={1000000}
          value={form.amount} onChange={(e) => setForm({ amount: e.target.value })} className={field} />
      </label>
      <label className="grid gap-1">
        <span className="font-semibold">Note (optional)</span>
        <input maxLength={200} value={form.note} onChange={(e) => setForm({ note: e.target.value })} className={field} />
      </label>
      {error && <Notice tone="error">{error}</Notice>}
      {saved && <Notice>{saved}</Notice>}
      <Button type="submit" disabled={busy}>{KINDS[form.kind].action}</Button>
    </form>
  );
}

export function BaristaStock() {
  const { data: stock, error, reload } = useApi<StockReport>("/barista/stock", 5000);
  return (
    <Shell wide>
      <h1 className="mb-6 text-3xl font-extrabold tracking-tight">Stock</h1>
      {error && <div className="mb-6"><Notice tone="error">{error.message}{stock && " Showing the last update."}</Notice></div>}
      {stock && (
        <>
          <LowStock ingredients={stock.ingredients} />
          <div className="grid items-start gap-x-12 gap-y-10 lg:grid-cols-2">
            <div className="grid gap-8">
              <ul aria-label="In stock" className="grid grid-cols-2 gap-4">
                {stock.ingredients.map((i) => (
                  <li key={i.id} className="shelf pb-3">
                    <span className="font-semibold">{i.name}</span>
                    <strong className="block text-3xl font-extrabold tracking-tight">{amount(i.quantity, i.unit)}</strong>
                    <span className="text-soft">Low at {amount(i.low_at, i.unit)}</span>
                  </li>
                ))}
              </ul>
              <StockForm ingredients={stock.ingredients} onSaved={reload} />
            </div>
            <section aria-label="Latest changes">
              <h2 className="mb-1 text-xl font-bold">Latest changes</h2>
              <StockActivity movements={stock.movements} />
            </section>
          </div>
        </>
      )}
    </Shell>
  );
}
