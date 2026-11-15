# DocFlow AI Product Requirements Document

## Original problem statement
Build DocFlow AI as an independent, international document intelligence SaaS platform that securely turns business documents into structured, validated, searchable and actionable data. The first release prioritizes a real customer workspace with persistence, secure tenant isolation, native PDF extraction, evidence, exports, usage metering, configurable billing screens and provider-independent OCR/AI adapters.

## Architecture decisions
- React 19 frontend with a responsive workspace shell and backend URL supplied through `REACT_APP_BACKEND_URL`.
- FastAPI API with MongoDB as the portable system of record and backend-enforced workspace scoping.
- Email/password auth with bcrypt and signed JWT sessions. First registered user is an `owner` of only their workspace; global platform administration is not public.
- MongoDB GridFS stores uploaded bytes, avoiding pod-local document storage and preserving a self-hosting path.
- Native PDF text extraction uses `pypdf`; OCR and AI providers are adapter-ready but not activated.
- Background processing is represented by asynchronous jobs with queued, processing, processed, warning, needs_adapter and failed states.

## User personas
- Individual operator who needs a private place to upload and inspect documents.
- Small business owner or finance lead who needs evidence-backed extraction and usage visibility.
- Future organization administrator, developer, and platform administrator.

## Core requirements (static)
- Secure registration/login and workspace ownership.
- Strict workspace data isolation and backend authorization.
- Document upload, persistent library, processing status, evidence, retry and CSV export.
- Genuine native PDF extraction without invented OCR/AI results.
- Configurable plan/quota foundation, usage metering and billing screens without charging.
- Audit logging, portable database/storage, honest provider limitations and responsive UI.

## Implemented — 2026-11-15
- Customer workspace dashboard, document library, upload modal, document detail/evidence view, usage/billing view and workspace settings.
- Email/password registration and login with owner role, JWT protection, 401 handling, and isolated workspace queries.
- PDF, image, office, CSV and ZIP intake validation; GridFS persistence; native PDF extraction with page evidence.
- Non-PDF files remain clearly labeled `needs_adapter`; no fabricated extraction or confidence score is shown.
- Upload batch metering, free plan quota checks, audit records, retry endpoint, CSV export, dark-mode toggle and responsive mobile layout.
- QA regression coverage for health, auth, protected access, tenant isolation, non-PDF adapter state and authenticated export. Manual in-memory PDF test passed with one page and one evidence excerpt.

## Deferred roadmap
- P0: durable worker queue with Redis/Celery or a portable worker service; current processing uses FastAPI background tasks.
- P0: production-grade secret rotation and external identity/email verification; current email/password flow has no email verification provider.
- P1: OCR and AI provider adapters, provider registry, multilingual extraction, custom schemas, validation and reconciliation.
- P1: organization invitations, additional roles, retention/deletion workflows, signed download URLs and full data export.
- P1: plan admin controls, subscription lifecycle, payment adapters and verified webhooks; paid payments remain disabled.
- P2: developer portal, API keys, webhooks, workflow builder, document chat, enterprise SSO and public marketing site.
- P2: Docker Compose, migrations, backup/restore, deployment runbooks and automated benchmark suite.

## Known limitations and external requirements
- OCR, AI extraction, document chat, email verification, Google OAuth and payments are not active and require explicit provider configuration and end-to-end testing.
- The current JWT signing key is derived from configured MongoDB settings for the isolated preview slice; production self-hosting should provide a dedicated secret-management value before launch.
- The current async task processor is reliable for the first slice but should move to a durable queue before high-volume production use.

## Workspace migration — 2026-11-15
- Source imported from docflow-ai-project-backup.zip (no source changes). Added pypdf, openpyxl, reportlab.
- backend/.env: added EMAIL_FROM_NAME, APP_PUBLIC_URL; CORS_ORIGINS set to preview URL. MONGO_URL/DB_NAME unchanged (local, test_database).
- Original DB restored (no --drop): 1016 docs, all counts match; GridFS 161/161 files readable, all references intact.
- Startup migrations were no-ops (all docs analysis_version 2, none queued) — nothing reprocessed.
- Verified: 25/25 API checks (/root/docflow_snapshots/verify_e2e.py) + full read-only frontend E2E (test_reports/iteration_1.json).
- Snapshots: /root/docflow_snapshots/ (pre-start dump + original upload archive).
- Email off (no EMERGENT_EMAIL_KEY). Existing JWTs invalidated by new secret derivation; passwords unaffected.

## Enhancements — 2026-11-15
- Open Original: GET /api/documents/{id}/original (workspace-scoped, exact GridFS bytes, inline, nosniff, no-store, CSP sandbox, audit log `document.original_viewed`); `has_original` on document detail; "Open original" button (PDF in new tab titled with filename, other types download).
- Interrupted uploads: `upload_state` (complete / uploading / interrupted = unsealed and idle 15+ min) on groups list/detail/dashboard; banner with "Add remaining files" (resume into same group; same path+name+size is skipped, no duplicates) and "Finish upload group" (POST /api/upload-groups/{id}/recover: seals only, records recovered_at, notification "skipped", no reprocessing, audit log).
- Tests: backend/tests/test_original_and_recovery.py (7/7). Full suite on isolated scratch backend: 29/34; 5 failing are email-delivery tests needing EMERGENT_EMAIL_KEY (same on original code). Fixed 2 pre-existing test issues (placeholder creds, wait_done race).
- Snapshot before features: /root/docflow_snapshots/pre-features-*.archive.gz. Only data change on restored DB: TEST_unsealed group (test account) finished during UI verification.
## Backlog
- P1 Reviewer corrections (deferred by user) · P1 Completion emails (off) · P2 Escape closes document modal

## Enhancements 2 — 2026-11-15
- Side-by-side view: DocumentModal toggle (PDFs with stored original) -> SourcePane (secure blob via GET /api/documents/{id}/original) left, fields right; click field row -> jumps to its page (#page=N) + shows source excerpt; stacks under 1100px, auto-scrolls to source on narrow screens.
- Bulk finish interrupted: POST /api/upload-groups/recover-interrupted (workspace-scoped; per-group independent via shared seal_interrupted(); empty groups skipped; per-group results + summary). Upload Groups banner with confirm step and persistent per-group results panel.
- Tests: 30/35 on isolated scratch backend (5 email-key tests expected). UI verified (test_reports/iteration_3.json). Snapshot: /root/docflow_snapshots/pre-features2-*.
- Restored-DB changes from verification: TEST_ocr group (test account) finished via bulk.
