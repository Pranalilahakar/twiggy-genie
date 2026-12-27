# Database Setup

## Isolated test database

Tests and evaluation writes must use `twiggy_genie_test_db`, never
`twiggy_genie_db`.

Example PostgreSQL/PowerShell setup:

```powershell
psql -U postgres -c "CREATE DATABASE twiggy_genie_test_db WITH TEMPLATE template0;"
```

Set the process environment without editing `.env`:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://<user>:<password>@<host>:5432/twiggy_genie_test_db"
```

Initialize and seed:

```powershell
Set-Location backend
.\venv\Scripts\python.exe create_tables.py
.\venv\Scripts\python.exe seed_data.py
```

The original dataset contains 120 restaurants and 3,000 dishes.
