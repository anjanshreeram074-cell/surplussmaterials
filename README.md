# BuildBack — Surplus Construction Materials Marketplace

Django web app to buy and sell leftover construction materials within a 20 km local radius, paired with a Transport Cost & Savings Calculator.

## Quick Setup (Local & Production)

1. **Create MySQL Database**
   ```sql
   CREATE DATABASE buildback CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   ```
2. **Configure Environment**
   Copy `.env.example` to `.env` and fill in your values:
   - `SECRET_KEY`, `DEBUG=True` (dev) or `DEBUG=False` (production)
   - `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`
   - `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` (or `DATABASE_URL`)
   - `GOOGLE_MAPS_API_KEY`, `GOOGLE_MAPS_SERVER_API_KEY`
   - `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`
3. **Install Dependencies & Migrate**
   ```bash
   python -m venv .venv
   # Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
   pip install -r requirements.txt
   python manage.py migrate
   python manage.py collectstatic --noinput
   python manage.py createsuperuser
   ```
4. **Run**
   - Development: `python manage.py runserver`
   - Production (Linux): `gunicorn buildback.wsgi:application --log-file -` (configured in `Procfile`)

## Verification

Run the test suite (uses in-memory SQLite when `DATABASE_URL=sqlite:///:memory:` is set, or MySQL when configured):

```powershell
$env:DATABASE_URL="sqlite:///:memory:"
.\.venv\Scripts\python.exe manage.py test marketplace --verbosity 2
```
