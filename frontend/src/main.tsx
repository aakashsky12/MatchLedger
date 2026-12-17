import { useUnread } from "./operations";
import { createRoot } from "react-dom/client";
import { lazy, Suspense, useEffect, useState } from "react";
import {
  HashRouter,
  Routes,
  Route,
  NavLink,
  Link,
  Navigate,
  useLocation,
} from "react-router-dom";
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import {
  LayoutDashboard,
  Files,
  Building2,
  UploadCloud,
  Bell,
  Settings2,
  Moon,
  Sun,
  LogOut,
  Menu,
  ChevronRight,
  PanelLeftClose,
} from "lucide-react";
import { toast, Toaster } from "sonner";
import { cache, api, load, expire, type User } from "./ledger";
import { Landing, Account, Brand, Failure, Loading } from "./public";
import {
  Invoices,
  Detail,
  Vendors,
  Notifications,
  Settings,
} from "./workspace";
const Upload = lazy(() => import("./upload"));
import "@fontsource-variable/inter/index.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "./style.css";
const Dashboard = lazy(() => import("./dashboard"));
const links = [
  ["dashboard", "Overview", LayoutDashboard],
  ["invoices", "Invoices", Files],
  ["vendors", "Vendors", Building2],
  ["upload", "Upload", UploadCloud],
  ["notifications", "Notifications", Bell],
  ["settings", "Settings", Settings2],
] as const;
function Workspace({
  user,
  dark,
  toggle,
}: {
  user: User;
  dark: boolean;
  toggle: () => void;
}) {
  const unread = useUnread().data?.total || 0;
  const ledger = useQuery({ queryKey: ["ledger", user.id], queryFn: load });
  const [open, set] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => {
    set(false);
    window.scrollTo(0, 0);
    document
      .querySelector<HTMLElement>("#content")
      ?.focus({ preventScroll: true });
  }, [pathname]);
  useEffect(() => {
    const media = matchMedia("(max-width:1000px)");
    const close = () => set(false);
    media.addEventListener("change", close);
    return () => media.removeEventListener("change", close);
  }, []);
  const rows = ledger.data || [];
  const active = rows.filter((r) => r.status !== "Superseded");
  const alerts = rows.filter((r) => r.issues.length && r.status === "Pending");
  const name = links.find(([url]) => pathname.startsWith("/" + url))?.[1];
  return (
    <div
      className="shell"
      onKeyDown={(e) => {
        if (e.key === "Escape" && open) {
          set(false);
          requestAnimationFrame(() =>
            document.querySelector<HTMLButtonElement>(".bar .mobile")?.focus(),
          );
        }
      }}
    >
      <a
        href="#content"
        className="sr-only focus:not-sr-only"
        onClick={(e) => {
          e.preventDefault();
          document.getElementById("content")?.focus();
        }}
      >
        Skip navigation
      </a>
      {open && (
        <button
          className="shade"
          onClick={() => set(false)}
          aria-label="Dismiss menu"
        />
      )}
      <aside className={open ? "open" : ""}>
        <div className="row">
          <Brand />
          <button
            className="mobile"
            aria-label="Close navigation"
            onClick={() => set(false)}
          >
            <PanelLeftClose />
          </button>
        </div>
        <nav>
          <small>Workspace</small>
          {links.map(([url, label, Icon]) => (
            <NavLink onClick={() => set(false)} key={url} to={"/" + url}>
              <Icon />
              {label}
              {url === "notifications" && unread > 0 && <b>{unread}</b>}
            </NavLink>
          ))}
        </nav>
        <div className="account">
          <div className="flex gap-3 items-center">
            <span className="avatar">
              {user.email.slice(0, 2).toUpperCase()}
            </span>
            <div className="truncate">
              {user.email}
              <p>{user.role === "admin" ? "Administrator" : "Reviewer"}</p>
            </div>
          </div>
          <button
            onClick={async () => {
              try {
                await api("auth/logout", {});
                expire();
              } catch {
                toast.error("Sign out failed. Try again.");
              }
            }}
          >
            <LogOut />
            Sign out
          </button>
        </div>
      </aside>
      <div className="body" inert={open}>
        <header className="bar">
          <button
            className="mobile icon"
            aria-label="Open navigation"
            aria-expanded={open}
            onClick={() => {
              set(true);
              requestAnimationFrame(() =>
                document
                  .querySelector<HTMLButtonElement>("aside .mobile")
                  ?.focus(),
              );
            }}
          >
            <Menu />
          </button>
          <span className="wide">Accounts payable</span>
          <ChevronRight className="wide" />
          <strong>{name}</strong>
          <div className="grow" />
          <button className="icon" aria-label="Toggle theme" onClick={toggle}>
            {dark ? <Sun /> : <Moon />}
          </button>
          <Link
            to="/notifications"
            className="icon relative"
            aria-label="Notifications"
          >
            {!!unread && <i />}
            <Bell />
          </Link>
          <Link to="/settings" aria-label="Account settings" className="avatar">
            {user.email.slice(0, 2).toUpperCase()}
          </Link>
        </header>
        <main tabIndex={-1} id="content">
          <Suspense fallback={<Loading />}>
            {ledger.isPending ? (
              <Loading />
            ) : ledger.error ? (
              <Failure message={ledger.error.message} />
            ) : (
              <Routes>
                <Route
                  path="/dashboard"
                  element={<Dashboard rows={active} user={user} />}
                />
                <Route path="/invoices" element={<Invoices rows={rows} />} />
                <Route
                  path="/invoices/:id"
                  element={<Detail user={user} rows={rows} />}
                />
                <Route
                  path="/vendors/:id?"
                  element={<Vendors rows={active} />}
                />
                <Route path="/upload" element={<Upload user={user} />} />
                <Route
                  path="/notifications"
                  element={<Notifications rows={alerts} />}
                />
                <Route
                  path="/settings"
                  element={<Settings user={user} dark={dark} toggle={toggle} />}
                />
                <Route
                  path="*"
                  element={<Navigate to="/dashboard" replace />}
                />
              </Routes>
            )}
          </Suspense>
        </main>
      </div>
    </div>
  );
}
function App() {
  const [dark, set] = useState(localStorage.theme === "dark");
  const toggle = () => {
    localStorage.theme = dark ? "light" : "dark";
    set(!dark);
  };
  const {
    data: user,
    error,
    isPending,
  } = useQuery({
    queryKey: ["me"],
    queryFn: () => api<User | null>("auth/me"),
  });
  return (
    <div data-theme={dark ? "dark" : "light"}>
      <Toaster theme={dark ? "dark" : "light"} />
      {isPending ? (
        <Loading />
      ) : error ? (
        <Failure message={error.message} />
      ) : (
        <Routes>
          <Route path="/" element={<Landing user={user} />} />
          <Route
            path="/login"
            element={
              user ? (
                <Navigate to="/dashboard" replace />
              ) : (
                <main className="auth">
                  <Account />
                </main>
              )
            }
          />
          <Route
            path="*"
            element={
              user ? (
                <Workspace user={user} dark={dark} toggle={toggle} />
              ) : (
                <Navigate to="/login" replace />
              )
            }
          />
        </Routes>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={cache}>
    <HashRouter>
      <App />
    </HashRouter>
  </QueryClientProvider>,
);
