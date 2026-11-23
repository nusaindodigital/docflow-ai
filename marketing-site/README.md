# DocFlow public marketing site

A lightweight, static marketing website for `https://docflow.id`.

## Files
- `index.html` — homepage structure, metadata and structured data
- `styles.css` — responsive visual system
- `site.js` — mobile navigation and current footer year

## Local preview
Open `index.html` in a browser or serve this directory with any static HTTP server.

## Deployment notes
This directory is intentionally separate from the React customer application in `frontend/` and the API in `backend/`. It does not change application routes, backend behavior, customer data, or database configuration.

The primary calls to action link to `https://app.docflow.id`. The app currently opens its sign-in screen; users can switch to account creation from that screen.

## Product claims
The copy is intentionally limited to the currently evidenced workflow: batch upload of PDF invoices, per-document processing status/review, and XLSX, CSV, JSON, and ZIP export. It does not claim OCR for scanned PDFs, AI extraction, universal invoice compatibility, guaranteed accuracy, certifications, or unsupported security controls.

Before publishing, verify the exact live production app capabilities and replace this note if product behavior changes.
