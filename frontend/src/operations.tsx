import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, cache, date, type User, type Page } from "./ledger";
import { Button } from "./components/ui/button";
import { Loading, Failure } from "./public";
type Rule = { threshold_paise: number; approvers: number[] };
type Policy = { rules: Rule[] };
type Event = {
  id: number;
  actor: number | null;
  action: string;
  target: string;
  created: string;
  details: Record<string, unknown>;
};
type Notice = {
  id: number;
  message: string;
  batch_id: number;
  first_line: number | null;
  seen: boolean;
  created: string;
};
export function useUnread() {
  return useQuery({
    queryKey: ["inbox", "count"],
    queryFn: () => api<Page<Notice>>("notifications?unread=true&limit=1"),
    refetchInterval: 60000,
  });
}
function Pager({
  offset,
  total,
  set,
}: {
  offset: number;
  total: number;
  set: (n: number) => void;
}) {
  return (
    <div className="row">
      <small>{total} events</small>
      <div className="flex gap-2">
        <button
          className="btn"
          disabled={!offset}
          onClick={() => set(offset - 10)}
        >
          Newer
        </button>
        <button
          className="btn"
          disabled={offset + 10 >= total}
          onClick={() => set(offset + 10)}
        >
          Older
        </button>
      </div>
    </div>
  );
}
export function InboxFeed() {
  const [offset, set] = useState(0);
  const { data, error } = useQuery({
    queryKey: ["inbox", offset],
    queryFn: () => api<Page<Notice>>("notifications?limit=10&offset=" + offset),
    refetchInterval: 60000,
  });
  if (error) return <Failure message={error.message} />;
  if (!data) return <Loading />;
  return (
    <section className="panel stack">
      <h2>My inbox</h2>
      {!data.total && (
        <p>Assignments, import confirmations and decisions will appear here.</p>
      )}
      {data.items.map((n) => (
        <div key={n.id} className="row event">
          <div>
            <Link
              className="link"
              to={
                n.first_line === null
                  ? "/invoices?batch=" + n.batch_id
                  : "/invoices/" + n.batch_id + "-" + n.first_line
              }
            >
              {n.message}
            </Link>
            <small>
              {date(n.created)} · Batch {n.batch_id}
            </small>
          </div>
          {n.seen ? (
            <small>Read</small>
          ) : (
            <button
              className="btn"
              onClick={async () => {
                try {
                  await api("notifications/" + n.id + "/read", {});
                  await cache.invalidateQueries({ queryKey: ["inbox"] });
                } catch (e) {
                  toast.error((e as Error).message);
                }
              }}
            >
              Mark as read
            </button>
          )}
        </div>
      ))}
      {!!data.total && <Pager offset={offset} total={data.total} set={set} />}
    </section>
  );
}
export function Audit({ users }: { users: User[] }) {
  const [offset, set] = useState(0);
  const { data, error } = useQuery({
    queryKey: ["audit", offset],
    queryFn: () => api<Page<Event>>("audit?limit=10&offset=" + offset),
    staleTime: 0,
  });
  if (error) return <Failure message={error.message} />;
  if (!data) return <Loading />;
  return (
    <details className="panel">
      <summary>
        <strong>Audit history</strong> · {data.total} events
      </summary>
      {data.items.map((e) => (
        <details key={e.id} className="event my-4">
          <summary>
            {e.action.replaceAll(".", " ")} · {e.target}
          </summary>
          <small>
            {users.find((u) => u.id === e.actor)?.email || "System"} ·{" "}
            {e.created} UTC
          </small>
          <pre className="text-xs whitespace-pre-wrap">
            {JSON.stringify(e.details, null, 2)}
          </pre>
        </details>
      ))}
      <Pager offset={offset} total={data.total} set={set} />
    </details>
  );
}
export function Approvals({ users }: { users: User[] }) {
  const { data, error } = useQuery({
    queryKey: ["policy"],
    queryFn: () => api<Policy>("settings/approvals"),
  });
  const [draft, edit] = useState<Rule[] | null>(null);
  const [saving, wait] = useState(false);
  if (error) return <Failure message={error.message} />;
  if (!data) return <Loading />;
  const rules = draft ?? data.rules;
  const update = (index: number, r: Rule) =>
    edit(rules.map((x, i) => (i === index ? r : x)));
  return (
    <form
      className="panel stack"
      onSubmit={async (e) => {
        e.preventDefault();
        if (
          rules.some(
            (r, i) =>
              new Set(r.approvers).size !== r.approvers.length ||
              !r.approvers.every(Boolean) ||
              (i > 0 && rules[i - 1].threshold_paise >= r.threshold_paise),
          )
        )
          return toast.error(
            "Choose distinct reviewers and increasing thresholds.",
          );
        wait(true);
        try {
          const result = await api<Policy>(
            "settings/approvals",
            { rules },
            "PUT",
          );
          cache.setQueryData(["policy"], result);
          edit(null);
          cache.invalidateQueries({ queryKey: ["audit"] });
          toast.success("Approval rules saved");
        } catch (e) {
          toast.error((e as Error).message);
        } finally {
          wait(false);
        }
      }}
    >
      <div className="row">
        <h2>Approval chains</h2>
        <button
          type="button"
          className="btn"
          disabled={users.length < 2 || rules.length >= 20 || saving}
          onClick={() =>
            edit([
              ...rules,
              {
                threshold_paise:
                  (rules.at(-1)?.threshold_paise ?? 0) + 10000000,
                approvers: [0, 0],
              },
            ])
          }
        >
          Add threshold
        </button>
      </div>
      <p>
        New imports use the highest threshold reached by the invoice total.
        Reviewers act in order. Below the first threshold, one reviewer can
        decide.
      </p>
      {users.length < 2 && <p>Add a second account to configure a chain.</p>}
      {!rules.length && <p>Single review for every invoice.</p>}
      {rules.map((r, i) => (
        <fieldset
          key={i}
          className="stack border-t border-slate-300 pt-4"
          disabled={saving}
        >
          <div className="row">
            <label>
              From ₹ (inclusive)
              <input
                type="number"
                min="0"
                max="90071992547409"
                step=".01"
                required
                defaultValue={r.threshold_paise / 100}
                key={rules.length + "-" + i}
                onChange={(e) =>
                  update(i, {
                    ...r,
                    threshold_paise: Math.round(Number(e.target.value) * 100),
                  })
                }
              />
            </label>
            <button
              type="button"
              className="link"
              onClick={() => edit(rules.filter((_, j) => i !== j))}
            >
              Remove threshold
            </button>
          </div>
          <div className="flex flex-wrap gap-4">
            {r.approvers.map((id, j) => (
              <label key={j}>
                Step {j + 1}
                <select
                  required
                  value={id || ""}
                  onChange={(e) =>
                    update(i, {
                      ...r,
                      approvers: r.approvers.map((x, k) =>
                        k === j ? Number(e.target.value) : x,
                      ),
                    })
                  }
                >
                  <option value="">Choose account</option>
                  {users.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.email}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </div>
          <div className="flex gap-4">
            <button
              className="link"
              type="button"
              disabled={r.approvers.length >= 8}
              onClick={() =>
                update(i, { ...r, approvers: [...r.approvers, 0] })
              }
            >
              Add step
            </button>
            <button
              type="button"
              className="link"
              disabled={r.approvers.length <= 2}
              onClick={() =>
                update(i, { ...r, approvers: r.approvers.slice(0, -1) })
              }
            >
              Remove last step
            </button>
          </div>
        </fieldset>
      ))}
      <Button disabled={saving || draft === null}>Save approval rules</Button>
    </form>
  );
}
