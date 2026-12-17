# BuildBack — Surplus Construction Materials Marketplace

Next.js + Django full-stack web app to buy and sell leftover construction materials within a 20 km local radius, paired with a Transport Cost & Savings Calculator and PostgreSQL backend.

## Quick Setup (Local & Production)

1. **Create PostgreSQL Database**
   ```sql
   CREATE DATABASE buildback;
   ```
2. **Configure Environment**
   Copy `.env.example` to `.env` and fill in your values:
   - `SECRET_KEY`, `DEBUG=True` (dev) or `DEBUG=False` (production)
   - `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `FRONTEND_URL`
   - `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` (or `DATABASE_URL=postgres://...`)
   - `GOOGLE_MAPS_API_KEY`, `GOOGLE_MAPS_SERVER_API_KEY`
   - `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`
3. **Install Backend Dependencies & Migrate**
   ```bash
   python -m venv .venv
   # Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
   pip install -r requirements.txt
   python manage.py migrate
   python manage.py collectstatic --noinput
   python manage.py createsuperuser
   ```
4. **Install & Run Frontend (Next.js)**
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
   - Backend API (Django): `python manage.py runserver` (`http://127.0.0.1:8000`)
   - Frontend (Next.js): `npm run dev` (`http://localhost:3000`, proxies `/api/*` and `/media/*` to Django)
   - Production WSGI (Linux): `gunicorn buildback.wsgi:application --log-file -` (configured in `Procfile`)

## Verification

Run the Django test suite:

```powershell
$env:DATABASE_URL="sqlite:///:memory:"
.\.venv\Scripts\python.exe manage.py test marketplace --verbosity 2
```

Run the Next.js production build & lint check:

```powershell
cd frontend
npm run lint
npm run build
```

## Full-Stack Production Deployment

### Option 1: Vercel Frontend + Render/Railway Backend (Recommended for Vercel)

Deploy the Next.js frontend on **Vercel** (`frontend/`) and the Django + PostgreSQL API on **Render** (using `render.yaml`) or **Railway** (using `railway.toml`):

1. **Deploy the Django Backend + PostgreSQL** (Render or Railway):
   - Set environment variables on the backend service:
     - `DEBUG=False`
     - `SECRET_KEY=<random-64-char-secret>`
     - `DATABASE_URL=<managed-postgres-connection-string>`
     - `TRUST_PROXY_HEADERS=True`
     - `FRONTEND_URL=https://<your-project>.vercel.app`
     - `CSRF_TRUSTED_ORIGINS=https://<your-project>.vercel.app,https://<your-backend-domain>`
     - `ALLOW_VERCEL_PREVIEWS=True` (optional, if you want Vercel preview URLs `https://*.vercel.app` to pass CSRF checks)
     - `GOOGLE_MAPS_API_KEY`, `GOOGLE_MAPS_SERVER_API_KEY`
     - `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`
2. **Deploy the Next.js Frontend on Vercel**:
   - Import `https://github.com/anjanshreeram074-cell/surplussmaterials.git` in Vercel.
   - Set **Root Directory** to `frontend` (uses `frontend/vercel.json` and Next.js preset).
   - Add Environment Variable:
     - `BACKEND_ORIGIN=https://<your-backend-domain>` (no trailing slash).
   - Deploy. All `/api/*` and `/media/*` requests are proxied server-side by Next.js Route Handlers with CSRF cookies, session cookies, and client IP forwarding intact.

### Option 2: Docker Compose (Next.js + Django + PostgreSQL)

```bash
cp .env.example .env
# Set a strong SECRET_KEY, DB_PASSWORD, Google Maps, and Cloudinary keys in .env
docker compose up --build -d
```

- Frontend (Next.js): `http://localhost:3000`
- Backend API (Django + Gunicorn): `http://localhost:8000` (`/api/health/`)
- Database: PostgreSQL 16 (`db:5432`)

### Option 3: Render Blueprint

Deploy directly using `render.yaml`, which connects:
1. `buildback-db` (managed PostgreSQL)
2. `buildback-api` (Django + Gunicorn + `migrate --noinput` + `/api/health/`)
3. `buildback-web` (Next.js proxying `/api/*` and `/media/*` to `BACKEND_ORIGIN`)

Set `GOOGLE_MAPS_*` and `CLOUDINARY_*` environment variables in Render before going live.

### Option 4: Railway Deployment (PostgreSQL + Django API + Next.js Frontend)

This repository includes `railway.toml`, `Dockerfile.backend`, `frontend/railway.toml`, and `frontend/Dockerfile` plus runtime `/api/*` and `/media/*` proxying via Next.js Route Handlers:

1. **Add PostgreSQL Database** in your Railway project (`+ New` -> `Database` -> `PostgreSQL`).
2. **Deploy Backend Service** (`Root Directory`: `/` — uses `railway.toml` + `Dockerfile.backend`):
   - Set variables:
     - `DEBUG=False`
     - `SECRET_KEY=<random-64-char-secret>`
     - `DATABASE_URL=${{Postgres.DATABASE_URL}}`
     - `TRUST_PROXY_HEADERS=True`
     - `SECURE_SSL_REDIRECT=False` (when proxied via Next.js over private networking; Railway terminates HTTPS at the public edge)
     - `FRONTEND_URL=https://<your-frontend-domain>.up.railway.app`
     - `CSRF_TRUSTED_ORIGINS=https://<your-frontend-domain>.up.railway.app,https://<your-backend-domain>.up.railway.app`
     - `GOOGLE_MAPS_API_KEY`, `GOOGLE_MAPS_SERVER_API_KEY`, `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`
3. **Deploy Frontend Service** (`Root Directory`: `frontend` — uses `frontend/railway.toml` + `frontend/Dockerfile`):
   - Set variable:
     - `BACKEND_ORIGIN=http://<backend-service-name>.railway.internal:8000` (or `https://<your-backend-domain>.up.railway.app`)
4. **Optional:** Install Railway CLI (`npm i -g @railway/cli`) to link and deploy from the terminal (`railway login`, `railway up`).
