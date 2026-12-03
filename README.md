# AI-Based "Complaint → Root Cause" Discovery Platform (backend MVP)

MCA final-year project, DSCE Bengaluru 2026–27. **Status: backend + tests complete; frontend, Docker, PDF export, notifications table NOT yet built** (see Limitations).

## Run on Windows (PowerShell)
```powershell
cd complaint-root-cause-platform
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
copy .env.example .env      # then edit SECRET_KEY and ADMIN_PASSWORD
$env:PYTHONPATH="backend"
uvicorn app.main:app --reload --app-dir backend
```
Open http://localhost:8000/docs (interactive API docs). First start creates `data/app.db` and seeds 300 **synthetic** complaints once (never re-seeded).
Demo login: value of `ADMIN_EMAIL` / `ADMIN_PASSWORD` (defaults `admin@example.com` / `ChangeMe123!` — change them).

## Tests
```powershell
python -m pytest tests -q
```

## Method (honest summary)
- Category: keyword map; sentiment/severity: small lexicons (baseline heuristics, not trained models).
- Similarity: TF-IDF + cosine (lexical overlap, not proof of shared cause).
- Clustering: TF-IDF + KMeans, k chosen by silhouette; below 20 complaints falls back to one group.
- Root cause: for each cluster × metadata value: support ≥ 5, cluster ≥ 10, lift ≥ 1.5, chi-square p < 0.01, else **"Insufficient evidence"**. Output separates facts / association / hypothesis, with evidence complaint IDs.
- Spike alert: daily count > mean + 2·std of earlier days (excluding the last 7).

## Known limitations
No frontend; no Docker files; no PDF/Excel export (CSV only); no notifications/investigation-case tables (feedback is stored per root-cause); no multiple-testing correction (the test run flagged one non-injected batch, `B-13`); sentence-transformers/HDBSCAN not used; no migrations (tables created via `create_all`); PostgreSQL-compatible but untested.

## Endpoints
POST /auth/login · GET /auth/me · GET,POST /users (admin) · GET,POST /complaints · GET,PUT,DELETE /complaints/{id} · GET /complaints/{id}/similar · GET /complaints/template · POST /complaints/import · POST /analysis/run · GET /rootcauses · GET,POST /rootcauses/{id}/feedback · GET /dashboard/summary · GET /export/complaints.csv
