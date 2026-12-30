import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";
import { api, useAction, type User } from "../api";
import { homeFor, useSession } from "../session";
import { Button, Notice, Shell } from "../ui";

function Field({ label, hint, ...props }: React.InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string }) {
  return (
    <label className="grid gap-1">
      <span className="font-semibold">{label}</span>
      <input required {...props} className="min-h-12 rounded-lg bg-white px-3 text-lg ring-1 ring-line ring-inset" />
      {hint && <span className="text-soft">{hint}</span>}
    </label>
  );
}

export function Account({ mode }: { mode: "login" | "register" }) {
  const joining = mode === "register";
  const { user, setUser } = useSession();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { busy, error, run } = useAction();
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const next = params.get("next");
  // Only paths inside this app: "//host" would leave it.
  const safeNext = next && /^\/(?!\/)/.test(next) ? next : null;
  const destination = (u: User) => (u.role === "member" && safeNext) || homeFor(u);

  if (user && !busy) return <Navigate to={destination(user)} replace />;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    run(async () => {
      const { name, ...credentials } = form;
      const signedIn = await api<User>(`/auth/${mode}`, joining ? { name, ...credentials } : credentials);
      setUser(signedIn);
      navigate(destination(signedIn), { replace: true });
    });
  };
  const bind = (key: keyof typeof form) => ({
    value: form[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [key]: e.target.value }),
  });

  return (
    <Shell>
      <form onSubmit={submit} className="mx-auto grid max-w-sm gap-5 pt-4">
        <h1 className="text-4xl font-extrabold tracking-tight">{joining ? "Become a member" : "Sign in"}</h1>
        {joining && <p className="text-lg">Order pickup from anywhere and keep your order history.</p>}
        {error && <Notice tone="error">{error}</Notice>}
        {joining && <Field label="Name" hint="We call this out when your order is ready." autoComplete="name" maxLength={80} {...bind("name")} />}
        <Field label="Email" type="email" autoComplete="email" {...bind("email")} />
        <Field
          label="Password" type="password" autoComplete={joining ? "new-password" : "current-password"}
          minLength={joining ? 8 : undefined} hint={joining ? "At least 8 characters." : undefined} {...bind("password")}
        />
        <Button type="submit" disabled={busy}>{joining ? "Create account" : "Sign in"}</Button>
        <p>
          {joining ? "Already a member? " : "New here? "}
          <Link className="text-enamel underline" to={`/${joining ? "login" : "register"}${safeNext ? `?next=${encodeURIComponent(safeNext)}` : ""}`}>
            {joining ? "Sign in" : "Become a member"}
          </Link>
        </p>
      </form>
    </Shell>
  );
}
