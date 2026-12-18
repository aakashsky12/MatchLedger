# MatchLedger

MatchLedger reconciles purchase orders, goods receipts and supplier invoices, then gives accounts payable a review queue for quantity and price exceptions. The app is built with FastAPI, SQLAlchemy, PostgreSQL or SQLite, and a responsive HTML dashboard.

## Watch the demo

[Watch the MatchLedger demo (MP4)](MatchLedger-Phase5-Demo.mp4) to see a flagged invoice corrected and approved in the Phase 5 build.

## Start locally

Python 3.11 or newer is recommended. In PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

On Linux or macOS, use `python3 -m venv .venv`, then `.venv/bin/pip install -r requirements.txt` and `.venv/bin/uvicorn main:app --reload`.

Open http://127.0.0.1:8000. On first launch, create the administrator account. SQLite stores local data in `ledger.sqlite3`. API documentation is at `/docs` and health status is at `/health`.

## PostgreSQL with Docker

Install Docker Desktop, copy `.env.example` to `.env`, and replace both example secrets with long random values. Then run:

```sh
docker compose up --build -d
```

Open http://localhost:8000 and create the first administrator. PostgreSQL data persists in the `matchledger-data` volume. The app builds its connection URL from separate settings, so generated passwords can include punctuation. Set `ENVIRONMENT=production` and `COOKIE_SECURE=true` when serving over HTTPS. Keep `.env` private and back up the database volume.

## Accounts and access

The first account registered becomes the administrator. Open registration then closes. Administrators can create accounts through `POST /api/users`, sending JSON with `email`, `password` and a `role` of `reviewer` or `admin`. Passwords are hashed with scrypt. Sessions use signed, HTTP-only, SameSite cookies that expire after 12 hours. Reviewers can inspect and export reports. Administrators can also import batches and create accounts.

Example requests to create an administrator and then create a reviewer account:

```sh
curl -c cookies.txt -X POST http://localhost:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@example.com","password":"your-admin-password"}'
curl -b cookies.txt -X POST http://localhost:8000/api/users \
  -H 'Content-Type: application/json' \
  -d '{"email":"reviewer@example.com","password":"use-a-unique-long-password","role":"reviewer"}'
```

## Reconcile files

Choose **Match 3 files** and select `orders.csv`, `receipts.csv` and `invoices.csv` from this repository. Expected headers are:

- Orders: `vendor,po,sku,ordered,po_price`
- Receipts: `po,sku,received`
- Invoices: `invoice,vendor,po,sku,billed,billed_price`

PO and SKU matching ignores case. Multiple receipts for a line are summed. The application rejects unknown references, vendor mismatches and duplicate lines. Quantities must be whole numbers. Prices are INR with up to two decimal places. Each batch supports 500 lines and a 500 KiB request.

The app flags billed quantities above the order, billed quantities above received goods, and unit price differences. Administrators can choose price and quantity overage tolerances (0–100%, up to two decimal places) from **Match rules**. Variances within those limits are marked **Within tolerance**; larger variances remain in the review queue. Tolerances default to 0%, apply to new imports, and do not change previously saved batches. Expected value uses the smallest of the ordered, received and billed quantities multiplied by the PO unit price. Calculations use integer paise. Discounts are also shown as a variance for review.

Import a pre-joined file instead with the columns shown in `sample.csv`. The sample batch is available from the dashboard.

## PDF text extraction

Sign in, choose **Extract PDF text**, and select an invoice. Searchable PDFs use their embedded text. Scanned PDFs use Tesseract and Poppler when installed. The Docker image includes both. Files must be PDFs under 8 MiB with five pages or fewer. Extracted text is shown for manual review and is not automatically converted into a batch. Check values against the original invoice before relying on OCR output.

## Analytics

The dashboard summarizes all saved batches and shows monthly batch counts, line counts, exception counts and positive variance totals. Export the current filtered invoice lines to CSV.

## API summary

| Route | Purpose |
| --- | --- |
| `GET /api/auth/status` | Check if initial administrator setup is needed |
| `POST /api/auth/register` | Create the first administrator |
| `POST /api/auth/login` and `POST /api/auth/logout` | Sign in or out |
| `POST /api/users` | Administrator creates an account |
| `GET /api/batches` | List saved batches |
| `POST /api/batches` | Import a pre-joined CSV or three CSV strings as JSON |
| `GET /api/batches/{id}` | Read a batch, with `0` reserved for sample data |
| `GET /api/analytics` | Aggregate saved batch metrics |
| `GET /api/settings/matching` | Read administrator matching tolerances |
| `PUT /api/settings/matching` | Save price and quantity tolerance percentages |
| `POST /api/documents/extract` | Extract searchable or OCR text from a PDF |

## Scope and deployment notes

This is a portfolio prototype for a single organization. It has account roles, PostgreSQL support and local document extraction. It does not connect to SAP, send invoices to an external OCR service, or approve payments. Review OCR output and reconciliation exceptions manually. For internet deployment, serve behind HTTPS, set `COOKIE_SECURE=true`, use a strong `SESSION_SECRET`, restrict administrator account creation, and configure database backups and request rate limits at the hosting layer.
