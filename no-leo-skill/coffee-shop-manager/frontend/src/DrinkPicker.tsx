import { useState, type ReactNode } from "react";
import { money, useAction, useApi, type Line, type MenuItem } from "./api";
import { Glass } from "./Glass";
import { Button, Notice } from "./ui";

const MAX_DRINKS = 20;
type Basket = Record<number, number>;

function readBasket(key: string): Basket {
  try {
    return JSON.parse(sessionStorage.getItem(key) ?? "{}");
  } catch {
    return {};
  }
}

/** The menu and basket. `onPlace` sends the order; the basket survives a detour to sign in. */
export function DrinkPicker({
  basketKey, action, onPlace, extra,
}: {
  basketKey: string;
  action: string;
  onPlace: (lines: Line[]) => Promise<unknown>;
  extra?: ReactNode;
}) {
  const { data: menu, error, reload } = useApi<MenuItem[]>("/menu");
  const [basket, setBasketState] = useState(() => readBasket(basketKey));
  const { busy, error: placeError, run } = useAction();

  const setBasket = (next: Basket) => {
    setBasketState(next);
    sessionStorage.setItem(basketKey, JSON.stringify(next));
  };
  const change = (id: number, by: number) => {
    const next = { ...basket, [id]: (basket[id] ?? 0) + by };
    if (next[id] <= 0) delete next[id];
    setBasket(next);
  };

  if (error && !menu) {
    return (
      <div className="grid justify-items-start gap-4">
        <Notice tone="error">{error.message}</Notice>
        <Button onClick={reload}>Try again</Button>
      </div>
    );
  }
  if (!menu) return <p>Loading the menu</p>;

  // Anything that has left the menu since it was added drops out here.
  const chosen = menu.filter((item) => basket[item.id]);
  const count = chosen.reduce((sum, item) => sum + basket[item.id], 0);
  const total = chosen.reduce((sum, item) => sum + basket[item.id] * item.price_cents, 0);
  const full = count >= MAX_DRINKS;

  const submit = () =>
    run(async () => {
      await onPlace(chosen.map((item) => ({ menu_item_id: item.id, quantity: basket[item.id] })));
      setBasketState({});
      sessionStorage.removeItem(basketKey);
    });

  return (
    <>
      {[...new Set(menu.map((item) => item.category))].map((category) => (
        <section key={category} className="mt-8 first:mt-0">
          <h2 className="mb-3 text-xl font-bold">{category}</h2>
          <ul className="grid grid-cols-2 gap-y-8 sm:grid-cols-3 md:grid-cols-4">
            {menu.filter((item) => item.category === category).map((item) => {
              const quantity = basket[item.id] ?? 0;
              return (
                <li key={item.id} className="flex flex-col">
                  <div className="shelf px-3">
                    <Glass slug={item.slug} className="h-28 sm:h-36" />
                  </div>
                  <div className="flex grow flex-col pt-3 pr-4">
                    <h3 className="text-lg leading-tight font-bold">{item.name}</h3>
                    <p className="mt-1 mb-3 grow leading-snug text-soft">{item.description}</p>
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                      <span className="font-semibold">{money(item.price_cents)}</span>
                      {quantity === 0 ? (
                        <Button kind="quiet" onClick={() => change(item.id, 1)} disabled={full} aria-label={`Add ${item.name}`}>
                          Add
                        </Button>
                      ) : (
                        <div className="flex items-center rounded-lg bg-ink text-white">
                          <button className="size-11 text-xl" onClick={() => change(item.id, -1)} aria-label={`Remove one ${item.name}`}>−</button>
                          <span className="min-w-5 text-center font-semibold" aria-live="polite" aria-label={`${quantity} ${item.name}`}>{quantity}</span>
                          <button className="size-11 text-xl disabled:opacity-40" onClick={() => change(item.id, 1)} disabled={full} aria-label={`Add another ${item.name}`}>+</button>
                        </div>
                      )}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      ))}

      {count > 0 && (
        <section aria-label="Your order" className="sticky bottom-3 z-10 mt-10 grid gap-3 rounded-xl bg-white p-4 shadow-[0_6px_28px_rgb(23_35_63/0.22)]">
          {placeError && <Notice tone="error">{placeError}</Notice>}
          {extra}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="max-w-md">
              <span className="block text-soft">{chosen.map((item) => `${basket[item.id]} ${item.name}`).join(", ")}</span>
              <span className="text-xl font-bold">{money(total)}</span>
              {full && <span className="ml-3 text-soft">{MAX_DRINKS} drinks is the limit for one order.</span>}
            </p>
            <Button onClick={submit} disabled={busy} className="grow sm:grow-0">{busy ? "Sending" : action}</Button>
          </div>
        </section>
      )}
    </>
  );
}
