# MatchLedger

MatchLedger checks supplier bills before a company pays them. It compares **what you ordered**, **what you received**, and **what the bill says**.

**Example:** You order 100 laptops and receive 90. The bill lists all 100. MatchLedger flags the 10 that haven't arrived.

## Watch the demo

[Watch the MatchLedger Phase 5 demo (MP4)](MatchLedger-Phase5-Demo.mp4). See how MatchLedger flags a bill for 100 laptops when only 90 arrived, then keeps the original on record as the corrected bill is approved.

## What each phase added

| Phase | What changed |
| --- | --- |
| **1 · The first working app** | Built the React dashboard and added a Windows preview. Users could upload order, receipt, and invoice files, see differences, and review invoices. |
| **2 · Review and approval** | Added approval steps, reminders, and a record of who changed what. |
| **3 · PDF invoice reading** | Added optional local AI to help read invoice PDFs, highlight uncertain values, and explain mismatches. |
| **4 · Testing and demo data** | Added automatic tests on GitHub and sample invoices for a local demo. |
| **5 · Fix invoice mistakes** | Keep the original bill, check a corrected bill, record later deliveries, and flag billing across multiple invoices. |

## Try it on Windows

1. Open Docker Desktop and double-click [Start-MatchLedger.cmd](Start-MatchLedger.cmd).
2. Open [MatchLedger on your PC](http://127.0.0.1:8010) and create an account on the first launch.
3. Choose **Upload → Match three files** and select [orders.csv](orders.csv), [receipts.csv](receipts.csv), and [invoices.csv](invoices.csv).

## Try the Phase 5 laptop scenarios

Sign in as an administrator. In **Upload → Combined CSV**, import [phase5-first.csv](demo/phase5-first.csv) and then [phase5-second.csv](demo/phase5-second.csv) in two batches. In **Invoices**, set the batch filter to **All batches**.

| Open this invoice | Try this |
| --- | --- |
| `INV-LAP-CORRECT` | Choose **Replace with a corrected bill**, change the quantity from 100 to 90 and save with a reason. Open the original from the corrected bill to see that it can no longer be approved. |
| `INV-LAP-DELIVERY` | Choose **Record a later delivery**. Enter a receipt reference and **95** as the total received. Five units are still missing. Record a second receipt with the new total of **100** to clear the shortage. |
| `INV-LAP-SPLIT-B` | Together bills A and B claim **100** units, but only **90** arrived. Approval is blocked on both bills. Record a new receipt bringing the total to **100**, or resolve the conflicting bill. |

## Technical details

<details>
<summary>Setup commands, architecture, API and tests</summary>

### Build, test and deployment setup

- [Deployment and demo setup](docs/deployment.md) covers Render, local SQLite seeding and release verification.
- [CI workflow](.github/workflows/ci.yml) checks SQLite and PostgreSQL 17, React unit tests, the TypeScript build, Chromium workflows, accessibility and the Docker Compose startup.
- Run the checks locally with `python -m pip install -r requirements-dev.txt`, `python -m unittest -v`, `npm --prefix frontend ci`, `npm --prefix frontend test` and `npm --prefix frontend run build`. To run Chromium tests, install Playwright Chromium with `python -m playwright install chromium`, install Poppler, Tesseract and DejaVu Sans, then run `python -m tests.browser_smoke` from the repo root.

![MatchLedger dashboard with synthetic reconciliation data](docs/dashboard.png)

### Architecture

```mermaid
flowchart LR
    UI["React workspace"] --> API["FastAPI"]
    API --> Engine["Three-way matching"]
    API --> OCR["PDF extraction and OCR"]
    API --> DB["PostgreSQL or SQLite"]
    OCR --> Draft["Editable invoice draft"]
    AI["Optional local model"] --> Draft
```

### Interview pitch

I built MatchLedger to help accounts payable teams identify overbilling before payment. It joins purchase orders and receipts with invoices, calculates variances in integer paise and routes exceptions to the right reviewers. PDF extraction uses source checks so that a model disagreement becomes a review task. I tested migration, approvals and session permissions on SQLite and PostgreSQL, and used Chromium to test the end-to-end workflow.

### Optional AI invoice review

Open Docker Desktop and launch `Start-MatchLedger-AI.cmd` on Windows. The first run downloads the Qwen2.5 0.5B Instruct Q4_K_M model (491 MB) and checks its SHA-256. The preview uses the existing matchledger-preview volume and opens http://127.0.0.1:8010. Use `Start-MatchLedger.cmd` for OCR and label extraction without AI.

1. Sign in and choose Upload → Invoice PDF → Demo-Invoice.pdf → Extract text.
2. Check the evidence against the PDF. Expect Harbor Office, INV-6721, 17 December 2026, two lines, ₹2,790 GST and ₹18,290 total. Model disagreements can trigger warnings even when the source value is correct.
3. Edit any incorrect values and export a draft CSV. Review is mandatory. Extraction never approves or posts invoices. Use the reconciliation import for matching.
4. Open a flagged invoice and select Explain this discrepancy. The explanation uses the matching engine's figures. A partial approval stays pending until the last assigned reviewer approves.

The authenticated POST /api/v1/documents/analyze endpoint accepts OCR text. ML_LOCAL_AI=local uses llama.cpp on 127.0.0.1:8081 and ML_LOCAL_AI=compose uses the internal model service in ai.yaml. The default is rules only. The model sees up to 12,000 characters. Check long documents, split taxes and complex tables manually. Confidence reflects evidence and agreement, not a measured probability. Timeouts and malformed responses fall back to source parsing. No external inference API key is needed.

### React workspace

Windows preview with Docker Desktop — double-click Start-MatchLedger.cmd. It starts a separate SQLite project on http://127.0.0.1:8010 with a fresh session secret on each launch. Stop matchledger-preview from Docker Desktop. Your main database and port 8000 are separate.

Docker Compose builds the client with Node 24 and serves it from FastAPI on port 8000. For local SQLite development build the UI before starting Python.

```sh
cd frontend
npm ci
npm run build
cd ..
```

For live edits, run `npm run dev` in frontend while FastAPI runs on port 8000. Vite proxies API and sample downloads. Hash routes keep deep links working without a server rewrite. Without a build, FastAPI falls back to the previous HTML. Rebuild and restart FastAPI after changing the production assets.

### Start locally

Python 3.11 or newer is recommended. In PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

On Linux or macOS, use `python3 -m venv .venv`, then `.venv/bin/pip install -r requirements.txt` and `.venv/bin/uvicorn main:app --reload`.

Open http://127.0.0.1:8000. On first launch, create the administrator account. SQLite stores local data in `ledger.sqlite3`. API documentation is at `/docs` and health status is at `/health`.

### PostgreSQL with Docker

Install Docker Desktop, copy `.env.example` to `.env`, and replace both example secrets with long random values. Then run:

```sh
docker compose up --build -d
```

Open http://localhost:8000 and create the first administrator. PostgreSQL data persists in the `matchledger-data` volume. The app builds its connection URL from separate settings, so generated passwords can include punctuation. For an HTTPS deployment, follow the [deployment guide](docs/deployment.md) to provision the initial administrator. Keep `.env` private and back up the database volume.

### Accounts and access

In development, the first account registered becomes the administrator. Open registration then closes. Production provisions the initial administrator through `python -m scripts.prepare_deploy`. Administrators can create accounts through `POST /api/v1/users`, sending JSON with `email`, `password` and a `role` of `reviewer` or `admin`. Passwords are hashed with scrypt. Sessions use signed, HTTP-only, SameSite cookies that expire after 12 hours. Reviewers can inspect and export reports. Administrators can also import batches and create accounts.

Sign in as an existing administrator and create a reviewer with these example requests. Substitute unique passwords and delete the cookie file after testing.

```sh
curl -c cookies.txt -X POST http://localhost:8000/api/v1/auth/login \
  -H 'X-MatchLedger: 1' -H 'Content-Type: application/json' \
  -d '{"email":"admin@example.com","password":"your-admin-password"}'
curl -b cookies.txt -X POST http://localhost:8000/api/v1/users \
  -H 'X-MatchLedger: 1' -H 'Content-Type: application/json' \
  -d '{"email":"reviewer@example.com","password":"use-a-unique-long-password","role":"reviewer"}'
```

### Reconcile files

Choose **Upload → Match three files** and select `orders.csv`, `receipts.csv` and `invoices.csv` from this repository. Expected headers are:

- Orders: `vendor,po,sku,ordered,po_price`
- Receipts: `po,sku,received`
- Invoices: `invoice,vendor,po,sku,billed,billed_price`

PO and SKU matching ignores case. Multiple receipts for a line are summed. The application rejects unknown references, vendor mismatches and duplicate lines. Quantities must be whole numbers. Prices are INR with up to two decimal places. Each batch supports 500 lines and a 500 KiB request.

The app flags billed quantities above the order, billed quantities above received goods, and unit price differences. Administrators can choose price and quantity overage tolerances (0–100%, up to two decimal places) from **Match rules**. Variances within those limits are marked **Within tolerance**; larger variances remain in the review queue. Tolerances default to 0%, apply to new imports, and do not change previously saved batches. Expected value uses the smallest of the ordered, received and billed quantities multiplied by the PO unit price. Calculations use integer paise. Discounts are also shown as a variance for review.

Import a pre-joined file instead with the columns shown in `sample.csv`. Download the sample under **Upload → Combined CSV**. Importing creates a saved batch.

### PDF text extraction

Sign in, choose **Upload → Invoice PDF**, and select an invoice. Searchable PDFs use their embedded text. Scanned PDFs use Tesseract and Poppler when installed. The Docker image includes both. Files must be PDFs under 8 MiB with five pages or fewer. Extracted text is shown for manual review and is not automatically converted into a batch. Check values against the original invoice before relying on OCR output.

### Analytics

Overview groups invoice lines by vendor and invoice number within each batch. A possible duplicate counts as a flag even when prices and quantities agree. Flagged amount includes full billed totals. Potential savings sums positive line variances on flagged invoices. Repeat imports can inflate both metrics. Review a single batch or all imports. Export selected or filtered invoices from Invoices.

### API summary

| Route | Purpose |
| --- | --- |
| `GET /api/v1/auth/status` | Check if initial administrator setup is needed |
| `POST /api/v1/auth/register` | Create the first administrator |
| `POST /api/v1/auth/login` and `POST /api/v1/auth/logout` | Sign in or out |
| `GET /api/v1/users` | Administrator lists account IDs, emails and roles |
| `GET /api/v1/batches/{id}/reviews` | Grouped invoices, duplicates and decision history |
| `POST /api/v1/batches/{id}/reviews/{line}` | Decide with the current revision |
| `POST /api/v1/users` | Administrator creates an account |
| `GET /api/v1/batches` | List saved batches |
| `POST /api/v1/batches` | Import a pre-joined CSV or three CSV strings as JSON |
| `GET /api/v1/batches/{id}` | Read a batch, with `0` reserved for sample data |
| `GET /api/v1/analytics` | Aggregate saved batch metrics |
| `GET /api/v1/settings/matching` | Read administrator matching tolerances |
| `PUT /api/v1/settings/matching` | Save price and quantity tolerance percentages |
| `POST /api/v1/documents/extract` | Extract searchable or OCR text from a PDF |

### Scope and deployment notes

This is a portfolio prototype for a single organization. It has account roles, PostgreSQL support and local document extraction. It does not connect to SAP, send invoices to an external OCR service, or approve payments. Review OCR output and reconciliation exceptions manually. For internet deployment, serve behind HTTPS, set `COOKIE_SECURE=true`, use a strong `SESSION_SECRET`, restrict administrator account creation, and configure database backups and request rate limits at the hosting layer.

### Invoice approvals

Open an invoice in Invoices. Admins and reviewers can approve or reject a whole invoice. Rejection requires a comment. Each decision records the reviewer, time in UTC and comment. Single-reviewer reversals preserve history. A completed multi-level approval is final. A stale decision returns HTTP 409. Reload to review the latest changes.

Lines with the same vendor and invoice number are grouped ignoring case. Repeat imports have separate decisions. Decisions do not release payments or change match results.

### Duplicate review and dashboard

The review screen flags the same vendor and invoice number in other batches ignoring case. Approving a possible duplicate requires a comment. This is a warning with a recorded override, not a payment block. Existing decisions remain in history. A normalized vendor and invoice index supports cross-batch lookup.


### Approval and audit details

In Settings, create a second reviewer. Under **Approval chains**, enter a threshold in rupees, choose two different accounts in order and save. Import a new batch. The highest threshold at or below the grouped invoice amount determines its chain. Each step has one assigned reviewer. Intermediate approvals leave the invoice pending and notify the next person. Rejections require a reason and reset the sequence for reconsideration. Rules apply only to future imports. Old invoices and amounts below the lowest threshold keep single-person review.

| API under `/api/v1` | Access and filters |
| --- | --- |
| GET /invoices | Signed in. Filter by batch, vendor_id, q and status (Pending, Approved, Rejected) |
| GET /vendors | Signed in. Search by q. Vendors are created on import |
| GET /notifications | Personal inbox. Use unread=true for unread items |
| POST /notifications/{id}/read | Only the recipient can mark an item read |
| GET /audit | Administrators. Filter by action, for example invoice.reviewed |
| GET and PUT /settings/approvals | Administrators. Save ordered user IDs and integer paise |

The four collection endpoints above accept limit (1–100) and offset and return items and total. For example, `{"rules":[{"threshold_paise":1600000,"approvers":[1,2]}]}` starts two-person review at ₹16,000. Use real account IDs. Use an empty rules array to stop assigning chains on future imports.

The old /api paths remain for pre-existing operations. All writes on both prefixes now require `X-MatchLedger: 1`. Keep the frontend and backend on the same origin. New passwords require 12–256 characters with at least five distinct characters and must exclude the account email. Rate limits are per client IP and process. Configure trusted proxy handling and shared throttling before scaling. JSON request logs include route, duration, status and request ID. The administrator audit history is stored in the same database and can be changed by a database administrator.

### Invoice resolution rules

- An administrator can enter a correction for a pending or rejected bill. The app stores it as a separate bill with a fresh review. The original, its decision history and the correction reason remain visible. An already approved bill stays locked against replacement in this flow.
- Record the **cumulative** units received for the same supplier, purchase order and SKU. For example, after a delivery of 10 more units on top of 90, enter **100**. The current match uses the highest recorded total while the original import stays intact. Repeating the same receipt reference and total is safe.
- Combined billing compares distinct active invoice numbers for the same supplier, order and SKU. Rejected and replaced bills are excluded from active claims. Exact duplicate invoice numbers keep their separate warning. The combined quantity must fit both the order and receipt before approval.
- Start with a fresh demo workspace when replaying the examples. Reimporting the same fixtures into an existing workspace creates additional import records.

### Upgrading

Stop older writers and take an independent backup, especially for PostgreSQL. FastAPI runs Alembic at startup. To migrate separately, use `python -m alembic upgrade head` with the same environment as the server. The first upgrade from a file-based, unversioned Phase 1 SQLite ledger also creates a checked pre-phase2-*.sqlite3 snapshot beside the database. Keep backups private. To roll back, stop the server and restore the pre-upgrade backup with the old release. Never remove the preview volume during an upgrade.

The Windows launcher reuses the Phase 1 preview volume. Sign in again after restarting. This release remains single-organization. The React dashboard loads all invoice pages for its charts and derived vendor risk scores. Notifications are in-app.

### Verify

For PostgreSQL tests set ML_TEST_POSTGRES to a disposable postgresql+psycopg:// connection with schema creation rights. Leave it unset for SQLite. Run `python -m unittest -q` from the repository root and `npm test` in frontend. For the browser smoke test install Playwright, Pillow, reportlab, Chromium, Poppler and Tesseract with English data. Build the client, then run the following from the root with port 8318 free. The script starts its own temporary SQLite server. Set CHROMIUM to an alternate Chromium executable if needed. Set AXE to the path of axe.min.js for accessibility diagnostics.

```sh
python -m pip install playwright pillow reportlab
python -m playwright install chromium
python -m tests.browser_smoke
```

</details>
