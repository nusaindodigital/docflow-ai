# DocFlow AI — Handover

Final state as of 2026-11-15. Source is identical to the running workspace; no secrets are included.

## Contents
- `docflow-ai-final-source/` — complete source (backend, frontend, tests + fixtures, manifests, lockfiles, docs, `.env.example`)
- `DEPLOYMENT_GUIDE.md` — local run + independent hosting (nginx example)
- `BACKUP_RESTORE_GUIDE.md` — mongodump / mongorestore procedures
- `PROJECT_CONTEXT.md`, `memory/PRD.md` — architecture, data model, feature history
- The database is delivered separately as `docflow-ai-final-database.archive.gz` (contains customer data and password hashes; store privately).

## Stack
FastAPI (Python 3.11) + Motor/MongoDB + GridFS (original files) · React 19 (CRA + craco, Tailwind, shadcn/ui).
All API routes are under `/api`. Frontend calls `${REACT_APP_BACKEND_URL}/api/...`.

## Features delivered
Email/password auth with isolated workspaces · Upload Groups from files, folders (paths kept) and ZIPs · async native PDF extraction (invoices, receipts, POs) with success / partial / failed + reasons · dashboard, library, group detail, spreadsheet preview · XLSX / CSV / JSON / ZIP exports (optional Supplier Summary) · Open Original (secure GridFS retrieval) · side-by-side PDF + fields view · interrupted upload detection, resume (duplicate-safe), single and bulk finish · Free plan usage metering.
Deliberately off: manual reviewer corrections, OCR, AI extraction, payments, completion emails.

## Environment variables
backend/.env
| Key | Required | Notes |
|---|---|---|
| MONGO_URL | yes | MongoDB connection string |
| DB_NAME | yes | Database name (restored data lives in `test_database`) |
| EMAIL_FROM_NAME | yes | Backend will not start without it (e.g. `DocFlow AI`) |
| APP_PUBLIC_URL | yes | Public frontend URL (used in email links) |
| CORS_ORIGINS | recommended | Comma-separated frontend origins (defaults to `*`) |
| EMERGENT_EMAIL_KEY | no | Emergent-only email; leave empty elsewhere |
| EMAIL_REPLY_TO | no | |
| OCR_PROVIDER | no | No providers registered; leave empty |

frontend/.env
| Key | Required | Notes |
|---|---|---|
| REACT_APP_BACKEND_URL | yes | Public base URL of the backend (no trailing `/api`) |

## Restore the database
```
mongorestore --uri="$MONGO_URL" --archive=docflow-ai-final-database.archive.gz --gzip --nsFrom="test_database.*" --nsTo="$DB_NAME.*"
```
Indexes are recreated on startup; startup migrations are no-ops for this data (all documents at analysis_version 2).

## Emergent-specific dependencies to replace or remove for independent hosting
1. **Completion email** — `backend/notifications.py` posts to `https://integrations.emergentagent.com` with `EMERGENT_EMAIL_KEY`. Outside Emergent leave the key empty (emails are recorded as failed; processing unaffected) or replace `send_email()` with your own provider (Resend, SES, SMTP…).
2. **Python packages** — `backend/requirements.txt` lists `emergentintegrations` and `litellm` (downloaded from an Emergent asset URL), plus `openai`, `stripe`, `google-*`; none are imported by the app. Remove those lines if they fail to install.
3. **Frontend dev tooling** — `frontend/package.json` devDependencies `@emergentbase/overlay` and `@emergentbase/visual-edits` (from `assets.emergent.sh`), loaded only by `craco.config.js` in dev mode and fail-safe. Remove them (and the related blocks in `craco.config.js`) if the tarball URLs are unreachable; `craco build` works without them.
4. **Supervisor / ingress** — on Emergent the backend runs on port 8001 and `/api` is routed by the platform. Elsewhere use the nginx example in `DEPLOYMENT_GUIDE.md`.
5. **`.emergent/`** platform folder is not included and not needed.

## Security notes
- No `.env` files, keys or passwords are in the source package. Test files contain throwaway passwords used only to register temporary test accounts on a scratch database.
- JWT signing secret is derived from MONGO_URL + DB_NAME. Moving the database to a new MONGO_URL/DB_NAME invalidates existing sessions (users simply sign in again; passwords unaffected). Use a strong private MONGO_URL in production.
- Do not run `backend/tests` against a production database: they register accounts and upload files. Point `REACT_APP_BACKEND_URL` at a backend using a scratch DB.

## Tests
`REACT_APP_BACKEND_URL=<scratch backend> MONGO_URL=<mongo> DB_NAME=<scratch db> pytest backend/tests` → last result 30/35 passed; the 5 failures are email-delivery tests that require `EMERGENT_EMAIL_KEY`.

## Known limitations
Only text-based PDFs are extracted (scanned/images → `ocr_not_configured`); processing uses in-process asyncio tasks (unfinished work is re-queued on restart); group detail has no URL route except the `?group=<id>` deep link.
