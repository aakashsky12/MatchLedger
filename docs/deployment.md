# Deploy MatchLedger on Render

Both Blueprints create a Docker web service and a private PostgreSQL 17 database in Singapore.

| Blueprint path | Use |
| --- | --- |
| `render.free.yaml` | Portfolio demo. The app prepares the database at startup. Render spins down idle free web services and expires free PostgreSQL databases after 30 days. Use only synthetic data. |
| `render.yaml` | Paid web and database plans with a separate pre-deploy command. Review [Render pricing](https://render.com/pricing) and the Blueprint preview before applying it. |

Start with the free Blueprint. Check [Render's free-tier limits](https://render.com/docs/free) before sharing a demo link.

1. In Render, create a Blueprint and select the `phase4-delivery` branch and enter `render.free.yaml` as the Blueprint path. Connect only the MatchLedger repository.
2. Enter a private admin email and a strong, unique password for `ML_ADMIN_EMAIL` and `ML_ADMIN_PASSWORD` in Render. Render generates `SESSION_SECRET` and injects the database URL. Use a demo-only database.
3. Apply the Blueprint after reviewing the service plans. The setup command runs Alembic, creates the first administrator and optionally seeds an empty ledger. Later deployments preserve users, passwords and invoices. Set `ML_SEED_DEMO=false` before deploying a workspace that should start without sample data.
4. Open the HTTPS URL shown by Render. Check `/health` for `{"status":"ok"}`, sign in and verify the dashboard, one short receipt and a possible duplicate. Add a reviewer in Settings if you want another person to try the review flow.
5. Leave automated deployment off until the GitHub checks are passing. To release a new commit, check CI, back up PostgreSQL and trigger a deployment from Render.

The landing page is public. The workspace requires a login, and registration through the public form is disabled in production. Keep admin credentials private. PDF text extraction and OCR run in the web container. Phase 3's local AI model runs through the Windows preview launcher. The hosted build uses rules-based extraction.

If setup fails, check the startup or pre-deploy logs for missing admin fields or a database connection error. When a Render deployment rolls back code, PostgreSQL keeps its current schema and data. For a schema rollback, restore an independent backup and deploy the compatible release.

## Seed a fresh local SQLite workspace

From the repo root with Python requirements installed and the frontend built, run the following in Windows PowerShell. The filename gives this demo its own database.

```powershell
$env:LEDGER_DB = Join-Path (Get-Location) "portfolio-demo.sqlite3"
$demoCredential = Get-Credential -Message "Choose the first demo administrator email and password"
$env:ML_ADMIN_EMAIL = $demoCredential.UserName
$env:ML_ADMIN_PASSWORD = $demoCredential.GetNetworkCredential().Password
$env:ML_SEED_DEMO = "true"
try {
    python -m scripts.prepare_deploy
    if ($LASTEXITCODE -ne 0) { throw "Demo setup failed." }
} finally {
    Remove-Item Env:ML_ADMIN_PASSWORD
    Remove-Variable demoCredential
}
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` and sign in using the account you just created. The seed gives you five historical imports with 31 invoices across six fictional vendors. Search for `Mango Tree Packaging` to see a short receipt or `Lavasa Technology` to see a price mismatch. Re-running setup on the same database leaves its existing ledger intact.
