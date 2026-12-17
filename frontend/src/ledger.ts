import { QueryClient } from "@tanstack/react-query";
export const cache = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: 30000 } },
});
export type User = { id: number; email: string; role: "admin" | "reviewer" };
export type Line = {
  invoice: string;
  vendor: string;
  sku: string;
  po: string;
  ordered: number;
  received: number;
  original_received?: number | null;
  combined_billed?: number | null;
  billed: number;
  price: number;
  rate: number;
  total: number;
  expected: number;
  variance: number;
  issues: string[];
  tolerance_notes?: string[];
};
type Batch = { id: number; created: string };
type Decision = "Approved" | "Rejected";
export type Page<T> = {
  items: T[];
  total: number;
  offset: number;
  limit: number;
};
type Review = {
  chain?: number[];
  completed_steps?: number;
  next_user?: number | null;
  id: number;
  invoice: string;
  vendor: string;
  lines: number[];
  duplicates: number[];
  total: number;
  status: Decision | "Pending" | "Superseded";
  replaces?: string | null;
  replaced_by?: string | null;
  correction_reason?: string | null;
  history: {
    status: Decision;
    email: string;
    comment: string;
    created: string;
  }[];
};
export function combine(batch: Batch, lines: Line[], reviews: Review[]) {
  return reviews.map((r) => {
    const items = r.lines.map((n) => lines[n]);
    const issues = [
      ...new Set([
        ...items.flatMap((l) => l.issues),
        ...(r.duplicates.length ? ["Possible duplicate"] : []),
      ]),
    ];
    return {
      ...r,
      batch: batch.id,
      date: batch.created,
      key: batch.id + "-" + r.id,
      items,
      issues,
      excess: items.reduce((s, l) => s + Math.max(0, l.variance), 0),
    };
  });
}
export type Invoice = ReturnType<typeof combine>[number];
export const money = (p: number) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: p % 100 ? 2 : 0,
    maximumFractionDigits: 2,
  }).format(p / 100);
export const date = (s: string) =>
  new Date(s.replace(" ", "T").replace(/Z$/, "") + "Z").toLocaleDateString(
    "en-IN",
    {
      day: "numeric",
      month: "short",
      year: "numeric",
      timeZone: "Asia/Kolkata",
    },
  );
