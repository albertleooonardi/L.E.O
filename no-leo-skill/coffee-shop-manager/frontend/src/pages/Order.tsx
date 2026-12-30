import { useState } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router";
import { api, useApi, type Order } from "../api";
import { DrinkPicker } from "../DrinkPicker";
import { homeFor, useSession } from "../session";
import { Notice, Shell } from "../ui";

const linkKey = (qr: string) => `tracking:${qr}`;

/** Where a table's QR code leads. */
export function TableOrder() {
  const { qr = "" } = useParams();
  const { user } = useSession();
  const navigate = useNavigate();
  const { data: table, error } = useApi<{ label: string }>(`/tables/${encodeURIComponent(qr)}`);
  const [previous] = useState(() => localStorage.getItem(linkKey(qr)));

  if (error && !table) return <Shell><Notice tone="error">{error.message}</Notice></Shell>;
  if (!table) return <Shell><p>Finding your table</p></Shell>;
  return (
    <Shell>
      <h1 className="text-4xl font-extrabold tracking-tight">{table.label}</h1>
      <p className="mt-2 mb-8 max-w-prose text-lg">
        Choose your drinks, then pay at the counter. No account needed.{" "}
        {previous && <Link className="font-semibold text-enamel underline" to={`/track/${previous}`}>Track your last order</Link>}
        {!previous && !user && (
          <Link className="text-enamel underline" to={`/register?next=${encodeURIComponent(`/t/${qr}`)}`}>
            Become a member to order pickup
          </Link>
        )}
      </p>
      <DrinkPicker
        basketKey={`basket:${qr}`}
        action="Place order"
        onPlace={async (lines) => {
          const placed = await api<{ tracking_token: string }>(`/tables/${encodeURIComponent(qr)}/orders`, { lines });
          localStorage.setItem(linkKey(qr), placed.tracking_token);
          navigate(`/track/${placed.tracking_token}`);
        }}
      />
    </Shell>
  );
}

export function PickupOrder() {
  const { user } = useSession();
  const navigate = useNavigate();
  if (user && user.role !== "member") return <Navigate to={homeFor(user)} replace />;
  return (
    <Shell>
      <h1 className="text-4xl font-extrabold tracking-tight">Order ahead, pick up at the counter</h1>
      <p className="mt-2 mb-8 max-w-prose text-lg">
        {user ? "We start making your drinks once you have paid at the counter." : "Pickup orders need a free member account. At a table? Scan its QR code instead."}
      </p>
      <DrinkPicker
        basketKey="basket:pickup"
        action={user ? "Place pickup order" : "Sign in to order"}
        onPlace={async (lines) => {
          if (!user) {
            navigate("/login?next=/");
            // Leaves the basket in place for the return trip.
            return new Promise(() => {});
          }
          const order = await api<Order>("/member/orders", { lines });
          navigate(`/orders/${order.id}`);
        }}
      />
    </Shell>
  );
}
