import { useState } from "react";
import { useDropzone } from "react-dropzone";
import { useNavigate } from "react-router-dom";
import { UploadCloud, FileCheck2 } from "lucide-react";
import { toast } from "sonner";
import { download, csv, expire, refresh, type User } from "./ledger";
import { Button } from "./components/ui/button";
function Drop({
  title,
  pdf,
  file,
  onFile,
}: {
  title: string;
  pdf: boolean;
  file?: File;
  onFile: (file: File) => void;
}) {
  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    multiple: false,
    accept: pdf ? { "application/pdf": [".pdf"] } : { "text/csv": [".csv"] },
    maxSize: pdf ? 8388608 : 512000,
    onDropAccepted: ([f]) => onFile(f),
    onDropRejected: () =>
      toast.error("Check the file type and size. Choose one file per box."),
  });
  return (
    <>
      <input {...getInputProps()} style={{ display: "none" }} />
      <div
        {...getRootProps({
          role: "button",
          "aria-label": title,
          className: "drop " + (isDragActive ? "active" : ""),
        })}
      >
        {file ? <FileCheck2 /> : <UploadCloud />}
        <strong>{title}</strong>
        <p>{file?.name || "Drop a file here or browse"}</p>
      </div>
    </>
  );
}
function upload(
  type: string,
  body: Blob | string,
  progress: (n: number) => void,
) {
  return new Promise<{ text?: string; id?: number }>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open(
      "POST",
      type === "application/pdf"
        ? "/api/v1/documents/extract"
        : "/api/v1/batches",
    );
    xhr.setRequestHeader("X-MatchLedger", "1");
    xhr.setRequestHeader("Content-Type", type);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) progress(Math.round((100 * e.loaded) / e.total));
    };
    xhr.responseType = "json";
    xhr.onload = () => {
      if (xhr.status === 401) return expire();
      if (xhr.status >= 200 && xhr.status < 300 && xhr.response)
        resolve(xhr.response);
      else
        reject(
          new Error(
            xhr.response?.detail || "Upload failed. Check the file and retry.",
          ),
        );
    };
    xhr.onerror = () =>
      reject(
        new Error("Connection lost. Check saved batches before retrying."),
      );
    xhr.send(body);
  });
}
function Preview({ text }: { text: string }) {
  const values = {
    Vendor: /^\s*(?:vendor|supplier)\s*[:=-]\s*(.+)$/im,
    "Invoice number": /invoice\s*(?:number|no\.?|#)\s*[:=-]?\s*([\w/-]+)/i,
    Date: /date\s*:?\s*([\d./-]+)/i,
    Tax: /(?:tax|gst)\s*:?\s*(?:₹|INR)?\s*([\d,.]+)/i,
    Total: /^\s*(?:grand )?total\s*:?\s*(?:₹|INR)?\s*([\d,.]+)/im,
  };
  return (
    <form
      className="panel stack"
      onSubmit={(e) => {
        e.preventDefault();
        const data = new FormData(e.currentTarget);
        download(
          "reviewed-fields",
          csv([
            Object.keys(values),
            Object.keys(values).map((k) => String(data.get(k))),
          ]),
        );
      }}
    >
      <h2>Review extracted text</h2>
      <p>
        Check these label-based suggestions against the PDF. Edits stay here
        until you export. This draft does not create an invoice.
      </p>
      <div className="grid gap-5 md:grid-cols-2">
        <label>
          Source text
          <textarea className="source" readOnly value={text} />
        </label>
        <div className="stack">
          {Object.entries(values).map(([key, re]) => (
            <label key={key}>
              {key}
              <input
                name={key}
                defaultValue={text.match(re)?.[1] || ""}
                placeholder="Enter manually"
              />
            </label>
          ))}
        </div>
      </div>
      <Button>Download reviewed fields</Button>
    </form>
  );
}
const titles: Record<string, string> = {
  orders: "Purchase orders",
  receipts: "Goods receipts",
  invoices: "Supplier invoices",
  single: "Combined CSV",
  pdf: "Invoice PDF",
};
export default function Upload({ user }: { user: User }) {
  const [mode, set] = useState(user.role === "admin" ? "three" : "pdf"),
    [files, change] = useState<Record<string, File>>({}),
    [busy, wait] = useState(false),
    [progress, track] = useState(0),
    [text, preview] = useState(""),
    [error, fail] = useState("");
  const navigate = useNavigate();
  const fields = mode === "three" ? ["orders", "receipts", "invoices"] : [mode];
  async function send() {
    wait(true);
    fail("");
    track(0);
    preview("");
    try {
      const body =
        mode === "three"
          ? JSON.stringify(
              Object.fromEntries(
                await Promise.all(
                  fields.map(async (k) => [k, await files[k].text()]),
                ),
              ),
            )
          : files[mode];
      if (typeof body === "string" && new Blob([body]).size > 512000)
        throw new Error("Combined request exceeds 500 KB. Split the batch.");
      const result = await upload(
        mode === "pdf"
          ? "application/pdf"
          : mode === "three"
            ? "application/json"
            : "text/csv",
        body,
        track,
      );
      if (mode === "pdf") {
        if (!result.text?.trim()) throw new Error("No readable text found");
        preview(result.text);
      } else {
        await refresh();
        toast.success("Batch " + result.id + " imported");
        navigate("/invoices?batch=" + result.id);
      }
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <>
      <h1>Upload documents</h1>
      <section className="panel stack">
        <div className="flex flex-wrap gap-2">
          {(user.role === "admin" ? ["three", "single", "pdf"] : ["pdf"]).map(
            (k) => (
              <button
                className="btn"
                key={k}
                disabled={busy}
                aria-pressed={k === mode}
                onClick={() => {
                  set(k);
                  fail("");
                  preview("");
                }}
              >
                {titles[k] || "Match three files"}
              </button>
            ),
          )}
        </div>
        <p>
          {mode === "pdf"
            ? "Up to 5 pages and 8 MB. Scanned documents use OCR."
            : "UTF-8 CSV · Up to 500 lines and 500 KB per request."}
        </p>
        <div
          inert={busy}
          className={"grid gap-4 " + (mode === "three" ? "lg:grid-cols-3" : "")}
        >
          {fields.map((k) => (
            <Drop
              key={k}
              title={titles[k]}
              pdf={mode === "pdf"}
              file={files[k]}
              onFile={(f) => {
                change({ ...files, [k]: f });
                preview("");
                fail("");
              }}
            />
          ))}
        </div>
        {mode === "three" && (
          <details>
            <summary>Required CSV columns</summary>
            {[
              "vendor,po,sku,ordered,po_price",
              "po,sku,received",
              "invoice,vendor,po,sku,billed,billed_price",
            ].map((s, i) => (
              <p className="mono" key={s}>
                {titles[fields[i]]} · {s}
              </p>
            ))}
          </details>
        )}
        {busy && (
          <div role="status">
            <progress max={100} value={progress} />
            {progress === 100 ? " Processing…" : " Uploading " + progress + "%"}
          </div>
        )}
        {error && (
          <p role="alert" className="bad">
            {error}
          </p>
        )}
        <div className="row">
          <Button
            disabled={busy || fields.some((k) => !files[k])}
            onClick={send}
          >
            {mode === "pdf" ? "Extract text" : "Reconcile invoices"}
          </Button>
          {mode === "single" && (
            <a className="link" href="/sample.csv" download>
              Download sample CSV ↓
            </a>
          )}
        </div>
      </section>
      {text && <Preview text={text} />}
    </>
  );
}
