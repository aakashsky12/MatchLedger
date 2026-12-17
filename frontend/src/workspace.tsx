import { Resolution } from "./resolution";
import { Approvals, Audit, InboxFeed } from "./operations";
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import {
  Download,
  ChevronRight,
  Check,
  Search,
  ArrowLeft,
  Inbox,
  X,
  Clock3,
} from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  api,
  cache,
  date,
  decide,
  explain,
  progress,
  metrics,
  money,
  refresh,
  report,
  vendors,
  type Invoice,
  type User,
} from "./ledger";
import { Account, Loading, Failure } from "./public";
import { Button } from "./components/ui/button";
export function Empty({ text }: { text: string }) {
  return (
    <div className="empty">
      <Inbox />
      {text}
    </div>
  );
}
export function Badge({ label }: { label: string }) {
  return (
    <span
      className={
        "badge " +
        (["Matched", "Approved"].includes(label)
          ? "good"
          : label === "Rejected"
            ? "bad"
            : label === "Pending" || label.startsWith("Awaiting ")
              ? "neutral"
              : "warn")
      }
    >
      {label}
    </span>
  );
}
export function Table({
  rows,
  select,
}: {
  rows: Invoice[];
  select?: { ids: string[]; toggle: (id: string) => void };
}) {
  if (!rows.length) return <Empty text="No invoices in this view." />;
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {select && <th>Pick</th>}
            <th>Invoice</th>
            <th>Vendor</th>
            <th>Match result</th>
            <th>Decision</th>
            <th className="num">Billed</th>
            <th className="num">Excess</th>
            <th aria-label="View" />
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key}>
              {select && (
                <td>
                  <input
                    type="checkbox"
                    aria-label={"Select " + r.invoice + " batch " + r.batch}
                    checked={select.ids.includes(r.key)}
                    onChange={() => select.toggle(r.key)}
                  />
                </td>
              )}
              <td>
                <Link className="link" to={"/invoices/" + r.key}>
                  {r.invoice}
                </Link>
                <small>Batch {r.batch}</small>
              </td>
              <td>{r.vendor}</td>
              <td>
                <Badge label={r.issues[0] || "Matched"} />
                {r.issues.length > 1 && (
                  <small>+{r.issues.length - 1} more</small>
                )}
              </td>
              <td>
                <Badge label={progress(r)} />
              </td>
              <td className="num">{money(r.total)}</td>
              <td className="num">{money(r.excess)}</td>
              <td>
                <Link
                  aria-label={"Review " + r.invoice}
                  to={"/invoices/" + r.key}
                >
                  <ChevronRight />
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function Invoices({ rows }: { rows: Invoice[] }) {
  const [q, set] = useSearchParams();
  const [ids, pick] = useState<string[]>([]);
  const update = (key: string, v: string) => {
    q.set(key, v);
    if (key !== "page") {
      q.delete("page");
      pick([]);
    }
    set(q, { replace: true });
  };
  const filter = q.get("filter") || "",
    batch = q.get("batch") || "",
    search = q.get("q") || "",
    sort = q.get("sort") || "";
  const list = rows.filter(
    (r) =>
      (!batch || String(r.batch) === batch) &&
      (!filter ||
        (filter === "Flagged"
          ? r.issues.length
          : filter === "Matched"
            ? !r.issues.length
            : filter === "Duplicate"
              ? r.duplicates.length
              : r.status === filter)) &&
      [r.vendor, r.invoice, ...r.items.flatMap((l) => [l.po, l.sku])]
        .join(" ")
        .toLowerCase()
        .includes(search.toLowerCase()),
  );
  if (sort === "Amount") list.sort((a, b) => b.total - a.total);
  if (sort === "Excess") list.sort((a, b) => b.excess - a.excess);
  if (sort === "Vendor") list.sort((a, b) => a.vendor.localeCompare(b.vendor));
  const pages = Math.max(1, Math.ceil(list.length / 10)),
    page = Math.min(pages, Math.max(1, parseInt(q.get("page") || "1") || 1)),
    visible = list.slice(page * 10 - 10, page * 10);
  const selected = list.filter((r) => ids.includes(r.key));
  return (
    <>
      <div className="row">
        <h1>Invoices</h1>
        <button
          disabled={!list.length}
          className="btn"
          onClick={() => report(selected.length ? selected : list)}
        >
          <Download />
          Export {selected.length || "CSV"}
        </button>
      </div>
      <section className="panel flush">
        <div className="tools">
          <label className="search">
            <Search />
            <input
              aria-label="Search invoices"
              placeholder="Invoice, vendor, PO or SKU"
              value={search}
              onChange={(e) => update("q", e.target.value)}
            />
          </label>
          <select
            aria-label="Filter status"
            value={filter}
            onChange={(e) => update("filter", e.target.value)}
          >
            <option value="">All statuses</option>
            {[
              "Flagged",
              "Matched",
              "Duplicate",
              "Pending",
              "Approved",
              "Rejected",
              "Superseded",
            ].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
          <select
            aria-label="Filter batch"
            value={batch}
            onChange={(e) => update("batch", e.target.value)}
          >
            <option value="">All batches</option>
            {[...new Set(rows.map((r) => r.batch))].map((n) => (
              <option key={n} value={n}>
                Batch {n}
              </option>
            ))}
          </select>
          <select
            aria-label="Sort invoices"
            value={sort}
            onChange={(e) => update("sort", e.target.value)}
          >
            <option value="">Newest first</option>
            <option value="Amount">Highest amount</option>
            <option value="Excess">Highest excess</option>
            <option>Vendor</option>
          </select>
        </div>
        <div className="tools">
          <button className="link" onClick={() => pick(list.map((r) => r.key))}>
            Select all {list.length}
          </button>
          {!!selected.length && (
            <>
              <button onClick={() => pick([])}>Clear selection</button>
              <Link
                className="link"
                to={
                  "/invoices/" +
                  selected[0].key +
                  "?queue=" +
                  selected.map((r) => r.key).join(",")
                }
              >
                Review selected →
              </Link>
            </>
          )}
        </div>
        <Table
          rows={visible}
          select={{
            ids,
            toggle: (id) =>
              pick(
                ids.includes(id) ? ids.filter((k) => k !== id) : [...ids, id],
              ),
          }}
        />
        <div className="tools">
          <p className="grow">
            Page {page} of {pages} · {list.length} invoices
          </p>
          <button
            className="btn"
            disabled={page <= 1}
            onClick={() => update("page", String(page - 1))}
          >
            Previous
          </button>
          <button
            className="btn"
            disabled={page >= pages}
            onClick={() => update("page", String(page + 1))}
          >
            Next
          </button>
        </div>
      </section>
    </>
  );
}
export function Detail({ rows, user }: { rows: Invoice[]; user: User }) {
  const { id } = useParams(),
    [q] = useSearchParams();
  const r = rows.find((x) => x.key === id);
  if (!r) return <Empty text="Invoice unavailable" />;
  const queue = (q.get("queue") || "")
      .split(",")
      .filter((k) => rows.some((x) => x.key === k)),
    next = queue[queue.indexOf(r.key) + 1];
  return (
    <>
      <div className="row">
        <Link className="link" to="/invoices">
          <ArrowLeft />
          Invoices
        </Link>
        {next && (
          <Link className="link" to={"/invoices/" + next + "?" + q}>
            Next selected →
          </Link>
        )}
      </div>
      <div className="row">
        <div>
          <h1>{r.invoice}</h1>
          <p>
            {r.vendor} · Batch {r.batch} · {date(r.date)}
          </p>
        </div>
        <h2>{money(r.total)}</h2>
      </div>
      <Resolution
        key={r.key}
        invoice={r}
        previous={rows.find((bill) => bill.key === r.replaces)}
        user={user}
      />
      {!!r.duplicates.length && (
        <div className="panel warn">
          Same vendor and invoice number in{" "}
          {r.duplicates.map((n) => (
            <Link
              key={n}
              className="underline"
              to={
                "/invoices?batch=" + n + "&q=" + encodeURIComponent(r.invoice)
              }
            >
              batch {n}{" "}
            </Link>
          ))}
          . Verify before approval.
        </div>
      )}
      {r.items.map((l) => (
        <section className="panel" key={l.po + "-" + l.sku}>
          <div className="row">
            <h2>
              {l.sku} · {l.po}
            </h2>
            <Badge label={l.issues.join(" · ") || "Matched"} />
          </div>
          <div
            className="scroll"
            tabIndex={0}
            role="region"
            aria-label="Document comparison"
          >
            <table>
              <thead>
                <tr>
                  <th>Field</th>
                  <th>Purchase order</th>
                  <th>Goods receipt</th>
                  <th>Invoice</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th>Quantity</th>
                  <td>{l.ordered}</td>
                  <td className={l.received < l.billed ? "warn" : ""}>
                    {l.received}
                    {l.original_received != null && (
                      <small className="block muted">
                        Originally recorded as {l.original_received}
                      </small>
                    )}
                  </td>
                  <td
                    className={
                      l.billed > Math.min(l.ordered, l.received) ? "warn" : ""
                    }
                  >
                    {l.billed}
                  </td>
                </tr>
                <tr>
                  <th>Unit price</th>
                  <td>{money(l.price)}</td>
                  <td>—</td>
                  <td className={l.price !== l.rate ? "warn" : ""}>
                    {money(l.rate)}
                  </td>
                </tr>
                <tr>
                  <th>Total</th>
                  <td>{money(l.price * l.ordered)}</td>
                  <td>—</td>
                  <td>{money(l.total)}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p>
            Expected {money(l.expected)} · Variance {money(l.variance)}
          </p>
          {(l.issues.length > 0 || !!l.tolerance_notes?.length) && (
            <details className="mt-4 rounded-xl bg-[var(--soft)] p-4">
              <summary className="link font-medium">
                Explain this discrepancy
              </summary>
              <p className="mt-2">{explain(l)}</p>
            </details>
          )}
          {l.tolerance_notes?.map((n) => (
            <p key={n}>{n}</p>
          ))}
        </section>
      ))}
      <Review user={user} key={r.key + "-" + r.history.length} r={r} />
    </>
  );
}
function Review({ r, user }: { r: Invoice; user: User }) {
  const archived = r.status === "Superseded";
  const locked = archived || (!!r.chain?.length && r.next_user !== user.id);
  const overbilled = r.items.some((item) =>
    item.issues.includes("Combined billing exceeds supply"),
  );
  const [comment, set] = useState(""),
    [busy, wait] = useState(false);
  async function save(status: "Approved" | "Rejected") {
    if ((status === "Rejected" || r.duplicates.length) && !comment.trim())
      return toast.error("Enter a reason for this decision.");
    wait(true);
    try {
      await decide(r, status, comment);
      toast.success("Decision saved");
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      await refresh();
      wait(false);
    }
  }
  return (
    <div className="grid gap-5 md:grid-cols-2">
      <section className="panel stack">
        <div className="row">
          <h2>Review decision</h2>
          <Badge label={r.status} />
        </div>
        {!archived && !!r.chain?.length && (
          <div>
            <p>
              {r.completed_steps} of {r.chain.length} steps approved
            </p>
            <strong>
              {r.status === "Rejected"
                ? "Review closed"
                : !r.next_user
                  ? "Approval complete"
                  : locked
                    ? "Waiting for assigned reviewer #" + r.next_user
                    : "Your turn to review"}
            </strong>
            {r.status === "Rejected" && (
              <p>Approval starts a new round from step one.</p>
            )}
          </div>
        )}
        {overbilled && !archived && (
          <p className="warn">
            Resolve the combined billing issue before approval.
          </p>
        )}
        <label>
          Reviewer comment
          <textarea
            maxLength={500}
            disabled={archived}
            value={comment}
            onChange={(e) => set(e.target.value)}
            placeholder="Required for rejection or duplicate approval"
          />
        </label>
        <div className="flex gap-3">
          <Button
            disabled={locked || busy || overbilled || r.status === "Approved"}
            onClick={() => save("Approved")}
          >
            <Check />
            Approve
          </Button>
          <Button
            variant="destructive"
            disabled={locked || busy || r.status === "Rejected"}
            onClick={() => save("Rejected")}
          >
            <X />
            Reject
          </Button>
        </div>
      </section>
      <section className="panel stack">
        <h2>History</h2>
        {[...r.history].reverse().map((h, i) => (
          <div key={i} className="event">
            <Badge label={h.status} />
            <small>
              {h.email} · {date(h.created)}
            </small>
            <p>{h.comment}</p>
          </div>
        ))}
        <p className="link">
          <Clock3 />
          Imported {date(r.date)}
        </p>
      </section>
    </div>
  );
}
export function Vendors({ rows }: { rows: Invoice[] }) {
  const { id } = useParams(),
    groups = vendors(rows),
    v = groups.find((g) => g.key === id);
  const [q, set] = useState("");
  if (v)
    return (
      <>
        <Link className="link" to="/vendors">
          ← Vendors
        </Link>
        <h1>{v.name}</h1>
        <div className="panel">
          <h2>
            {money(v.spend)} billed · Risk {v.risk}/100
          </h2>
          <p>
            {metrics(v.list).flags.length} of {v.list.length} imported invoices
            flagged, including possible duplicates.
          </p>
        </div>
        <h2>Invoice history</h2>
        <div className="panel flush">
          <Table rows={v.list} />
        </div>
      </>
    );
  return (
    <>
      <h1>Vendors</h1>
      <p>
        Risk score is the percentage of imported invoices flagged, including
        repeat imports.
      </p>
      <div className="panel flush">
        <div className="tools">
          <input
            aria-label="Find a vendor"
            value={q}
            onChange={(e) => set(e.target.value)}
            placeholder="Find a vendor"
          />
        </div>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Vendor</th>
                <th>Invoices</th>
                <th>Billed</th>
                <th>Risk / 100</th>
              </tr>
            </thead>
            <tbody>
              {groups
                .filter((g) => g.key.includes(q.toLowerCase()))
                .map((g) => (
                  <tr key={g.key}>
                    <td>
                      <Link
                        className="link"
                        to={"/vendors/" + encodeURIComponent(g.key)}
                      >
                        {g.name}
                      </Link>
                    </td>
                    <td>{g.list.length}</td>
                    <td className="mono">{money(g.spend)}</td>
                    <td>{g.risk}</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
        {!groups.some((g) => g.key.includes(q.toLowerCase())) && (
          <Empty text="No vendors found" />
        )}
      </div>
    </>
  );
}
export function Notifications({ rows }: { rows: Invoice[] }) {
  return (
    <>
      <h1>Notifications</h1>
      <InboxFeed />
      <h2>Open exceptions</h2>
      <p>
        Pending exceptions from saved batches. Decisions clear these alerts.
      </p>
      <div className="panel flush">
        {rows.map((r) => (
          <Link key={r.key} className="notice row" to={"/invoices/" + r.key}>
            <div>
              <strong>
                {r.invoice} · {r.vendor}
              </strong>
              <p>
                {r.issues.join(" · ")} · Batch {r.batch} · {date(r.date)}
              </p>
            </div>
            <ChevronRight />
          </Link>
        ))}
        {!rows.length && <Empty text="No outstanding exceptions" />}
      </div>
    </>
  );
}
type Rules = {
  price_tolerance_percent: number;
  quantity_tolerance_percent: number;
};
export function Settings({
  user,
  dark,
  toggle,
}: {
  user: User;
  dark: boolean;
  toggle: () => void;
}) {
  const admin = user.role === "admin";
  const rules = useQuery({
    queryKey: ["rules"],
    queryFn: () => api<Rules>("settings/matching"),
    enabled: admin,
  });
  const users = useQuery({
    queryKey: ["users"],
    queryFn: () => api<User[]>("users"),
    enabled: admin,
  });
  if (!admin)
    return (
      <>
        <h1>Settings</h1>
        <div className="panel row">
          <h2>Appearance</h2>
          <button className="btn" onClick={toggle}>
            Use {dark ? "light" : "dark"} theme
          </button>
        </div>
        <div className="panel">
          <h2>Reviewer</h2>
          <p>{user.email}</p>
          <p>Ask your administrator to change match rules or accounts.</p>
        </div>
      </>
    );
  if (rules.error || users.error)
    return <Failure message={(rules.error || users.error)!.message} />;
  if (!rules.data) return <Loading />;
  return (
    <>
      <h1>Settings</h1>
      <div className="panel row">
        <h2>Appearance</h2>
        <button className="btn" onClick={toggle}>
          Use {dark ? "light" : "dark"} theme
        </button>
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <form
          className="panel stack"
          onSubmit={async (e) => {
            e.preventDefault();
            const data = new FormData(e.currentTarget);
            try {
              const result = await api<Rules>(
                "settings/matching",
                Object.fromEntries([...data].map(([k, v]) => [k, Number(v)])),
                "PUT",
              );
              cache.setQueryData(["rules"], result);
              toast.success("Rules saved for future imports");
            } catch (e) {
              toast.error((e as Error).message);
            }
          }}
        >
          <h2>Match rules</h2>
          <p>New imports only. Previous results stay unchanged.</p>
          {(
            ["price_tolerance_percent", "quantity_tolerance_percent"] as const
          ).map((k, i) => (
            <label key={k}>
              {i ? "Quantity overage" : "Unit price variance"} (%)
              <input
                disabled={!admin}
                name={k}
                required
                type="number"
                min="0"
                max="100"
                step=".01"
                defaultValue={rules.data[k]}
              />
            </label>
          ))}
          {admin && <Button>Save rules</Button>}
        </form>
        {admin && <Account team />}
      </div>
      {users.data && (
        <>
          <Approvals users={users.data} />
          <Audit users={users.data} />
        </>
      )}
      {admin && (
        <div className="panel stack">
          <h2>Users and roles</h2>
          {users.data?.map((u) => (
            <div className="row" key={u.id}>
              {u.email}
              <Badge label={u.role} />
            </div>
          ))}
        </div>
      )}
    </>
  );
}
