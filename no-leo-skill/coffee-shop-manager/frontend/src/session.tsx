import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router";
import { api, type User } from "./api";
import { Button, Notice } from "./ui";

type Session = { user: User | null; setUser: (user: User | null) => void };
const Context = createContext<Session>(null!);
export const useSession = () => useContext(Context);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>();
  const [error, setError] = useState<string>();
  const load = () => {
    setError(undefined);
    api<User | null>("/auth/me").then(setUser, (e) => setError(e.message));
  };
  useEffect(load, []);
  if (error) {
    return (
      <div className="mx-auto grid max-w-md gap-4 p-6">
        <Notice tone="error">{error}</Notice>
        <Button onClick={load}>Try again</Button>
      </div>
    );
  }
  if (user === undefined) return null;
  return <Context value={{ user, setUser }}>{children}</Context>;
}

/** The screen each account works from. */
export function homeFor(user: User) {
  if (user.role === "manager") return "/manager";
  if (user.role === "staff") return `/${user.assignment}`;
  return "/";
}

/** Convenience only: the server checks the role on every request. */
export function Only({ who, children }: { who: "manager" | "cashier" | "barista" | "member"; children: ReactNode }) {
  const { user } = useSession();
  const location = useLocation();
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent(location.pathname)}`} replace />;
  if ((user.assignment ?? user.role) !== who) return <Navigate to={homeFor(user)} replace />;
  return children;
}
