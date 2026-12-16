import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowRight,
  FileText,
  PackageCheck,
  ReceiptText,
  RotateCcw,
  ShieldCheck,
  ScanLine,
  GitPullRequest,
  Layers3,
} from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api, cache, type User } from "./ledger";
import { Button } from "./components/ui/button";

export function Brand() {
  return (
    <Link to="/" className="brand">
      <span>
        <Layers3 size={21} />
      </span>
      MatchLedger
    </Link>
  );
}
export function Loading() {
  return (
    <div role="status" className="p-8 space-y-5">
      <span className="sr-only">Loading workspace</span>
      {[1, 2, 3].map((i) => (
        <div key={i} className="panel h-28 animate-pulse" />
      ))}
    </div>
  );
}
export function Failure({ message }: { message: string }) {
  return (
    <div className="panel mx-auto my-10 max-w-lg" role="alert">
      <h2>Couldn’t load this view</h2>
      <p>{message}</p>
      <button className="btn" onClick={() => location.reload()}>
        Try again
      </button>
    </div>
  );
}
function Demo() {
  const [play, replay] = useState(0);
  const [received, set] = useState(90);
  return (
    <div id="demo" className="demo">
      <div className="row">
        <strong>Three-way match</strong>
        <button
          className="icon"
          aria-label="Replay comparison"
          onClick={() => replay(play + 1)}
        >
          <RotateCcw />
        </button>
      </div>
      <p>Office laptops · ₹50,000 each</p>
      <div key={play}>
        {[FileText, PackageCheck, ReceiptText].map((Icon, i) => (
          <div className="doc" key={i}>
            <Icon />
            <div className="grow">
              {["Purchase order", "Goods receipt", "Supplier invoice"][i]}
              <div className="track">
                <div style={{ width: (i === 1 ? received : 100) + "%" }} />
              </div>
            </div>
            <b>{i === 1 ? received : 100}</b>
          </div>
        ))}
        <div className={"outcome " + (received === 90 ? "warn" : "good")}>
          <strong>
            {received === 90
              ? "10 laptops unaccounted for"
              : "All quantities match"}
          </strong>
          <b>{received === 90 ? "₹5,00,000 at risk" : "₹0 at risk"}</b>
        </div>
      </div>
      <button className="link" onClick={() => set(received === 90 ? 100 : 90)}>
        {received === 90
          ? "Simulate delivery of the remaining 10"
          : "Reset to 90 received"}{" "}
        →
      </button>
    </div>
  );
}
export function Landing({ user }: { user: User | null }) {
  const steps = [
    "Import your records",
    "Check each line",
    "Resolve exceptions",
  ];
  const to = user ? "/dashboard" : "/login";
  return (
    <div className="public">
      <header className="row">
        <Brand />
        <a
          className="wide"
          href="#/"
          onClick={(e) => {
            e.preventDefault();
            document.getElementById("steps")?.scrollIntoView();
          }}
        >
          How it works
        </a>
        <Link className="btn" to={to}>
          {user ? "Open workspace" : "Sign in"}
          <ArrowRight />
        </Link>
      </header>
      <main>
        <section className="hero">
          <div>
            <div className="eyebrow">Accounts payable · Three-way matching</div>
            <h1>
              Catch overbilling <em>before you pay.</em>
            </h1>
            <p>
              Compare purchase orders, deliveries and invoices in one place. See
              exactly what changed and who reviewed it.
            </p>
            <Link className="btn primary" to={to}>
              {user ? "Open dashboard" : "Get started"}
              <ArrowRight />
            </Link>
          </div>
          <Demo />
        </section>
        <section id="steps">
          <div className="eyebrow">How it works</div>
          <h2>From paperwork to a payment decision</h2>
          <div className="grid gap-6 md:grid-cols-3">
            {[ScanLine, ShieldCheck, GitPullRequest].map((Icon, i) => (
              <article key={i}>
                <Icon />
                <h3>{steps[i]}</h3>
                <p>
                  {
                    [
                      "Upload three CSV files or extract text from an invoice PDF for review.",
                      "Flag price changes, short deliveries and repeat invoices using your matching rules.",
                      "Compare each line, record a decision and export the results for your team.",
                    ][i]
                  }
                </p>
              </article>
            ))}
          </div>
          <Link to={to} className="link">
            Start reconciling →
          </Link>
        </section>
      </main>
    </div>
  );
}
const credentials = z.object({
  email: z.string().trim().email(),
  password: z.string().min(10).max(256),
});
export function Account({ team = false }: { team?: boolean }) {
  const navigate = useNavigate();
  const setup = useQuery({
    queryKey: ["setup"],
    queryFn: () => api<{ setup_required: boolean }>("auth/status"),
    enabled: !team,
    staleTime: 0,
  });
  const initial = !team && setup.data?.setup_required;
  const [role, setRole] = useState("reviewer");
  const [success, set] = useState("");
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors, isSubmitting },
  } = useForm({ resolver: zodResolver(credentials) });
  if (!team && setup.isPending) return <Loading />;
  if (!team && setup.error) return <Failure message={setup.error.message} />;
  return (
    <form
      className="panel stack"
      onSubmit={handleSubmit(async (data) => {
        set("");
        try {
          const u = await api<User>(
            team ? "users" : initial ? "auth/register" : "auth/login",
            team ? { ...data, role } : data,
          );
          if (team) {
            reset();
            set(u.email + " added");
            cache.invalidateQueries({ queryKey: ["users"] });
            return;
          }
          cache.removeQueries({ queryKey: ["setup"] });
          await cache.invalidateQueries({ queryKey: ["me"] });
          navigate("/dashboard");
        } catch (e) {
          setError("root", { message: (e as Error).message });
        }
      })}
    >
      {!team && <Brand />}
      <h2>
        {team
          ? "Add a user"
          : initial
            ? "Create your workspace"
            : "Welcome back"}
      </h2>
      <p>
        {team
          ? "Assign a role and share credentials privately."
          : initial
            ? "The first account is the administrator."
            : "Sign in to MatchLedger. Ask your administrator for a new account."}
      </p>
      <label>
        Email
        <input
          type="email"
          autoComplete="email"
          required
          {...register("email")}
        />
      </label>
      <label>
        Password
        <input
          type="password"
          autoComplete={team || initial ? "new-password" : "current-password"}
          required
          {...register("password")}
        />
      </label>
      {team && (
        <label>
          Role
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="reviewer">Reviewer</option>
            <option value="admin">Administrator</option>
          </select>
        </label>
      )}
      <small>
        {initial || team
          ? "12–256 characters, at least five distinct characters. Leave out your email."
          : "Use your existing password."}
      </small>
      <div role="alert" className="bad">
        {errors.root?.message ||
          errors.email?.message ||
          errors.password?.message}
      </div>
      <div role="status">{success}</div>
      <Button disabled={isSubmitting}>
        {team ? "Create user" : initial ? "Create administrator" : "Sign in"}
        <ArrowRight />
      </Button>
    </form>
  );
}
