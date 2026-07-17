# Windows Setup

```powershell
cd enterprise-crm-api
py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` for SQLite:

```env
DATABASE_URL=sqlite:///./crm.db
REDIS_URL=
CORS_ORIGINS=http://localhost:3000,http://localhost:5173
TRUSTED_HOSTS=localhost,127.0.0.1,testserver
```

Run:

```powershell
alembic upgrade head
python -m scripts.seed
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs`.

## Common fixes

- Run commands from the folder containing `alembic.ini`.
- Use Python 3.12 or 3.13.
- If PowerShell blocks activation, use the process-scoped execution policy command above.
- CORS and trusted-host lists accept either comma-separated values or JSON arrays.
- Delete `crm.db` only when intentionally resetting local demonstration data.
