# ORACTO AI — Free Cloud Deployment Guide (Neon + Render + Vercel)

This guide deploys **Oracto AI** completely free for your college project review using:
- **Database**: Neon PostgreSQL (Free Tier)
- **Backend**: Render Web Service (Free Plan, 512 MB RAM)
- **Frontend**: Vercel Hobby (Free Plan)

---

## 1. Create the Database on Neon (Free)

1. Sign in at [neon.tech](https://neon.tech) and click **New Project**.
2. Choose a project name (e.g. `oracto-db`), PostgreSQL 16, and the region closest to your Render region (e.g. **Oregon / US West** or **Frankfurt / EU**).
3. Copy the **Connection String** (make sure **Pooled** or direct `postgresql://...` with `?sslmode=require` is copied).
   - Example: `postgresql://user:password@ep-xyz.us-east-2.aws.neon.tech/neondb?sslmode=require`
4. Keep this URL ready for Render's `DATABASE_URL` environment variable.
   - Oracto automatically creates all tables and seeds the 30 offline knowledge records + 330 variations on first startup.

---

## 2. Deploy the Backend on Render (Free Plan)

### Option A: Blueprint (`render.yaml`)
1. Push your repository to GitHub (when ready).
2. In [dashboard.render.com](https://dashboard.render.com), click **New → Blueprint** and select your `Oracto-AI` repository.
3. Render reads [`render.yaml`](render.yaml) automatically.

### Option B: Manual Web Service Setup
- **Root Directory**: `backend`
- **Runtime**: `Python 3`
- **Instance Type**: `Free` (512 MB RAM)
- **Build Command**:
  ```bash
  pip install --upgrade pip && pip install -r requirements-render.txt
  ```
- **Start Command**:
  ```bash
  uvicorn main:app --host 0.0.0.0 --port $PORT
  ```
- **Health Check Path**: `/health`

### Required Render Environment Variables
| Variable | Value / Description |
|---|---|
| `PYTHON_VERSION` | `3.11.9` |
| `DATABASE_URL` | Your Neon PostgreSQL connection string (`postgresql://...?sslmode=require`) |
| `JWT_SECRET_KEY` | Random secret string (at least 32 characters) |
| `ORACTO_ENCRYPTION_KEY` | Generate via `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `ALLOW_ENV_PROVIDER_FALLBACK` | `false` *(ensures users supply their own BYOK keys or use Offline Knowledge Base)* |
| `ENABLE_LOCAL_PERPLEXITY` | `false` *(keeps RAM well under Render's 512 MB limit)* |
| `ENABLE_OFFLINE_EMBEDDINGS` | `false` |
| `COOKIE_SECURE` | `true` |
| `COOKIE_SAMESITE` | `lax` |
| `CORS_ORIGINS` | Your Vercel URL, e.g. `https://oracto-ai.vercel.app` |
| `RATE_LIMIT_ENABLED` | `true` |
| `DEBUG` | `false` |

Once deployed, note your Render URL (e.g., `https://oracto-api.onrender.com`) and verify `https://oracto-api.onrender.com/health` returns `{"status": "healthy"}`.

---

## 3. Deploy the Frontend on Vercel (Hobby Free)

1. If your Render service URL is not `https://oracto-api.onrender.com`, update the destination URL in [`frontend-app/vercel.json`](frontend-app/vercel.json).
2. In [vercel.com](https://vercel.com), click **Add New → Project** and import your `Oracto-AI` repository.
3. Configure Build Settings:
   - **Root Directory**: `frontend-app`
   - **Framework Preset**: `Vite`
   - **Build Command**: `npm run build`
   - **Output Directory**: `dist`
4. Add Environment Variable in Vercel:
   - `VITE_API_BASE_URL` = `/api/v1` *(routes through Vercel's same-origin proxy in `vercel.json`, ensuring HTTP-only refresh cookies work in all browsers)*.
5. Click **Deploy**.
6. Copy your Vercel production URL (e.g. `https://oracto-ai.vercel.app`) and add it to Render's `CORS_ORIGINS` variable.

---

## 4. Free-Tier Notes for College Demo
- **Render Cold Start**: Render Free services sleep after 15 minutes of inactivity and take ~30–50 seconds to wake up on the first request. Open `/health` or refresh once 1 minute before your demo.
- **No Paid Keys Needed to Demo**: Users can register, test BYOK keys on `/api-keys`, or ask any of the 30 supported questions in `/playground` — Oracto's Offline Knowledge Base responds automatically with `$0.00` API cost when no cloud keys are configured.
