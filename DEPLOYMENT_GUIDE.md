# DocFlow AI — Deployment Guide

## Requirements
- Python 3.11+, Node 18+ with yarn, MongoDB 6+

## 1. Environment
Copy `.env.example` into `backend/.env` and `frontend/.env` (see sections in the file) and fill in values.
- `MONGO_URL`, `DB_NAME`: your MongoDB
- `CORS_ORIGINS`: your frontend origin(s), comma separated
- `APP_PUBLIC_URL`: public frontend URL (used in completion emails)
- `EMERGENT_EMAIL_KEY`: only works on the Emergent platform; elsewhere leave empty (emails are recorded as failed, processing is unaffected) or replace `notifications.send_email` with your own provider
- `REACT_APP_BACKEND_URL`: public URL where the backend is reachable (frontend calls `${REACT_APP_BACKEND_URL}/api/...`)

## 2. Backend
```
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt   # if emergentintegrations fails outside Emergent, remove that line; it is not imported
uvicorn server:app --host 0.0.0.0 --port 8001
```
Indexes and the Free plan are created on startup.

## 3. Frontend
```
cd frontend
yarn install
yarn build        # static files in frontend/build
```
Serve `build/` with any static host (nginx, Netlify, etc.) and route `/api/*` to the backend, or set REACT_APP_BACKEND_URL to the backend's own URL before building.

## 4. Reverse proxy (example nginx)
```
location /api/ { proxy_pass http://127.0.0.1:8001; client_max_body_size 260m; }
location /     { root /srv/docflow/build; try_files $uri /index.html; }
```

## 5. Emergent platform
Use the "Deploy" button in Emergent; env vars are managed there.

## 6. Verify
- `GET /api/health` → `{"status":"ok"}`
- Register, upload `backend/tests/fixtures/*.pdf` (generate with `python tests/make_fixtures.py`), export XLSX.
- Tests: `REACT_APP_BACKEND_URL=<url> pytest backend/tests/test_upload_groups.py backend/tests/test_core_release.py`

## Security notes
- JWT secret is derived from MONGO_URL + DB_NAME; use a strong, private MONGO_URL in production.
- Never commit real `.env` files.
