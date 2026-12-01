# Vyntara — Enterprise Intelligence Platform (v1.0)

A multi-tenant, evidence-driven Enterprise Intelligence Platform that centralizes company data (structured datasets and unstructured documents) and empowers authorized employees to ask natural-language questions, perform root-cause investigations, and generate verifiable recommendations.

## Current Version

- **Release Target:** `v1.0`
- **Current Milestone Version:** `1.0.0-m0` (Milestone 0 — Project Foundation)
- See [VERSION](./VERSION), [CHANGELOG.md](./CHANGELOG.md), and [docs/development-progress.md](./docs/development-progress.md).

## Tech Stack

- **Frontend:** Next.js, React, TypeScript, Tailwind CSS
- **Backend:** Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic
- **Databases & Storage:** PostgreSQL 16 + `pgvector`, Redis 7, Parquet + DuckDB (M2/M5), S3-compatible / local private storage
- **AI Infrastructure (M3+):** Self-hosted open-weight LLMs via replaceable adapter (`Ollama` dev / `vLLM` prod), Sentence Transformers

## Quick Start (Local Development)

### 1. Environment Setup

```powershell
Copy-Item .env.example .env
```

### 2. Start Infrastructure (PostgreSQL + pgvector & Redis)

Once Docker Desktop is installed and running:

```powershell
docker compose up -d postgres redis
```

### 3. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Verify health endpoint: `http://localhost:8000/api/v1/health`

### 4. Frontend (Next.js)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`.

## Project Structure

See [docs/architecture.md](./docs/architecture.md) for the full module layout and design rationale.

