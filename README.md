# E-Commerce Backend

A FastAPI e-commerce backend built with SQLAlchemy and PostgreSQL.

## Requirements

- Python 3.14 or later
- [uv](https://docs.astral.sh/uv/)
- PostgreSQL

## Setup

1. Install dependencies:

   ```powershell
   uv sync
   ```

2. Create the environment file:

   ```powershell
   Copy-Item env.example .env
   ```

   Update `SQLALCHEMY_URL` and `JWT_SECRET` in `.env`. For example:

   ```dotenv
   SQLALCHEMY_URL=postgresql+psycopg2://postgres:password@localhost:5432/ecommerce
   JWT_SECRET=replace-with-a-long-random-secret
   ```

   Generate a suitable JWT secret with:

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

3. Create the PostgreSQL database referenced by `SQLALCHEMY_URL`, then apply the
   migrations:

   ```powershell
   uv run alembic upgrade head
   ```

   The application does not create or alter tables at startup. Schema changes
   are managed by Alembic.

## Run

Development server with reload:

```powershell
uv run fastapi dev
```

Production server:

```powershell
uv run fastapi run
```

The API documentation is available at:

- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

The FastAPI entry point is `ecommerce:app`.

## Lint and type checking

Ruff lints the code and mypy type checks it. Both tools are in the `lint`
dependency group, so they are run with `--group lint`:

```powershell
uv run --group lint ruff check .
uv run --group lint mypy
```

## Database migrations

Alembic reads `SQLALCHEMY_URL` from `.env` and uses the SQLAlchemy metadata
from the application's ORM models.

Apply all pending migrations:

```powershell
uv run alembic upgrade head
```

After changing an ORM model, create a migration:

```powershell
uv run alembic revision --autogenerate -m "describe the schema change"
```

Review the generated file under `migrations/versions` before applying it:

```powershell
uv run alembic upgrade head
```

Useful commands:

```powershell
uv run alembic current        # Current database revision
uv run alembic history        # Migration history
uv run alembic downgrade -1   # Undo the latest migration
uv run alembic upgrade +1     # Apply the next migration
```

## Environment Variables

| Variable | Description |
| --- | --- |
| `SQLALCHEMY_URL` | PostgreSQL SQLAlchemy connection URL |
| `JWT_SECRET` | Secret key used to sign and verify HS256 bearer tokens |

## API Routes

| Area | Base path |
| --- | --- |
| Authentication | `/auth` |
| Users | `/users` |
| Vendors | `/vendors` |
| Products | `/products` |
| Statistics | `/stats` |

Protected routes require an `Authorization: Bearer <token>` header.

> **Swagger limitation:** Swagger UI currently ignores `Authorization` headers for protected routes. Use a different API client, such as Postman or Insomnia, and set the `Authorization: Bearer <token>` header manually.

## Load testing

The included `locustfile.py` has read-only anonymous scenarios and authenticated account scenarios.

Run the Locust web UI:

```powershell
uvx --with python-dotenv locust
```

Or run headless:

```powershell
uvx --with python-dotenv locust --headless --users 20 --spawn-rate 2 -H http://127.0.0.1:8000 --run-time 5m
```

Set known database IDs to exercise positive resource routes:

```powershell
$env:LOCUST_USER_IDS="1,2"
$env:LOCUST_VENDOR_IDS="9,15"
$env:LOCUST_PRODUCT_IDS="1,2"
```

By default, authenticated users create unique test accounts at startup. To reuse an existing account instead:

```powershell
$env:LOCUST_LOGIN_PHONE="09123456789"
$env:LOCUST_LOGIN_PASSWORD="test-password"
```