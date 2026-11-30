# Oracto ⚡

<p align="center">
  <strong>Intelligent, Multi-Tier LLM Routing & Cost Optimization Gateway</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11+-3776AB?style=flat&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/FastAPI-0.115+-009688?style=flat&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/React-19-61DAFB?style=flat&logo=react&logoColor=black" alt="React 19" />
  <img src="https://img.shields.io/badge/TypeScript-5.x-3178C6?style=flat&logo=typescript&logoColor=white" alt="TypeScript" />
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED?style=flat&logo=docker&logoColor=white" alt="Docker Compose" />
  <img src="https://img.shields.io/badge/scikit--learn-1.6+-F7931E?style=flat&logo=scikit-learn&logoColor=white" alt="scikit-learn" />
  <img src="https://img.shields.io/badge/License-MIT-green.svg?style=flat" alt="License: MIT" />
</p>

---

## 📖 Overview

**Oracto** is an intelligent AI gateway and model router designed to slash LLM API costs by up to **80%** without compromising response quality.

Instead of sending every query to expensive frontier models, Oracto uses a real-time **machine learning complexity classifier** to analyze incoming prompts and dynamically route them across **6 providers organized into 3 tiers** (with primary and secondary fallbacks per tier):

* **Tier 1 (Simple)**: Primary **Ollama** (`llama3.2:3b`) | Secondary **Groq** (`qwen/qwen3.8-27b`)
* **Tier 2 (Moderate)**: Primary **Google Gemini** (`gemini-3.8-flash`) | Secondary **OpenAI** (`gpt-4o-mini`)
* **Tier 3 (Complex / Frontier)**: Primary **Anthropic Claude** (`claude-sonnet-4-6`) | Secondary **Cloudflare Workers AI** (`@cf/zai-org/glm-4.7-flash`)

If a lower-tier or primary provider encounters an error, timeout, or fails quality criteria, Oracto's **automated fallback & escalation engine** seamlessly retries with the tier's secondary provider or promotes the query to a higher tier while recording full execution traces.

---

## 🚀 Key Features

* **🧠 ML Prompt Complexity Classification**: A fast Logistic Regression pipeline with feature extraction (word count, code syntax markers, reasoning keywords, constraints, and question structure) that classifies prompts in milliseconds.
* **🔀 6-Provider Multi-Tier Routing**: Routes requests to the most cost-effective tier and falls back between primary and secondary providers per tier (`Ollama`/`Groq` → `Gemini`/`OpenAI` → `Claude`/`Cloudflare`).
* **🛡️ Self-Healing Escalation & Fallbacks**: Automatically falls back or escalates across providers when latency budgets, timeouts, or quality thresholds are breached.
* **💰 Real-Time Cost & Baseline Savings Tracker**: Computes input/output token costs against a 100% frontier model baseline, visualizing net dollars and percentages saved.
* **📐 NLP Evaluation & Benchmarking Suite**: Evaluate responses with automated NLP metrics (Perplexity, BLEU, ROUGE, semantic similarity), manage custom evaluation datasets, and run routed-vs-baseline benchmarks.
* **🔐 JWT Authentication & Multi-User Isolation**: Secure registration/login with refresh token rotation and per-user isolation for routing configs, request histories, analytics, and evaluation runs.
* **🧪 Interactive Playground**: Test prompts live in the web console, inspect token usage, latency breakdowns, and view step-by-step execution traces.
* **📊 Comprehensive Observability Dashboard**: Built-in dashboards for tier distribution, provider uptime, escalation rates, quality scores, and historic query auditing.
* **🐳 Production-Ready Containerization**: Reproducible deployment via Docker Compose with health checks and persistent volume storage.

---

## 🏛️ System Architecture

```mermaid
flowchart TD
    User([Client / User]) -->|HTTP + JWT| UI[Oracto Frontend / API]
    UI -->|Inference Request| Gateway[FastAPI Router Gateway]
    
    subgraph Analysis & Routing Pipeline
        Gateway --> FE[Feature Extractor]
        FE --> ML[ML Complexity Classifier\nSimple / Moderate / Complex]
        ML --> Router[Routing Policy Engine]
    end

    subgraph Model Tier Execution
        Router -->|Tier 1: Simple| T1[Primary: Ollama llama3.2:3b\nSecondary: Groq qwen3.8-27b]
        Router -->|Tier 2: Moderate| T2[Primary: Gemini 3.8 Flash\nSecondary: OpenAI gpt-4o-mini]
        Router -->|Tier 3: Complex| T3[Primary: Claude Sonnet 4.6\nSecondary: Cloudflare GLM-4.7-Flash]
    end

    subgraph Quality & Escalation
        T1 -.->|Failure / Low Quality| Escalate[Escalation & Fallback Service]
        T2 -.->|Failure / Low Quality| Escalate
        Escalate -->|Promote Tier| T3
    end

    T1 --> QualityCheck[Quality Evaluation & Cost Tracker]
    T2 --> QualityCheck
    T3 --> QualityCheck

    QualityCheck --> DB[(SQLite Database\nUsers, Records & Metrics)]
    QualityCheck --> Output([Response + Execution Trace])
```

