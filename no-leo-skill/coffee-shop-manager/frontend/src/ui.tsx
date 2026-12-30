import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Link, NavLink, useNavigate } from "react-router";
import { api, useAction, type Status } from "./api";
import { homeFor, useSession } from "./session";

const BUTTON = {
  main: "bg-enamel text-white hover:bg-enamel-dark",
  quiet: "bg-white text-ink ring-1 ring-inset ring-line hover:ring-ink",
};
export const buttonClass = (kind: keyof typeof BUTTON = "main") =>
  `inline-flex min-h-11 items-center justify-center rounded-lg px-4 py-2 text-center font-semibold disabled:opacity-50 ${BUTTON[kind]}`;

export function Button({ kind, className = "", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { kind?: "main" | "quiet" }) {
  return <button type="button" {...props} className={`${buttonClass(kind)} ${className}`} />;
}

export function Notice({ tone = "info", children }: { tone?: "info" | "error"; children: ReactNode }) {
  return (
    <p
      role={tone === "error" ? "alert" : "status"}
      className={`rounded-lg border-l-4 bg-white px-4 py-3 ${tone === "error" ? "border-stop text-stop" : "border-enamel"}`}
    >
      {children}
    </p>
  );
}

export const STATUS: Record<Status, { label: string; className: string }> = {
  awaiting_payment: { label: "Awaiting payment", className: "bg-pay text-ink" },
  paid: { label: "Being made", className: "bg-enamel text-white" },
  ready: { label: "Ready", className: "bg-done text-white" },
  closed: { label: "Closed", className: "bg-line text-ink" },
};

export function StatusTag({ status }: { status: Status }) {
  const { label, className } = STATUS[status];
  return <span className={`inline-block rounded px-2 py-0.5 text-sm font-semibold whitespace-nowrap ${className}`}>{label}</span>;
}

const LINKS: Record<string, [string, string][]> = {
  member: [["/", "Order pickup"], ["/orders", "My orders"]],
  cashier: [["/cashier", "Open orders"], ["/cashier/new", "New walk-in"]],
  barista: [["/barista", "Drinks to make"], ["/barista/stock", "Stock"]],
  manager: [["/manager", "Dashboard"], ["/manager/tables", "Table codes"]],
};

export function Shell({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
  const { user, setUser } = useSession();
  const { busy, run } = useAction();
  const navigate = useNavigate();
  const width = wide ? "max-w-7xl" : "max-w-4xl";
  const links = user ? LINKS[user.assignment ?? user.role] ?? [] : [];
  const signOut = () =>
    run(async () => {
      await api("/auth/logout", undefined, "POST");
      setUser(null);
      navigate("/login");
    });
  return (
    <>
      <header className="no-print bg-enamel text-white">
        <div className={`mx-auto flex flex-wrap items-center gap-x-6 gap-y-1 px-4 py-2 ${width}`}>
          <Link to={user ? homeFor(user) : "/"} className="py-2 text-xl font-extrabold tracking-tight focus-visible:outline-white">
            Longpour
          </Link>
          <nav className="flex gap-x-5">
            {links.map(([to, label]) => (
              <NavLink
                key={to}
                to={to}
                end
                className={({ isActive }) =>
                  `border-b-2 py-2 focus-visible:outline-white ${isActive ? "border-white font-semibold" : "border-transparent hover:border-white/50"}`
                }
              >
                {label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-4">
            {user ? (
              <>
                <span className="hidden sm:inline">
                  {user.name}
                  {user.role !== "member" && `, ${user.assignment ?? user.role}`}
                </span>
                <button onClick={signOut} disabled={busy} className="py-2 underline underline-offset-4 focus-visible:outline-white">
                  Sign out
                </button>
              </>
            ) : (
              <Link to="/login" className="py-2 underline underline-offset-4 focus-visible:outline-white">
                Sign in
              </Link>
            )}
          </div>
        </div>
      </header>
      <main className={`mx-auto px-4 pt-6 pb-16 ${width}`}>{children}</main>
    </>
  );
}
