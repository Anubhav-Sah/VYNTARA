# Architecture — Vyntara Enterprise Intelligence Platform (v1.0)

## 1. Architectural Style
Vyntara is built as a **modular monolith** backend in Python (FastAPI) paired with a Next.js (TypeScript) frontend. This keeps deployment, local testing, and transactional integrity simple in v1.0 while enforcing strict domain boundaries (`backend/app/modules/*`) and replaceable infrastructure adapters (`backend/app/infrastructure/*`).

## 2. Logical Layers
1. **Presentation Layer (`frontend/`)**: Next.js App Router, Tailwind CSS, reusable UI components, typed API service layer.
2. **API & Security Boundary (`backend/app/api/`, `backend/app/core/`)**: Versioned `/api/v1` routes, authentication, tenant authorization, request validation, and structured error handling.
3. **Domain Modules (`backend/app/modules/`)**: Separated by capability (`auth`, `organizations`, `data_sources`, `ingestion`, `chat`, `intelligence`, `analytics`, `investigations`, `recommendations`, `reports`, `audit`), introduced milestone by milestone.
4. **Infrastructure Adapters (`backend/app/infrastructure/`)**: PostgreSQL/SQLAlchemy, pgvector, Redis/Celery, object storage, DuckDB/Parquet, and replaceable LLM/embedding adapters (`Ollama` dev, `vLLM` prod).

## 3. Non-Negotiable Security & Data Principles
- **Centralized Org Knowledge**: Data belongs to an organization, never duplicated per chat.
- **Strict Tenant Isolation**: Verified organization membership + PostgreSQL Row-Level Security (RLS) introduced in Milestone 1.
- **Controlled AI Execution**: The LLM never executes unrestricted SQL or accesses raw files/DB directly; all queries and tool calls are validated by backend code.
- **Evidence Integrity**: Correlations are distinguished from causation; uncertainty is explicitly surfaced.

## 4. Repository Layout (Milestone 0)
```
VYNTARA/
├── VERSION
├── CHANGELOG.md
├── README.md
├── docker-compose.yml
├── .env.example
├── .gitignore
├── backend/
│   ├── alembic.ini
│   ├── pytest.ini
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py
│   │   ├── api/
│   │   ├── core/
│   │   ├── infrastructure/
│   │   ├── migrations/
│   │   └── modules/
│   └── tests/
├── frontend/
│   ├── package.json
│   └── src/
├── infrastructure/
│   └── docker/
└── docs/
```

