# DocFlow AI — Project Context

Batch document-to-spreadsheet SaaS. Workflow: UPLOAD → PROCESS → REVIEW → EXPORT.

## Stack
- Backend: FastAPI (Python 3.11), Motor/MongoDB, GridFS file storage, pypdf (native PDF text), openpyxl (XLSX), httpx (email)
- Frontend: React (CRA + craco), Tailwind, shadcn/ui, lucide-react, axios
- Auth: email + password (bcrypt), JWT (HS256, 7 days). First user of a workspace is owner.

## Layout
```
backend/
  server.py         API routes (/api prefix): auth, dashboard, upload groups, uploads, ZIP ingest, processing, exports, preferences, usage
  extraction.py     Rule-based field/line-item extraction, validation, status rules (success / partial / failed)
  exports.py        Shared datasets -> XLSX / CSV / JSON / ZIP, optional Supplier Summary
  notifications.py  Upload Group completion email (Emergent managed email, Resend)
  ocr.py            Provider-independent OCR adapter registry (none configured)
  tests/            pytest suites + make_fixtures.py (PDF fixtures)
frontend/src/
  App.js            Auth + app shell + navigation, deep link ?group=<id>
  lib/api.js        API helpers, export download
  pages/            Overview, UploadGroups, GroupDetail, LibraryView, AccountPages (billing, settings)
  components/docflow/  UploadModal, DocumentModal, SpreadsheetPreview, ExportPanel, Status
memory/PRD.md       Product requirements + history
```

## Data (MongoDB, DB_NAME)
- users {id, email, name, workspace_id, role, password_hash, notify_group_complete}
- workspaces {id, name, owner_id, plan_id}
- plans {id, monthly_documents, monthly_pages, storage_mb} (free = 500 docs/month)
- usage {workspace_id, month, documents, pages, storage_bytes} (unique workspace_id+month)
- upload_groups {id, workspace_id, name, source, created_by, upload_complete, notification}
- documents {id, workspace_id, upload_group_id, original_name, relative_path, file_type, storage_id, status, page_count, extracted_text, analysis{document_type, fields[], line_items[], exceptions[], missing_required, uncertain_fields, failure_reason, recommended_action, evidence}}
- audit_logs; GridFS fs.files / fs.chunks (original files)

## Status rules
- success: all required fields found and checks pass
- partial: text read, but required field missing / value uncertain / unrecognised type
- failed: unreadable, encrypted, scanned/image (ocr_not_configured), unsupported, quota reached

## Key endpoints
POST /api/auth/register, /api/auth/login · GET /api/me · PATCH /api/me/preferences · GET /api/dashboard
POST/GET /api/upload-groups · GET /api/upload-groups/{id} · /preview · /export?format=xlsx|csv|json|zip&dataset=&supplier_summary=
POST /api/upload-groups/{id}/files (multipart file + relative_path) · POST /api/upload-groups/{id}/complete
GET /api/documents · GET /api/documents/{id} · POST /api/documents/{id}/retry · GET /api/usage · GET /api/plans

## Deliberately off / deferred
OCR, AI extraction, reviewer corrections, payments.

## Storage configuration
- Database: MongoDB (async driver Motor). Connection from `MONGO_URL`, database name from `DB_NAME`.
- Uploaded original files: MongoDB GridFS (default bucket `fs`), referenced by `documents.storage_id`. No external object storage is used.
- No schema migration framework: indexes are created and legacy records are migrated in code at backend startup (`startup`, `migrate_legacy_documents`, `migrate_ocr_codes` in server.py).

## External dependencies
- Emergent managed email (Resend) via `https://integrations.emergentagent.com` with `EMERGENT_EMAIL_KEY` (Emergent platform only)
- No payment, OCR, AI or cloud-storage providers are connected.
- Python packages: backend/requirements.txt · JS packages: frontend/package.json + frontend/yarn.lock

## Implemented features (current progress)
- Workspace-isolated auth (register/login, owner role), usage metering with Free plan quota (500 docs/month, atomic)
- Upload Groups from files, folders (paths kept) and ZIPs (paths kept, unsupported members reported as failed); groups are sealed via /complete
- Async native PDF extraction (pypdf) + rule-based fields for invoices, receipts, purchase orders; line items; cross-checks; success/partial/failed with reasons and recommended actions
- Dashboard, group detail, document detail (fields, evidence, exceptions), spreadsheet preview — all from the same persisted data
- Exports: XLSX (7 sheets, optional Supplier Summary), 4 CSV datasets, JSON, ZIP package
- Completion email to the uploader (on/off in settings), result recorded on the group; failures do not affect processing
- Last automated test run: iteration 3 — 27/27 backend tests passed, frontend flows passed

## Incomplete / deferred
- Reviewer corrections (manual value fixes with audit history)
- OCR providers (adapter registry exists, none configured) and AI extraction (off)
- Payments / paid plans (disabled)
- Persistent background worker queue (processing runs as in-process asyncio tasks; restarts re-queue unfinished documents at startup)
- Resend button for failed completion emails; closing groups whose upload was interrupted

## Known issues
- Email provider rate limit (HTTP 429) was hit during repeated testing; affected groups record notification status "failed" and are not retried automatically.
- If a user closes the upload window before all files are sent, the group is never sealed, so no completion email is sent.
- JWT secret is derived from MONGO_URL + DB_NAME (no separate secret variable).
- Only text-based PDFs are extracted; scanned PDFs and images fail with `ocr_not_configured`; DOCX/XLSX/CSV fail with `format_not_supported`.
- Not load-tested; verified only in the Emergent preview environment.
