# ContractMedic

An AI-powered API contract mismatch detection and repair agent for full-stack applications.

ContractMedic inspects backend and frontend API contracts, surfaces schema and field mismatches, runs agent workflows and repair proposals with human approval/rollback controls, and verifies changes.

## Quick Start (Local)

### 1. Backend (FastAPI)

From `C:\Users\HP\Desktop\ContractMedic` with `$env:PYTHONPATH = "backend"`:
`python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000`

### 2. Frontend (React + Vite + TypeScript)

From `C:\Users\HP\Desktop\ContractMedic\frontend`:
`npm install` and `npm run dev`

## Demo & Sample Repository

- Open the **Repositories** workspace and click **Load ShopFlow Sample** (`POST /repositories/sample/shopflow`) to provision a sample full-stack repository (`shopflow-demo`) with API contract mismatches ready for inspection.
- You can also upload a `.zip` archive (`POST /repositories/upload` and `POST /repositories/{upload_id}/extract`) or connect a GitHub repository (`POST /repositories/github`).

## Running Tests

Always set `PYTHONPATH=backend` when running the backend test suite from the repository root:

- Backend tests: `$env:PYTHONPATH = "backend"; python -m pytest backend/tests; Remove-Item Env:PYTHONPATH`
- Frontend build check: `npm --prefix frontend run build`

## Environment & Deployment

See `.env.example` and `DEPLOYMENT_EDVINCI.md` for Render (backend) and Vercel (frontend) environment variables (`GEMINI_API_KEY`, `CORS_ORIGINS`, and `VITE_API_BASE_URL`).
