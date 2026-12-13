# MatchLedger

A local purchase reconciliation dashboard built with FastAPI, SQLite and vanilla JavaScript. Compare the quantities and prices on purchase orders, receipts and invoices, then export exceptions for review.

## Run on Windows

From the extracted project directory with Python 3.11 or 3.12 installed, run in PowerShell

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe -m uvicorn main:app
```

Open http://127.0.0.1:8000 in a browser. API documentation is at /docs.
On Linux or macOS use python3 to create the environment and .venv/bin/python for the remaining commands.

## Demo in one minute

1. Select **Needs review**. The sample has eight lines, three exceptions and ₹4,660 excess billed.
2. Open INV-1048. The supplier billed for 500 cartons at ₹32 each. Only 460 arrived, leaving ₹1,280 to investigate.
3. Search for Konkan and export the filtered results. The top totals cover the full batch.
4. Download the sample, change received quantity on the first line to 500 and import it. The new batch should have two exceptions and ₹3,380 excess billed. Switch batches to compare.

## Match separate documents

Click **Match 3 files** and select the included orders.csv, receipts.csv and invoices.csv in their respective fields. Click **Reconcile batch** to reproduce the sample. The API also accepts an application/json object at POST /api/batches with keys orders, receipts and invoices, each containing CSV text.

Matching uses case-insensitive PO and SKU pairs. Each order line can have multiple receipts, which are summed. Missing receipts count as zero. Unknown references, mismatched vendors and duplicate order or invoice lines reject the whole batch. Only invoiced lines appear in the report. The 500 KiB limit applies to the full request.

## Data model and scope

Alternatively import one pre-joined UTF-8 CSV using the exact sample header, up to 500 lines and 500 KiB. Each PO/SKU pair must be unique within the file. Consolidate split invoices first. Use whole quantities up to 99,999 and nonnegative INR unit prices up to 999999.99. No tax, returns or cross-batch matching.

The engine compares billed quantity against each limit and checks exact unit prices. It calculates expected value as the smallest of ordered, received and billed quantities times PO price. Signed variance is invoice total minus expected value. Discounts trigger review too. Calculations use integer paise. A batch is saved only after every row passes validation.

POST /api/batches accepts a raw text/csv body. GET /api/batches lists saved batches. GET /api/batches/{id} returns line results in paise, with 0 reserved for the sample.

Single-user prototype. Use synthetic data locally. Imported batches remain in ledger.sqlite3 in plaintext. There is no authentication, SAP connection or payment processing.
