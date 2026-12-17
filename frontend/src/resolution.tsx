import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { api, money, refresh, type Invoice, type User } from "./ledger";

export function Resolution({
  invoice,
  previous,
  user,
}: {
  invoice: Invoice;
  previous?: Invoice;
  user: User;
}) {
  return (
    <>
      {invoice.replaced_by && (
        <section className="panel warn">
          <h2>Bill replaced</h2>
          <p>This bill remains in the audit history and cannot be approved.</p>
          <Link className="link" to={"/invoices/" + invoice.replaced_by}>
            Open corrected bill →
          </Link>
        </section>
      )}
      {invoice.replaces && (
        <section className="panel stack">
          <h2>Corrected bill</h2>
          <p>{invoice.correction_reason}</p>
          {previous && (
            <p>
              Original {money(previous.total)} · Corrected{" "}
              {money(invoice.total)}
            </p>
          )}
          {previous && (
            <ul className="grid gap-2">
              {invoice.items.map((line, i) => {
                const old = previous.items[i];
                if (
                  !old ||
                  (old.billed === line.billed && old.rate === line.rate)
                )
                  return null;
                return (
                  <li key={i}>
                    <strong>{line.sku}</strong>
                    {old.billed !== line.billed && (
                      <span>
                        {" "}
                        · Quantity {old.billed} → {line.billed}
                      </span>
                    )}
                    {old.rate !== line.rate && (
                      <span>
                        {" "}
                        · Unit price {money(old.rate)} → {money(line.rate)}
                      </span>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          <Link className="link" to={"/invoices/" + invoice.replaces}>
            Open original bill →
          </Link>
        </section>
      )}
      {user.role === "admin" && !invoice.replaced_by && (
        <section className="panel stack">
          <h2>Resolve this bill</h2>
          {invoice.status !== "Approved" && (
            <CorrectionForm invoice={invoice} />
          )}
          <ReceiptForm invoice={invoice} />
        </section>
      )}
    </>
  );
}

function CorrectionForm({ invoice }: { invoice: Invoice }) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setBusy(true);
    try {
      const result = await api<{ batch: number; id: number }>(
        `invoices/${invoice.batch}/${invoice.id}/correction`,
        {
          invoice: fields.get("invoice"),
          reason: fields.get("reason"),
          revision: invoice.history.length,
          lines: invoice.items.map((_, i) => ({
            billed: Number(fields.get("billed-" + i)),
            rate_paise: Math.round(Number(fields.get("rate-" + i)) * 100),
          })),
        },
      );
      await refresh();
      toast.success("Corrected bill saved for review.");
      navigate(`/invoices/${result.batch}-${result.id}`);
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <details>
      <summary className="link">Replace with a corrected bill</summary>
      <form className="stack mt-3" onSubmit={submit}>
        <p>
          Enter the quantities and prices on the supplier’s corrected bill. The
          original bill stays in history.
        </p>
        <label>
          Corrected invoice number
          <input
            name="invoice"
            defaultValue={invoice.invoice}
            required
            maxLength={64}
          />
        </label>
        {invoice.items.map((line, i) => (
          <fieldset className="grid gap-3 sm:grid-cols-2" key={i}>
            <legend>
              {line.sku} · {line.po}
            </legend>
            <label>
              Corrected quantity
              <input
                name={"billed-" + i}
                type="number"
                min={1}
                max={99999}
                step={1}
                defaultValue={line.billed}
                required
              />
            </label>
            <label>
              Corrected unit price (₹)
              <input
                name={"rate-" + i}
                type="number"
                min={0}
                max={999999.99}
                step="0.01"
                defaultValue={(line.rate / 100).toFixed(2)}
                required
              />
            </label>
          </fieldset>
        ))}
        <label>
          Reason for correction
          <textarea name="reason" required maxLength={500} />
        </label>
        <button type="submit" className="btn" disabled={busy}>
          {busy ? "Saving…" : "Save corrected bill"}
        </button>
      </form>
    </details>
  );
}

function ReceiptForm({ invoice }: { invoice: Invoice }) {
  const [index, setIndex] = useState(0);
  const [busy, setBusy] = useState(false);
  const line = invoice.items[index];
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    setBusy(true);
    try {
      await api(`invoices/${invoice.batch}/${invoice.id}/receipt`, {
        line: index,
        reference: fields.get("reference"),
        received: Number(fields.get("received")),
      });
      form.reset();
      await refresh();
      toast.success("Delivery recorded. Matching updated.");
    } catch (error) {
      toast.error((error as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <details>
      <summary className="link">Record a later delivery</summary>
      <form className="stack mt-3" onSubmit={submit}>
        <label>
          Purchase order item
          <select
            value={index}
            onChange={(event) => setIndex(Number(event.target.value))}
          >
            {invoice.items.map((item, i) => (
              <option key={i} value={i}>
                {item.po} · {item.sku}
              </option>
            ))}
          </select>
        </label>
        <p>
          {line.received} units received so far. Enter the total after this
          delivery.
        </p>
        <label>
          Goods receipt reference
          <input name="reference" required maxLength={64} />
        </label>
        <label>
          Total units received
          <input
            name="received"
            type="number"
            min={line.received + 1}
            max={99999}
            step={1}
            required
          />
        </label>
        <button
          type="submit"
          className="btn"
          disabled={busy || line.received >= 99999}
        >
          {busy ? "Saving…" : "Save delivery"}
        </button>
      </form>
    </details>
  );
}