export async function api<T>(
  path: string,
  body?: unknown,
  method = body ? "POST" : "GET",
): Promise<T> {
  const response = await fetch("/api/v1/" + path, {
    method,
    headers: { "X-MatchLedger": "1", "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (response.status === 401 && path === "auth/me") return null as T;
  if (response.status === 401 && path !== "auth/login") expire();
  if (!response.ok || data === null)
    throw new Error(
      typeof data?.detail === "string"
        ? data.detail
        : "Request failed (" + response.status + "). Please retry.",
    );
  return data;
}
export function expire() {
  cache.clear();
  location.hash = "/login";
  location.reload();
}
export async function load() {
  type RecordRow = Review & { batch: number; date: string; items: Line[] };
  const rows: Invoice[] = [];
  let offset = 0;
  while (true) {
    const result = await api<Page<RecordRow>>(
      "invoices?limit=100&offset=" + offset,
    );
    for (const r of result.items) {
      const [record] = combine({ id: r.batch, created: r.date }, r.items, [
        { ...r, lines: r.items.map((_, i) => i) },
      ]);
      rows.push({ ...record, lines: r.lines });
    }
    offset += result.items.length;
    if (!result.items.length || offset >= result.total) break;
  }
  return rows;
}
export function decide(r: Invoice, status: Decision, comment: string) {
  return api("batches/" + r.batch + "/reviews/" + r.id, {
    status,
    comment,
    revision: r.history.length,
  });
}
export const refresh = () =>
  Promise.all(
    ["ledger", "inbox", "audit"].map((k) =>
      cache.invalidateQueries({ queryKey: [k] }),
    ),
  );
export function metrics(rows: Invoice[]) {
  const flags = rows.filter((r) => r.issues.length);
  return {
    flags,
    percent: rows.length
      ? Math.round(100 * (1 - flags.length / rows.length)) + "%"
      : "—",
    flagged: flags.reduce((s, r) => s + r.total, 0),
    potential: flags.reduce((s, r) => s + r.excess, 0),
  };
}
export function csv(data: (string | number)[][]) {
  return data
    .map((row) =>
      row
        .map(
          (x) =>
            '"' +
            String(x)
              .replace(/^[\s]*[=+@-]/, (m) =>
                typeof x === "number" ? m : "'" + m,
              )
              .replaceAll('"', '""') +
            '"',
        )
        .join(","),
    )
    .join("\r\n");
}
export function download(name: string, data: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob(["\ufeff", data], { type: "text/csv;charset=utf-8" }),
  );
  a.download = name + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
export function report(rows: Invoice[]) {
  download(
    "MatchLedger",
    csv([
      [
        "Batch",
        "Invoice",
        "Vendor",
        "PO",
        "SKU",
        "Ordered",
        "Received",
        "Billed",
        "PO price",
        "Unit price",
        "Total INR",
        "Expected INR",
        "Variance INR",
        "Issues",
        "Tolerance notes",
        "Decision",
      ],
      ...rows.flatMap((r) =>
        r.items.map((l) => [
          r.batch,
          r.invoice,
          r.vendor,
          l.po,
          l.sku,
          l.ordered,
          l.received,
          l.billed,
          l.price / 100,
          l.rate / 100,
          l.total / 100,
          l.expected / 100,
          l.variance / 100,
          [
            ...l.issues,
            ...(r.duplicates.length ? ["Possible duplicate"] : []),
          ].join(", "),
          l.tolerance_notes?.join(", ") || "",
          r.status,
        ]),
      ),
    ]),
  );
}
export function vendors(rows: Invoice[]) {
  const groups = new Map<string, Invoice[]>();
  for (const r of rows) {
    const key = r.vendor.toLowerCase();
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key)!.push(r);
  }
  return [...groups]
    .map(([key, list]) => ({
      key,
      name: list[0].vendor,
      list,
      spend: list.reduce((s, r) => s + r.total, 0),
      risk: Math.round((metrics(list).flags.length * 100) / list.length),
    }))
    .sort((a, b) => b.spend - a.spend);
}

export function progress(
  r: Pick<Invoice, "chain" | "completed_steps" | "status">,
) {
  const n = r.chain?.length ?? 0,
    done = r.completed_steps ?? 0;
  if (r.status !== "Pending" || n < 2) return r.status;
  return (
    (done === 1 && n === 2
      ? "Awaiting second approval"
      : "Awaiting step " + (done + 1)) +
    " (" +
    done +
    "/" +
    n +
    ")"
  );
}

export function explain(line: Line) {
  const reasons: string[] = [];
  if (
    line.combined_billed &&
    line.issues.includes("Combined billing exceeds supply")
  )
    reasons.push(
      `Different bills claim ${line.combined_billed} units for this order line. The order is for ${line.ordered} units and ${line.received} have arrived. Check the bills together before approval.`,
    );
  if (line.billed > line.received)
    reasons.push(
      `The supplier billed for ${line.billed} units, but the receipt records ${line.received}. Verify delivery of the remaining ${line.billed - line.received}.`,
    );
  if (line.billed > line.ordered)
    reasons.push(
      `The invoice exceeds the order of ${line.ordered} by ${line.billed - line.ordered} units. Check for a revised purchase order.`,
    );
  if (line.rate !== line.price)
    reasons.push(
      `The billed unit price of ${money(line.rate)} is ${money(Math.abs(line.rate - line.price))} ${line.rate > line.price ? "above" : "below"} the agreed ${money(line.price)}. Check the agreed rate and any discounts.`,
    );
  if (reasons.length)
    reasons.push(
      `The expected amount is ${money(line.expected)}. ` +
        (line.variance === 0
          ? "Differences offset each other."
          : `The invoice is ${money(Math.abs(line.variance))} ${line.variance > 0 ? "above" : "below"} that amount.`),
    );
  return reasons.join(" ");
}
