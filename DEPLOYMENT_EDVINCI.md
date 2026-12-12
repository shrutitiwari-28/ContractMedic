# ContractMedic — Production Environment & Deployment Guide (Phase 8)

## 1. Environment Variables
- **Backend (Render / Server):**
  - `GEMINI_API_KEY`: Server-side API key for AI reasoning & repair proposals (optional; deterministic fallback runs when absent or unavailable).
  - `CORS_ORIGINS`: Comma-separated allowed frontend URLs (e.g. `https://your-contractmedic.vercel.app`).
- **Frontend (Vercel):**
  - `VITE_API_BASE_URL`: Deployed FastAPI backend base URL (e.g. `https://contractmedic-api.onrender.com`).
- Never commit `.env` files or API keys to Git.

## 2. Backend Deployment (Render)
- **Root Directory:** `.` (or `backend` if configured with matching `PYTHONPATH`)
- **Build Command:** `pip install -r backend/requirements.txt` (or `pip install -r requirements.txt` inside `backend`)
- **Start Command:** `PYTHONPATH=. uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`
- **Verify:** `GET /health` and `GET /openapi.json`

## 3. Frontend Deployment (Vercel)
- **Root Directory:** `frontend`
- **Build Command:** `npm run build`
- **Output Directory:** `dist`
- **Env Variable:** `VITE_API_BASE_URL=<your-backend-url>`
- **Verify:** Repository upload, contract analysis, agent timeline stream, repair approval gate, and verification view.