---

## 🎯 Model Tier Matrix

| Tier | Complexity | Role | Provider | Default Model | Input / 1K | Output / 1K |
|---|:---:|:---:|---|---|:---:|:---:|
| **Tier 1** | Simple | Primary | **Ollama** | `llama3.2:3b` | **$0.00** | **$0.00** |
| **Tier 1** | Simple | Secondary | **Groq** | `qwen/qwen3.8-27b` | **$0.00010** | **$0.00020** |
| **Tier 2** | Moderate | Primary | **Google Gemini** | `gemini-3.8-flash` | **$0.00075** | **$0.00375** |
| **Tier 2** | Moderate | Secondary | **OpenAI** | `gpt-4o-mini` | **$0.00015** | **$0.00060** |
| **Tier 3** | Complex | Primary (Benchmark) | **Anthropic** | `claude-sonnet-4-6` | **$0.00300** | **$0.01500** |
| **Tier 3** | Complex | Secondary | **Cloudflare Workers AI** | `@cf/zai-org/glm-4.7-flash` | *Cost Unknown* | *Cost Unknown* |

*Pricing, priorities, and models can be customized in [`backend/app/core/models.yaml`](backend/app/core/models.yaml).*

---

## ⚡ Quick Start with Docker

### 1. Prerequisites
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed and running.

### 2. Configure Environment
Copy `.env.example` to `.env` (and `backend/.env.example` to `backend/.env` for local runs):
```bash
cp .env.example .env
```
Add your provider API keys to `.env`:
```env
GEMINI_API_KEY=your_gemini_api_key_here
ANTHROPIC_API_KEY=your_anthropic_api_key_here
OLLAMA_API_KEY=your_ollama_api_key_here
OLLAMA_BASE_URL=https://ollama.com
GROQ_API_KEY=your_groq_api_key_here
OPENAI_API_KEY=your_openai_api_key_here
CLOUDFLARE_ACCOUNT_ID=your_cloudflare_account_id
CLOUDFLARE_API_TOKEN=your_cloudflare_api_token
VITE_API_BASE_URL=http://localhost:8000/api/v1
```
*(Leave any key blank if you do not plan to test that specific provider).*

### 3. Build and Start
```bash
docker compose build
docker compose up
```

