# ShopOps Agent

> **Autonomous Inventory Intelligence & Safe Human-in-the-Loop Operations for Small Retailers**  
> *Homingo Hack Days — Agents Track Submission*

[![Backend Tests](https://img.shields.io/badge/backend%20tests-142%20passed-brightgreen)](#verification--testing)
[![E2E Smoke Tests](https://img.shields.io/badge/e2e%20smoke%20tests-12%20passed-brightgreen)](#verification--testing)
[![Frontend Tests](https://img.shields.io/badge/frontend%20tests-18%20passed-brightgreen)](#verification--testing)
[![Frontend](https://img.shields.io/badge/frontend-React%2018%20%2B%20Vite%20%28Vercel%29-blue)](#tech-stack)
[![Backend](https://img.shields.io/badge/backend-FastAPI%20%2B%20Python%20%28Render%29-009688)](#tech-stack)
[![Database](https://img.shields.io/badge/database-Supabase%20PostgreSQL%20%28RLS%29-3ECF8E)](#supabase-database-schema--migration)
[![Auth](https://img.shields.io/badge/auth-Supabase%20Auth%20%28JWT%29-green)](#authentication--security-architecture)
[![Gemini](https://img.shields.io/badge/AI-Gemini%203.8%20Flash-orange)](#deterministic-math--gemini-ai-why-the-hybrid-model-matters)

---

## Table of Contents
1. [Release & Live Links](#release--live-links)
2. [The Problem & ShopOps Agent Solution](#the-problem--shopops-agent-solution)
3. [Core Features & Future Scope](#core-features--future-scope)
4. [The Autonomous Agent Workflow (7 Stages)](#the-autonomous-agent-workflow-7-stages)
5. [Deterministic Math + Gemini AI: Why the Hybrid Model Matters](#deterministic-math--gemini-ai-why-the-hybrid-model-matters)
6. [Owner Approval & Execution Safety Guarantees](#owner-approval--execution-safety-guarantees)
7. [System Architecture](#system-architecture)
8. [Authentication & Security Architecture](#authentication--security-architecture)
9. [Supabase Database Schema & Migration](#supabase-database-schema--migration)
10. [Tech Stack](#tech-stack)
11. [Environment Variables & Configuration](#environment-variables--configuration)
12. [Local Quickstart & Setup](#local-quickstart--setup)
13. [API Overview](#api-overview)
14. [Verification & Testing](#verification--testing)
15. [Deployment & Known Limitations](#deployment--known-limitations)
16. [Demo Video & Walkthrough Script](#demo-video--walkthrough-script)

---

## Release & Live Links

| Resource | Details |
| :--- | :--- |
| **Release Commit** | `3595f338b521ea77e91aeae0c1d8537026456c6c` |
| **GitHub Repository** | https://github.com/rona346/ShopOps-Agent |
| **Production Frontend (Vercel)** | https://shop-ops-agent.vercel.app |
| **Production Backend (Render)** | https://shopops-agent.onrender.com |

---

## The Problem & ShopOps Agent Solution

Small, independent retail businesses operate on razor-thin margins and face two opposing, costly operational traps every day:

1. **The Stockout Trap (Lost Revenue & Churned Customers):** When high-velocity products (e.g., fresh dairy, coffee beans, specialty staples) run out, customers walk out the door and shop at big-box competitors.
2. **The Overstock Trap (Trapped Working Capital):** Over-ordering slow-moving goods ties up scarce cash, clutters valuable stockroom space, and leads to inventory spoilage or markdowns.

### Why Existing Solutions Fail Small Retailers
- **Enterprise ERPs (SAP, NetSuite, Oracle):** Too expensive ($10k–$100k+/year), require months of configuration, and demand dedicated IT teams.
- **Manual Spreadsheets & Gut Feeling:** Error-prone, time-consuming, purely reactive, and forgotten during busy shifts.
- **Generic LLM Chatbots:** Prone to mathematical hallucinations, cannot calculate accurate replenishment quantities or costs reliably, and lack safe transactional execution controls.

**ShopOps Agent solves this dilemma** by providing an autonomous, deterministic inventory intelligence engine coupled with Google Gemini for contextual executive insights—protected by a non-negotiable **human-in-the-loop owner approval gate**.

---

## Target User: The Independent Small Retailer

ShopOps Agent is specifically designed for:
- **Independent Grocers & Bodegas:** Tracking perishables, dairy, staples, and daily turnover.
- **Specialty Boutiques & Coffee Roasters:** Balancing high-margin specialty items and packaging supplies.
- **Neighborhood Pharmacies & Hardware Stores:** Managing thousands of SKUs without an enterprise IT department.

These business owners wear every hat: store manager, cashier, buyer, and bookkeeper. They need a trusted co-pilot that flags risks early, does the math accurately, and asks for approval before taking operational action.

---

## Core Features & Future Scope

### Implemented Features
- **Inventory Monitoring & Catalog CRUD:** Track SKUs, quantities, reorder points, unit costs in **INR (`₹`)**, categories, and suppliers with search, pagination, and low-stock filtering.
- **Deterministic Stock Classification:** Rule-based Python engine classifies every SKU into `out_of_stock`, `low_stock`, `normal`, or `overstock`.
- **Reorder Recommendations:** Computes exact replenishment targets and INR (`₹`) cost estimates without altering on-hand inventory.
- **Gemini AI Insights & Grounded Q&A:** Synthesizes executive briefings and answers natural-language store questions grounded in deterministic catalog metrics, with automatic rule-based fallback (`allow_fallback=true`, `is_ai_generated: false`) if Gemini is unavailable or times out.
- **Stop Generation & Stale-Response Protection:** Cancel in-flight AI queries immediately via `AbortController` and prevent delayed responses from overwriting newer questions.
- **Human-in-the-Loop Owner Approvals:** Create approval requests from recommendations or manually, adjust proposed quantities, and explicitly `approve` or `reject` with audit notes.
- **Internal Reorder Task Tracking:** Execute approved requests into traceable internal `ReorderTask` records (`created` status) with 1:1 approval linkage and idempotency protection.

### Future Capabilities (Out of Scope for Current Release)
- **External Supplier Dispatch & Payments:** Automated supplier email/API PO submission and payment processing.
- **Receiving Workflow:** Physical delivery verification to increment on-hand inventory quantities.

---

## The Autonomous Agent Workflow (7 Stages)

ShopOps Agent preserves a rigorous, cyclical 7-stage autonomous operational loop:

```
    ┌──────────┐      ┌──────────┐      ┌──────────┐      ┌───────────────┐
    │ 1.OBSERVE│ ───► │ 2.ANALYZE│ ───► │  3.PLAN  │ ───► │4.ASK APPROVAL │
    └──────────┘      └──────────┘      └──────────┘      └───────┬───────┘
                                                                  │
                                                          [ Owner Decision ]
                                                          (Approve / Reject)
                                                                  │
    ┌──────────┐      ┌──────────┐      ┌──────────┐              ▼
    │ 7.REPORT │ ◄─── │ 6.VERIFY │ ◄─── │5.EXECUTE │ ◄────────────┘
    └──────────┘      └──────────┘      └──────────┘
```

1. **Observe:** Continuously monitors catalog stock levels, on-hand counts, unit costs, and defined reorder thresholds across all product categories.
2. **Analyze:** Purely deterministic classification of inventory health into four distinct states: `out_of_stock`, `low_stock`, `normal`, and `overstock`.
3. **Plan:** Computes exact replenishment quantities and projected cash outlay using mathematical formulas (e.g., `recommended_quantity = max(reorder_point * 2 - current_quantity, reorder_point)`).
4. **Ask Approval:** Transforms actionable plans into structured, transparent approval requests (`pending` status) with full unit economics and reasoning for the business owner.
5. **Execute:** Upon explicit owner approval, executes an **internal reorder task** (`created` status) only. Strictly forbids automated external supplier ordering, payment processing, or modifying on-hand inventory counts.
6. **Verify:** Asserts execution invariants—locks the approval request against duplicate execution (idempotency), confirms task logging in the operational backlog, and verifies on-hand inventory counts remain unchanged.
7. **Report:** Gemini AI synthesizes deterministic metrics into natural-language executive briefings, highlights urgency, and responds to owner questions.

---

## Deterministic Math + Gemini AI: Why the Hybrid Model Matters

Many AI projects delegate mathematical calculations directly to large language models. In retail operations, this is dangerous: LLMs can hallucinate quantities, miscalculate multiplication, or invent inconsistent numbers between turns.

ShopOps Agent enforces a **strict architectural separation of concerns**:

| Capability | Deterministic Python Engine (Source of Truth) | Google Gemini AI (Contextual Intelligence) |
|:---|:---|:---|
| **Stock Level Evaluation** | Evaluates exact inequality: `quantity <= reorder_point` | Explains retail consequences of the stockout |
| **Reorder Quantity Calculation** | Deterministic formula: `reorder_point * 2 - quantity` | Contextualizes whether to order early for holidays |
| **Supplier Cost Estimation** | Arithmetic: `recommended_quantity * unit_cost` | Summarizes working capital and cash outlay risks |
| **Execution Eligibility** | Strict state machine gate (`status == 'approved'`) | Cannot trigger or bypass approval or execution |
| **Conversational Inquiries** | Supplies verified structured context payload | Answers natural language questions grounded in verified data |

> **Key Invariant:** Gemini never calculates quantities or costs. It consumes the structured JSON payload produced by the deterministic engine and translates it into actionable business intelligence. All currency displays across inventory, analysis, AI insights/fallback, approvals, and reorder tasks are standardized in **INR (`₹`)**.

### Gemini Fallback Behavior & Reliability Controls

- **Bounded Timeout & Retries:** `get_gemini_client()` configures `DEFAULT_GEMINI_TIMEOUT_MS = 20_000` (20 seconds) via `google.genai.types.HttpOptions` so hung upstream requests fail fast and retry transient errors without blocking the API.
- **Deterministic Fallback (`allow_fallback=true`):** When `GEMINI_API_KEY` is unconfigured, times out, or fails, `GET /api/v1/agent/insights` and `POST /api/v1/agent/query` return deterministic rule-based responses (`is_ai_generated: false`) derived from the Python analysis engine. The frontend surfaces a **Rule-Based Fallback** badge when `is_ai_generated` is `false`.
- **Safe Parsing & Key Redaction:** Markdown-fenced JSON responses from Gemini are stripped and parsed cleanly, and API keys are redacted from logged/returned error messages.
- **Request Cancellation & Stale-Response Protection:** The AI Assistant UI supports **Stop Generation** via `AbortController` and guards against stale responses overwriting newer queries.

---

## Owner Approval & Execution Safety Guarantees

1. **Human-in-the-Loop (HITL) Governance:**
   - The agent proposes actions; only the verified store owner can approve them.
   - Owners can adjust proposed reorder quantities before approving.
   - Status transitions follow an atomic state machine: `pending` &rarr; `approved` / `rejected` &rarr; `executed`.
2. **Non-Destructive Invariant:**
   - Executing an approval **never modifies on-hand inventory counts**. In-store physical quantities only change when goods are physically received and scanned into the shop.
3. **Internal Task Creation (No External Mock Orders):**
   - Execution creates an internal, traceable `ReorderTask` with unique identifiers, timestamps, and audit metadata. It does not contact external suppliers or charge credit cards.
4. **Strict Idempotency Protection:**
   - Each approval request can only be executed once. Enforced at both the service layer and the database layer via PostgreSQL `UNIQUE (approval_id)`.
5. **Fail-Closed Security Architecture:**
   - In production (`ENVIRONMENT=production`), all protected routes require verified authentication. Missing, expired, or invalid tokens strictly fail closed (`HTTP 401 Unauthorized`).
   - If `OWNER_EMAIL` is configured, accounts with non-matching emails receive `HTTP 403 Forbidden`.

---

## System Architecture

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                    React 18 + Vite + TypeScript (Vercel)                │
│  Overview │ Inventory │ Analysis │ AI Agent (Stop/Abort) │ Approvals │ Tasks │
└───────────────────────────────┬───────────────────────┬─────────────────┘
                                │ Sign-In / Refresh     │ Bearer JWT
                                ▼                       ▼
                     ┌──────────────────┐    ┌────────────────────────────┐
                     │  Supabase Auth   │    │  FastAPI Backend (Render)  │
                     │  (GoTrue JWT)    │    │  • OWNER_EMAIL Auth Guard  │
                     └──────────────────┘    │  • Deterministic Math      │
                                             │  • Gemini 3.8 Flash +      │
                                             │    Rule-Based Fallback     │
                                             │  • Execution Coordinator   │
                                             └──────────────┬─────────────┘
                                                            │ service_role
                                                            │ (PostgREST)
                                                            ▼
┌─────────────────────────────────────────────────────────────────────────┐
│             Supabase PostgreSQL (Strict Fail-Closed RLS)                │
│  • inventory_products  (unique SKU, on-hand counts unchanged on exec)   │
│  • approval_requests   (pending → approved/rejected → executed)         │
│  • reorder_tasks       (UNIQUE approval_id — internal task log only)    │
└─────────────────────────────────────────────────────────────────────────┘

Safety Boundary: Execution creates an internal reorder task ONLY.
No external supplier orders, no payments, and no on-hand stock modifications.
```

### Repository Layout

```text
ShopOps_Agent/
├── backend/                       # Python + FastAPI Backend
│   ├── app/
│   │   ├── api/v1/                # Versioned REST API endpoints
│   │   │   ├── endpoints/
│   │   │   │   ├── inventory.py   # Product CRUD, pagination, search, low-stock filter
│   │   │   │   ├── analysis.py    # Deterministic inventory health & reorder engine
│   │   │   │   ├── agent.py       # Gemini AI executive briefings & grounded Q&A
│   │   │   │   ├── approvals.py   # Owner approval workflow & quantity customization
│   │   │   │   ├── tasks.py       # Internal reorder task tracking & status
│   │   │   │   └── auth.py        # Public health/status & token introspection
│   │   │   └── router.py          # Unified API Router (/api/v1)
│   │   ├── core/                  # App config, security guards, Supabase client, Gemini SDK
│   │   │   ├── config.py          # Pydantic Settings & environment variable parsing
│   │   │   ├── auth.py            # Centralized JWT verification & owner authorization
│   │   │   ├── supabase.py        # Supabase JWT verification & PostgREST client
│   │   │   ├── firebase.py        # Legacy Firebase client provider (fallback)
│   │   │   └── gemini.py          # Google Gemini client provider
│   │   ├── models/                # Pydantic schemas (Inventory, Analysis, Agent, Approvals, Tasks)
│   │   ├── services/              # Pure business logic & database services
│   │   │   ├── supabase_inventory.py # Supabase PostgreSQL inventory service
│   │   │   ├── supabase_approval.py  # Supabase PostgreSQL approval service
│   │   │   ├── supabase_task.py      # Supabase PostgreSQL task service
│   │   │   ├── inventory_analysis.py # Deterministic calculation engine
│   │   │   ├── agent.py              # Gemini AI agent service
│   │   │   └── execution.py          # Action execution & idempotency coordinator
│   │   └── main.py                # FastAPI entrypoint, exception handlers, and CORS
│   ├── migrations/                # Backend migration mirror (001_initial_schema.sql)
│   ├── tests/                     # 142 comprehensive automated tests
│   │   ├── run_tests.py           # Automated regression runner (142 passing tests)
│   │   ├── smoke_test_e2e.py      # 12-step end-to-end operational lifecycle test
│   │   ├── test_auth_api.py       # Supabase JWT & owner authorization tests
│   │   ├── test_supabase_repositories.py # Supabase PostgreSQL repository tests
│   │   └── test_live_cloud.py     # Live cloud integration test runner
│   ├── requirements.txt           # Minimal backend dependencies
│   └── README.md
│
├── frontend/                      # React + Vite + TypeScript Dashboard
│   ├── src/
│   │   ├── components/            # UI: Overview, Inventory, Analysis, Agent, Approvals, Tasks, AuthModal
│   │   ├── services/
│   │   │   ├── api.ts             # Type-safe API client with auto token refresh
│   │   │   ├── supabaseAuth.ts    # Zero-dependency Supabase GoTrue Auth client
│   │   │   └── firebase.ts        # Legacy Firebase client (fallback)
│   │   ├── types/                 # Shared TypeScript interfaces
│   │   ├── App.tsx                # Master dashboard shell, navigation & auth status
│   │   └── index.css              # Responsive modern styling for retail operations
│   ├── package.json               # Frontend scripts (dev, build, preview, test)
│   ├── tsconfig.json
│   ├── vite.config.ts
│   └── README.md
│
├── supabase/                      # Database Foundation
│   ├── migrations/
│   │   └── 20261124000001_initial_shopops_schema.sql # Core PostgreSQL schema migration
│   └── README.md                  # Supabase SQL execution guide
│
├── DEMO_SCRIPT.md                 # 3-5 minute demo video script for hackathon recording
├── .gitignore                     # Strict secret & credential isolation rules
└── README.md                      # Consolidated master documentation
```

---

## Authentication & Security Architecture

1. **Frontend Authentication:** The React dashboard uses a zero-external-dependency Supabase Auth client ([frontend/src/services/supabaseAuth.ts](frontend/src/services/supabaseAuth.ts)) talking directly to the Supabase GoTrue Auth API.
2. **Token Management & Refresh:**
   - Tokens are persisted in `localStorage`.
   - **Proactive Refresh:** Before making protected API calls, if the token is within 60 seconds of expiry, it is silently renewed in the background.
   - **Reactive Retry:** If an endpoint returns HTTP 401, the API client automatically attempts token refresh and retries the request once before redirecting to sign-in.
3. **Backend JWT Verification:** In [backend/app/core/supabase.py](backend/app/core/supabase.py), tokens are cryptographically verified using `SUPABASE_JWT_SECRET` (HS256) or verified via the Supabase Auth API endpoint `{SUPABASE_URL}/auth/v1/user`.
4. **Owner Authorization (`OWNER_EMAIL`):** The verified email claim is compared against `OWNER_EMAIL`. If a non-owner logs in, they are blocked with `HTTP 403 Forbidden`.
5. **Secrets Hygiene:**
   - `SUPABASE_SERVICE_ROLE_KEY` and `SUPABASE_JWT_SECRET` are **never** bundled into the frontend or exposed in `VITE_` variables.
   - The frontend only receives the public `VITE_SUPABASE_ANON_KEY`.

---

## Supabase Database Schema & Migration

The persistent data model consists of three PostgreSQL tables in the `public` schema:

1. **`inventory_products`**:
   - `id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text`
   - `sku VARCHAR(100) NOT NULL UNIQUE` (enforces catalog uniqueness)
   - `name`, `category`, `quantity`, `reorder_point`, `unit`, `unit_cost`, `supplier_name`, `description`
   - Automated `updated_at` triggers and performance indexes on `category`, `(quantity, reorder_point)`, and `created_at DESC`.
2. **`approval_requests`**:
   - `id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text`
   - `product_id TEXT NOT NULL REFERENCES inventory_products(id) ON DELETE RESTRICT`
   - `sku`, `product_name`, `current_quantity`, `proposed_reorder_quantity`, `reason`, `estimated_cost`
   - `status VARCHAR(20) DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'executed'))`
3. **`reorder_tasks`**:
   - `id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text`
   - `approval_id TEXT NOT NULL UNIQUE REFERENCES approval_requests(id) ON DELETE RESTRICT` (strictly prevents duplicate task creation)
   - `product_id TEXT NOT NULL REFERENCES inventory_products(id)`
   - `approved_reorder_quantity`, `estimated_cost`, `status`, timestamps.

### Row Level Security (RLS) Policy
All three tables have Row Level Security enabled (`ALTER TABLE ... ENABLE ROW LEVEL SECURITY;`) with **zero public/client policies**. Direct PostgREST queries from browser clients are completely denied (fail-closed). All database operations are mediated exclusively by the FastAPI backend using `SUPABASE_SERVICE_ROLE_KEY` (which has `BYPASSRLS` privileges).

### Migration Instructions
To apply the database schema to your Supabase project:
1. Open the [Supabase Dashboard](https://supabase.com/dashboard) and select your project.
2. Navigate to **SQL Editor** in the left sidebar and click **New query**.
3. Copy the entire contents of [supabase/migrations/20261124000001_initial_shopops_schema.sql](supabase/migrations/20261124000001_initial_shopops_schema.sql).
4. Click **Run** (`Ctrl+Enter`).
5. Verify in **Table Editor** that `inventory_products`, `approval_requests`, and `reorder_tasks` appear.

---

## Tech Stack

| Tier | Technologies | Purpose |
|:---|:---|:---|
| **Backend Framework** | **FastAPI** (Python 3.10+) | High-performance asynchronous REST API, OpenAPI docs |
| **Data Validation** | **Pydantic v2** & **Pydantic Settings** | Strict schemas, field validation, settings management |
| **Generative AI** | **Google Gemini API** (`gemini-3.8-flash`) | Executive briefing synthesis, grounded conversational inquiry |
| **Database** | **Supabase PostgreSQL** | Relational storage, triggers, indexes, fail-closed RLS |
| **Backend Auth** | **Supabase JWT** + PyJWT | Cryptographic token verification & `OWNER_EMAIL` authorization |
| **Frontend Framework** | **React 18**, **TypeScript**, **Vite** | Responsive, accessible retail owner dashboard |
| **Frontend Auth** | **Supabase GoTrue REST** | Lightweight, zero-dependency token storage & refresh |
| **Testing Harness** | `unittest`, `node:test`, `httpx` | 142 backend unit/integration tests, 12-step smoke test, 18 frontend tests |

---

## Environment Variables & Configuration

### Backend Variables (Render Dashboard / `backend/.env`)

| Variable Name | Description | Required | Example |
| :--- | :--- | :---: | :--- |
| `ENVIRONMENT` | Runtime environment (`production` or `development`) | Yes | `production` |
| `PORT` | Backend HTTP server port | No | `8000` |
| `API_V1_PREFIX` | Versioned API route prefix | No | `/api/v1` |
| `OWNER_EMAIL` | Authorized store owner email | Yes | `owner@yourstore.com` |
| `DEV_AUTH_TOKEN` | Local dev bearer token (ignored in `production`) | No | `shopops-dev-owner-token` |
| `ENABLE_DEV_AUTH` | Enables dev bearer token when `ENVIRONMENT=development` | No | `true` |
| `SUPABASE_URL` | Supabase project URL | Yes | `https://<ref>.supabase.co` |
| `SUPABASE_KEY` | Optional Supabase key fallback | No | *Confidential secret* |
| `SUPABASE_SERVICE_ROLE_KEY` | Privileged secret key for database operations | Yes | *Confidential secret* |
| `SUPABASE_JWT_SECRET` | Secret used to verify Supabase JWT signatures | Yes | *Confidential secret* |
| `DATABASE_URL` | Optional direct PostgreSQL connection string | No | *Confidential secret* |
| `GEMINI_API_KEY` | Google AI Studio API key | Yes | *Confidential secret* |
| `GEMINI_MODEL` | Gemini model identifier (default `gemini-3.8-flash`) | No | `gemini-3.8-flash` |
| `CORS_ORIGINS` | Permitted frontend origins | Yes | `https://shop-ops-agent.vercel.app` |
| `CORS_ORIGIN_REGEX` | Permitted origin regex for preview branches | No | `^https:\/\/.*\.vercel\.app$` |
| `FIREBASE_PROJECT_ID` | Optional legacy Firebase project ID fallback | No | `your_firebase_project_id` |
| `FIREBASE_CREDENTIALS_PATH` | Optional legacy Firebase service account path | No | `serviceAccountKey.json` |

> [!CAUTION]
> **Security Guardrail:** `SUPABASE_SERVICE_ROLE_KEY` and `SUPABASE_JWT_SECRET` must **ONLY** be set on the backend. Never commit them to Git or expose them in frontend environments.

### Frontend Variables (Vercel Dashboard / `frontend/.env`)

| Variable Name | Description | Required | Example |
| :--- | :--- | :---: | :--- |
| `VITE_API_BASE_URL` | Render backend base URL | Yes | `https://shopops-agent.onrender.com` |
| `VITE_SUPABASE_URL` | Supabase project URL | Yes | `https://<ref>.supabase.co` |
| `VITE_SUPABASE_ANON_KEY` | Public client key (safe for browser exposure) | Yes | `<public-anon-key>` |

---

## Local Quickstart & Setup

### Prerequisites
- Python 3.10+
- Node.js 18+ & npm
- Git

### 1. Configure & Start Backend
```bash
cd backend
python -m venv venv

# Windows:
.\venv\Scripts\activate
# macOS/Linux:
# source venv/bin/activate

pip install -r requirements.txt
cp .env.example .env

# Start FastAPI dev server
uvicorn app.main:app --reload --port 8000
```
- Health Check: [http://localhost:8000/health](http://localhost:8000/health)
- OpenAPI Docs: [http://localhost:8000/docs](http://localhost:8000/docs)

### 2. Configure & Start Frontend
In a separate terminal:
```bash
cd frontend
npm install
cp .env.example .env

# Start Vite dev server
npm run dev
```
- Open [http://localhost:5173](http://localhost:5173) in your browser.

---

## API Overview

All `/api/v1/*` business endpoints require a valid Supabase `Bearer` JWT matching `OWNER_EMAIL` in production (except public `/`, `/health`, and `/api/v1/auth/status`).

| Area | Endpoints | Purpose |
| :--- | :--- | :--- |
| **Core & Health** | `GET /`, `GET /health` | Service metadata and standalone health probe |
| **Authentication** | `GET /api/v1/auth/status`, `GET /api/v1/auth/me` | Active auth provider status and verified owner profile |
| **Inventory** | `GET / POST /api/v1/inventory`, `GET / PATCH / DELETE /api/v1/inventory/{product_id}`, `GET /api/v1/inventory/low-stock` | Product CRUD, unique SKU enforcement, search, pagination, low-stock filter |
| **Analysis** | `GET /api/v1/inventory/analysis`, `GET /api/v1/inventory/reorder-recommendations` | Deterministic stock classification and INR (`₹`) reorder planning |
| **AI Agent** | `GET /api/v1/agent/insights`, `POST /api/v1/agent/query` | Gemini briefings & grounded Q&A with deterministic fallback (`allow_fallback=true`) |
| **Approvals** | `GET / POST /api/v1/approvals`, `POST /api/v1/approvals/from-recommendation`, `PATCH /api/v1/approvals/{request_id}`, `POST /api/v1/approvals/{request_id}/approve\|reject\|execute` | Owner HITL proposal review, quantity adjustment, decision, and execution trigger |
| **Reorder Tasks** | `GET /api/v1/tasks`, `GET /api/v1/tasks/{task_id}`, `GET /api/v1/tasks/by-approval/{approval_id}` | Internal reorder task audit log and 1:1 approval linkage |

---

## Verification & Testing

The project maintains a multi-tiered test suite covering backend logic, E2E smoke steps, and frontend unit tests:

### 1. Backend Regression Suite (142 Tests)
Runs all unit and integration tests across inventory CRUD, deterministic analysis, Gemini AI prompts/fallback/redaction, approval state machine, execution idempotency, Supabase repositories, CORS/error sanitization, and JWT auth:
```bash
cd backend
.\venv\Scripts\python.exe tests/run_tests.py
```
```text
Ran 142 tests in 1.214s
OK
============================================================
TEST EXECUTION SUMMARY:
Total Tests Run: 142
Passed: 142
Failures: 0
Errors: 0
============================================================
```

### 2. End-to-End Operational Lifecycle Smoke Test (12 Steps)
Validates the complete 7-stage loop with mock repositories:
```bash
cd backend
.\venv\Scripts\python.exe tests/smoke_test_e2e.py
```
```text
  [STEP 1 PASS] Backend /health reports healthy status.
  [STEP 2 PASS] Created test product ID (SKU: SMOKE-MILK-001, Qty: 50).
  [STEP 3 PASS] Product confirmed present in inventory catalog query.
  [STEP 4 PASS] Patched qty to 8 (<20). Deterministic analysis: status='low_stock', recommended=32.
  [STEP 5 PASS] Approval request created as 'pending'. Quantity edited to 30 units.
  [STEP 6 PASS] Request successfully transitioned to 'approved'.
  [STEP 7 PASS] Executed approval. Created internal reorder task.
  [STEP 8 PASS] Reorder task confirmed in task backlog with status 'created'.
  [STEP 9 PASS] Approval confirmed in status 'executed'.
  [STEP 10 PASS] Invariant verified: Inventory quantity remains at 8 (non-destructive).
  [STEP 11 PASS] Idempotency verified: Duplicate execution was blocked with HTTP 400.
  [STEP 12 PASS] Authentication verified (401 on unauthenticated) & unconfigured handling verified.
```

### 3. Frontend Unit Tests (18 Tests)
Verifies Supabase config detection, token lifecycle & 401 reactive retry, AI fallback helper state, `AbortController` cancellation/stale-response protection, and `formatINR` currency formatting:
```bash
cd frontend
npm test
```
```text
ℹ tests 18
ℹ pass 18
ℹ fail 0
```

### 4. Frontend Production Build & Typecheck
```bash
cd frontend
npm run build
```
Runs `tsc -b && vite build` to verify TypeScript compilation and bundle the production assets.

---

## Deployment & Known Limitations

### Verified Release State (`3595f338b521ea77e91aeae0c1d8537026456c6c`)
- [x] **142/142** backend unit and integration tests passed (`backend/tests/run_tests.py`).
- [x] **18/18** frontend unit tests passed (`npm test`).
- [x] Local `HEAD` and GitHub `main` verified at `3595f338b521ea77e91aeae0c1d8537026456c6c`.
- [x] Production frontend (`https://shop-ops-agent.vercel.app`) and backend (`https://shopops-agent.onrender.com`) deployed on `3595f338b521ea77e91aeae0c1d8537026456c6c`.

### Known Limitations
1. **Non-Atomic Multi-Step Execution:** `ActionExecutionService.execute_approval` orchestrates sequential HTTP PostgREST calls (`create_task` → `get_task` persistence verification → `mark_executed`) rather than a single PostgreSQL SQL transaction. If `mark_executed` fails after `create_task` succeeds, the `reorder_tasks` row will exist while `approval_requests.status` remains `approved`. Subsequent retries remain safely blocked by `uq_reorder_tasks_approval_id` (`DuplicateExecutionError`, HTTP `400`).
2. **Internal Task Execution Only:** Executing an approval creates an internal `ReorderTask` record for store-owner follow-up; it does not dispatch supplier emails/POs, process payments, or modify on-hand inventory quantities.
3. **Legacy Firestore Fallback:** If Supabase is unconfigured and the legacy `FirestoreTaskService` is used, Firestore lacks a database-level unique constraint on `approval_id` (production deployments use Supabase PostgreSQL).
4. **Render Free-Tier Cold Starts & Client Blockers:** Initial requests to `https://shopops-agent.onrender.com` after idle periods may experience cold-start latency, and strict browser privacy extensions may block client-side `/health` probes (`net::ERR_BLOCKED_BY_CLIENT`).
5. **Authenticated Production Smoke Test on `3595f33`:** The unauthenticated sign-in screen on `https://shop-ops-agent.vercel.app` was verified, while full authenticated interactive verification on commit `3595f338b521ea77e91aeae0c1d8537026456c6c` requires signing in with the configured `OWNER_EMAIL` account.

---

## Demo Video & Walkthrough Script

A complete, timed 3–5 minute presentation script tailored for the Homingo Hack Days submission is available in [DEMO_SCRIPT.md](DEMO_SCRIPT.md). *(Demo video recording pending.)*

It guides judges through:
1. **The Small Retail Dilemma** (0:00–0:45)
2. **The Observe & Analyze Loop** (0:45–1:30)
3. **Grounded Gemini AI Copilot** (1:30–2:25)
4. **Human-in-the-Loop Approval Gate** (2:25–3:15)
5. **Safe Execution & Invariants** (3:15–4:05)
6. **Architecture & Security Guarantees** (4:05–4:30)
