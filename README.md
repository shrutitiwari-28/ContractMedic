# ContractMedic (PS-04)

An approval-gated API contract inspection and repair agent that compares FastAPI schemas against TypeScript frontend types, proposes safe diffs, requires human approval before modifying files, and re-runs checks to verify what changed and what still needs a human decision.

* **Live Frontend:** https://contractmedic.vercel.app
* **Live Backend API:** https://contractmedic.onrender.com
* **Repository:** https://github.com/shrutitiwari-28/ContractMedic

## Why ContractMedic Over Schema-Drift Alerts or Raw Codegen

Schema-drift alerts tell you something broke after the fact without safe, scoped patches, while blind codegen can overwrite custom types or invent unverified fields. ContractMedic pairs deterministic contract diffing with explicit human approval and before-and-after re-verification - leaving ambiguous or dynamic fields untouched for a person to decide.

## Problem & Target User

Full-stack teams building FastAPI backends and TypeScript frontends frequently hit silent contract mismatches - renamed fields, incompatible types (str vs float/number), or missing/dynamic keys - that surface only at runtime or during integration. A full-stack engineer or tech lead reviewing a PR or sample repository (ShopFlow or PulsePay) can run a full inspection-to-approval pass in under a minute instead of manually cross-referencing Pydantic models and TypeScript interfaces line by line.

## Key Capabilities & Safety Guardrails

* **Deterministic AST & Type Comparison:** Compares FastAPI/Pydantic fields against TypeScript types and surfaces mismatches alongside proposed diffs.
* **Human-in-the-Loop Approval Gate:** Patches wait for explicit reviewer confirmation before applying changes, with rollback support and before-and-after verification counts.
* **AI-Off / Fallback Mode:** When GEMINI_API_KEY is unset, invalid, or rate-limited, ContractMedic continues running deterministic contract analysis and displays an explicit AI-off banner (AI unavailable, deterministic findings only) rather than failing silently.
* **Explicit Unfixable Escalation:** Ambiguous or dynamic mismatches (such as Dynamic raw_gateway_meta vs customPolicy has no safe automatic patch: needs a person, nothing changed.) stay open without mutating code.
* **Production Upload & Path Safety:** Hides local server-path inputs in production mode, enforces ZIP upload size limits, and rejects corrupt archives with clear error messages.

## Evaluation Summary

Measured locally against the bundled sample repositories and 52 backend unit/integration tests:

| Check / Scenario | Result | Observed Timing | Notes |
| :--- | :--- | :--- | :--- |
| ShopFlow sample + agent start | Reached WAITING_FOR_APPROVAL | 0.48s | Seeded e-commerce contract mismatch demo |
| PulsePay sample + agent start | Reached WAITING_FOR_APPROVAL | 0.22s | Includes dynamic/ambiguous case flagged for human decision |
| Backend test suite (pytest) | 52 passed | 25.44s | Covers repo ingestion, agent orchestration, rollback, security, approval, and AI fallback |

## Known Limitations

* **Static & Schema Scope:** Focuses on FastAPI/Pydantic and TypeScript contract definitions; runtime-only middleware transforms or complex dynamic runtime payloads may still require manual review.
* **Free-Tier Cold Starts:** Hosting on Render free tier can introduce a cold-start delay on the first request after idle time.
* **Single-Node State:** In-memory/ephemeral session state on free hosting is suited for demos and reviews rather than high-concurrency multi-user production traffic.

## Local Setup

### Backend (FastAPI)

Windows (PowerShell):
```powershell
cd C:\Users\HP\Desktop\ContractMedic
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
$env:PYTHONPATH="C:\Users\HP\Desktop\ContractMedic;C:\Users\HP\Desktop\ContractMedic\backend"
uvicorn backend.app.main:app --reload --port 8000

Linux / macOS:

Bash
cd ContractMedic
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
PYTHONPATH=".:backend" uvicorn backend.app.main:app --reload --port 8000
Frontend (React + Vite + TypeScript)
Windows (PowerShell):

PowerShell
cd C:\Users\HP\Desktop\ContractMedic\frontend
npm install
$env:VITE_API_BASE_URL="[http://127.0.0.1:8000](http://127.0.0.1:8000)"
npm run dev
Linux / macOS:

Bash
cd ContractMedic/frontend
npm install
VITE_API_BASE_URL="[http://127.0.0.1:8000](http://127.0.0.1:8000)" npm run dev
Running Tests
PowerShell
cd C:\Users\HP\Desktop\ContractMedic
$env:PYTHONPATH="C:\Users\HP\Desktop\ContractMedic;C:\Users\HP\Desktop\ContractMedic\backend"
python -m pytest -q