### 4. Access the Services
* **Frontend Web Application**: [http://localhost](http://localhost)
* **Backend API Base**: [http://localhost:8000](http://localhost:8000)
* **Interactive Swagger API Docs**: [http://localhost:8000/docs](http://localhost:8000/docs)
* **API Health Check**: [http://localhost:8000/health](http://localhost:8000/health)

To stop the containers:
```bash
docker compose down
```
*(The SQLite database persists in the Docker volume `oracto_data` across container restarts).*

---

## 🛠️ Local Development Setup

### 1. Backend Setup

```bash
cd backend

# Copy environment template and add your keys
cp .env.example .env

# Create & activate virtual environment
python -m venv .venv

# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Start the API server
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### 2. Frontend Setup

```bash
cd frontend-app

# Install dependencies
npm install

# Start Vite dev server
npm run dev
```

Visit [http://localhost:5173](http://localhost:5173) in your browser.

---

## 🧪 Running Tests & Build Checks

Run the backend unit and integration test suite:
```bash
pytest backend/tests -v
```

Run the frontend TypeScript check and production Vite build:
```bash
cd frontend-app
npm run build
```

---

## 📂 Repository Structure

```
.
├── backend/                        # FastAPI Backend Application
│   ├── app/
│   │   ├── api/                    # Auth, routes, benchmark, evaluation & health
│   │   ├── core/                   # Config, auth_config, models.yaml & registry
│   │   ├── database/               # SQLAlchemy engine, session & migrations
│   │   ├── dependencies/           # JWT auth dependencies
│   │   ├── models/                 # ORM models (users, tokens, completions, evals)
│   │   ├── schemas/                # Pydantic request/response schemas
│   │   └── services/               # Routing, ML classifier, NLP eval, cost & auth
│   ├── tests/                      # Automated pytest test suite
│   ├── .env.example                # Backend environment variable template
│   ├── Dockerfile                  # Backend Docker image specification
│   ├── main.py                     # ASGI FastAPI entrypoint
│   └── requirements.txt            # Python dependencies
│
├── frontend-app/                   # React 19 + TypeScript + Vite Frontend
│   ├── src/
│   │   ├── components/             # UI components, ProtectedRoute & NlpMetricCard
│   │   ├── context/                # AuthContext for JWT session state
│   │   ├── layouts/                # MainLayout and navigation sidebar
│   │   ├── pages/                  # Dashboard, Playground, Evaluation, Analytics, etc.
│   │   ├── services/               # API & auth clients
│   │   └── types/                  # TypeScript interfaces
│   ├── Dockerfile                  # Multi-stage production build (Node + Nginx)
│   ├── nginx.conf                  # Nginx proxy & SPA router config
│   └── package.json                # Frontend dependencies
│
├── .env.example                    # Root Docker environment template
├── .gitignore                      # Git ignore rules for Python, Node, .env & DBs
├── docker-compose.yml              # Multi-container orchestration
└── README.md                       # Project documentation
```

---

## 📡 REST API Reference

### Authentication
| Endpoint | Method | Description |
|---|:---:|---|
| `/api/v1/auth/register` | `POST` | Register a new user account |
| `/api/v1/auth/login` | `POST` | Authenticate and receive JWT access token + refresh cookie |
| `/api/v1/auth/refresh` | `POST` | Rotate refresh token and issue a new access token |
| `/api/v1/auth/logout` | `POST` | Revoke refresh token and clear cookie |
| `/api/v1/auth/me` | `GET` | Get current authenticated user profile |

### Routing, Completions & Analytics
| Endpoint | Method | Description |
|---|:---:|---|
| `/health` | `GET` | Service status and provider health check |
| `/api/v1/completions` | `POST` | Send prompt for ML classification & multi-tier routing |
| `/api/v1/models` | `GET` | List registered models, tier assignments, and costs |
| `/api/v1/routing-config` | `GET` | Retrieve user's active routing thresholds and rules |
| `/api/v1/routing-config` | `PUT` | Update user's routing thresholds dynamically |
| `/api/v1/requests` | `GET` | List user's past requests, tier selections, and latencies |
| `/api/v1/requests/{id}` | `GET` | Retrieve full execution trace and escalation log |
| `/api/v1/stats` | `GET` | Overview metrics: cost saved, queries routed, SLA |
| `/api/v1/analytics/cost` | `GET` | Detailed token cost breakdowns and savings |
| `/api/v1/analytics/routing` | `GET` | Routing tier and provider distribution metrics |
| `/api/v1/analytics/quality` | `GET` | Response quality score analytics |
| `/api/v1/analytics/escalation` | `GET` | Fallback and escalation rate analytics |
| `/api/v1/classifier/status` | `GET` | Current ML complexity classifier status |
| `/api/v1/classifier/report` | `GET` | Precision, recall, and accuracy metrics for the ML model |
| `/api/v1/classifier/retrain` | `POST` | Trigger retraining of prompt complexity classifier |

### NLP Evaluation & Benchmarking
| Endpoint | Method | Description |
|---|:---:|---|
| `/api/v1/evaluation/datasets` | `GET` | List built-in and custom evaluation dataset items |
| `/api/v1/evaluation/datasets/items` | `POST` | Add a custom evaluation dataset item |
| `/api/v1/evaluation/datasets/items/{id}` | `DELETE` | Delete a custom evaluation dataset item |
| `/api/v1/evaluation/run` | `POST` | Run NLP evaluation (Perplexity, BLEU, ROUGE, similarity) |
| `/api/v1/evaluation/latest` | `GET` | Retrieve latest evaluation run results |
| `/api/v1/evaluation/runs` | `GET` | List past evaluation runs |
| `/api/v1/evaluation/runs/{id}` | `GET` | Retrieve detailed results for a specific evaluation run |
| `/api/v1/benchmark/run` | `POST` | Run routed vs. frontier baseline benchmark |
| `/api/v1/benchmark/latest` | `GET` | Retrieve latest benchmark run |
| `/api/v1/benchmark/results` | `GET` | List all benchmark run summaries |

---

## 🤝 Contributing

1. Fork the repository.
2. Create your feature branch (`git checkout -b feature/amazing-feature`).
3. Commit your changes (`git commit -m "Add amazing feature"`).
4. Run tests and build checks (`pytest backend/tests -v` and `npm run build`).
5. Push to the branch (`git push origin feature/amazing-feature`).
6. Open a Pull Request.
