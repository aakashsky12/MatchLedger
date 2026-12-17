import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileSearch, Plus, Trash2 } from "lucide-react";
import { Button } from "./components/ui/button";
import { api, csv, download } from "./ledger";

type Cell = {
  value: string;
  confidence: number;
  evidence: string;
  source: string;
};
type RecordFields = Record<string, Cell>;
type Draft = {
  fields: RecordFields;
  items: RecordFields[];
  warnings: string[];
  mode: "local-ai" | "rules";
};
const labels: Record<string, string> = {
  vendor: "Vendor",
  invoice: "Invoice number",
  date: "Date",
  tax: "GST / tax (₹)",
  total: "Total (₹)",
  description: "Description",
  quantity: "Quantity",
  unit_price: "Unit price (₹)",
  amount: "Amount (₹)",
};
const columns = ["description", "quantity", "unit_price", "amount"];
const header = ["vendor", "invoice", "date", "tax", "total"];
function Field({ cell, name, id }: { cell?: Cell; name: string; id: string }) {
  const [value, edit] = useState(cell?.value ?? "");
  const changed = value !== (cell?.value ?? "");
  const score = cell?.confidence ?? 0;
  const flag = !changed && score < 80;
  return (
    <div className="min-w-0">
      <label>
        <span className="flex flex-wrap justify-between items-center gap-1">
          {labels[name]}
          <span
            className={
              "rounded-md px-2 py-0.5 text-xs " +
              (flag ? "warn" : changed ? "neutral" : "good")
            }
          >
            {changed
              ? "Edited"
              : score
                ? (flag ? "Check · " : "") + score + "/100"
                : "Missing"}
          </span>
        </span>
        <input
          aria-label={labels[name]}
          name={id}
          value={value}
          maxLength={180}
          onChange={(e) => edit(e.target.value)}
          placeholder="Enter manually"
          style={flag ? { borderColor: "var(--amber)" } : undefined}
        />
      </label>
      {cell?.evidence && (
        <details className="mt-1 text-xs">
          <summary className="link">
            Source ·{" "}
            {cell.source === "both"
              ? "AI + label"
              : cell.source === "model"
                ? "AI"
                : cell.source}
          </summary>
          <p className="mt-1">{cell.evidence}</p>
        </details>
      )}
    </div>
  );
}
function Editor({ draft, text }: { draft: Draft; text: string }) {
  const [ids, setIds] = useState(draft.items.map((_, i) => i));
  const [next, setNext] = useState(ids.length);
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        const data = new FormData(e.currentTarget);
        const values = header.map((k) => String(data.get(labels[k]) ?? ""));
        const rows = ids.map((i) => [
          ...values,
          ...columns.map((k) => String(data.get(i + "-" + k) ?? "")),
        ]);
        download(
          "reviewed-fields",
          csv([
            [...header, ...columns].map((k) => labels[k]),
            ...(rows.length ? rows : [values.concat(["", "", "", ""])]),
          ]),
        );
      }}
    >
      <div className="row">
        <span className="badge neutral">
          {draft.mode === "local-ai"
            ? "Local AI + source checks"
            : "Label suggestions only"}
        </span>
        <small>Draft only · No invoice created</small>
      </div>
      <p>
        Scores reflect source agreement, not accuracy probabilities. Check
        values under 80 and compare every field with the PDF before export.
      </p>
      {!!draft.warnings.length && (
        <div className="warn rounded-xl p-4 text-sm" role="status">
          <strong>Original extraction checks</strong>
          {draft.warnings.map((w) => (
            <div key={w}>{w}</div>
          ))}
        </div>
      )}
      <div className="grid gap-6 md:grid-cols-2">
        <label className="min-w-0">
          Source text
          <textarea className="source" readOnly value={text} />
        </label>
        <div className="stack">
          {header.map((k) => (
            <Field key={k} id={labels[k]} name={k} cell={draft.fields[k]} />
          ))}
        </div>
      </div>
      <div className="row">
        <h2>Line items · {ids.length}</h2>
        <Button
          type="button"
          variant="outline"
          onClick={() => {
            setIds([...ids, next]);
            setNext(next + 1);
          }}
        >
          <Plus size={16} />
          Add item
        </Button>
      </div>
      {ids.map((id, index) => (
        <fieldset className="draft-line" key={id}>
          <legend className="sr-only">Item {index + 1}</legend>
          {columns.map((k) => (
            <Field
              key={k}
              name={k}
              id={id + "-" + k}
              cell={draft.items[id]?.[k]}
            />
          ))}
          <button
            type="button"
            className="btn"
            aria-label={"Remove item " + (index + 1)}
            onClick={() => setIds(ids.filter((n) => n !== id))}
          >
            <Trash2 size={16} />
          </button>
        </fieldset>
      ))}
      <div className="row">
        <p>Edits stay on this page until you download the CSV.</p>
        <Button>Download reviewed fields</Button>
      </div>
    </form>
  );
}
export function Preview({ text }: { text: string }) {
  const [draftId] = useState(() => crypto.randomUUID());
  const query = useQuery({
    queryKey: ["invoice-draft", draftId],
    queryFn: () => api<Draft>("documents/analyze", { text }),
    gcTime: 0,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  return (
    <section className="panel stack">
      <h2 className="flex gap-2 items-center">
        <FileSearch size={20} />
        Review extracted text
      </h2>
      {query.isPending ? (
        <p role="status">Checking fields and totals locally…</p>
      ) : query.isError ? (
        <>
          <p role="alert">
            Field analysis failed. Your extracted text is still available.
          </p>
          <Button onClick={() => query.refetch()}>Retry analysis</Button>
          <Editor
            draft={{ mode: "rules", fields: {}, items: [], warnings: [] }}
            text={text}
          />
        </>
      ) : (
        <Editor draft={query.data} text={text} />
      )}
    </section>
  );
}
