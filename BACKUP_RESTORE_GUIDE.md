# DocFlow AI — Backup & Restore Guide

## What the source backup contains
`docflow-ai-project-backup.zip`: backend/, frontend/ (without node_modules/build), memory/, docs, `.env.example`, tests and fixtures.
It does NOT contain real `.env` files (secrets) or database data.

## Restore source
```
unzip docflow-ai-project-backup.zip -d docflow
cd docflow
cp .env.example backend/.env   # keep backend section, fill values
cp .env.example frontend/.env  # keep frontend section, fill values
```
Then follow DEPLOYMENT_GUIDE.md.

## Back up the database (users, groups, documents, original files in GridFS)
```
mongodump --uri="$MONGO_URL" --db="$DB_NAME" --archive=docflow-db.archive.gz --gzip
```
Store this archive privately — it contains password hashes, document text and uploaded files.

## Restore the database
```
mongorestore --uri="$MONGO_URL" --nsFrom="$OLD_DB.*" --nsTo="$DB_NAME.*" --archive=docflow-db.archive.gz --gzip
```
Indexes are recreated automatically on backend startup.

## Verify a restore
1. `GET /api/health` returns ok.
2. Sign in with an existing account; dashboard counts match the previous system.
3. Open an upload group and download the XLSX; it opens and lists the same documents.

## Recommended schedule
Daily `mongodump`, keep 7–30 days; source backup on every release (or use Git).
