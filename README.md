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
   Copy-Item example.env .env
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

`locustfile.py` describes the load, and `fake` gets a database ready for it: users, the vendors
some of them run, what those sell, ratings, and orders going back a year.

```powershell
uv run --group load-test fake 100000
```

`fake` asks for the number of samples when it is left out, and whether to wipe the database
first (a bare enter keeps what is there). It signs the accounts of the load test up when they
are missing, and writes a sample of the new ids to `.env` for the locust file to start from.
Every generated account has the password `LOCUST_LOGIN_PASSWORD`, or `fake-password` when that
is not set.

Run the Locust web UI:

```powershell
uv run --group load-test locust -f locustfile.py --host http://127.0.0.1:8000
```

Or run headless:

```powershell
uv run --group load-test locust -f locustfile.py --host http://127.0.0.1:8000 --headless --users 20 --spawn-rate 2 --run-time 5m
```

Who is on the site:

- **Visitors** (weight 3) have no account and read the public pages.
- **Buyers** (weight 2) each sign an account of their own up and shop with it: browse, cart,
  checkout, orders, wallet, and now and then a shop of their own.
- **Vendors** (always two) have the vendor account and work the queues of its shops, confirming
  or turning slices down. They are only spawned when `LOCUST_VENDOR_PHONE` and
  `LOCUST_VENDOR_PASSWORD` are set; `fake` then gives that account three shops.
- **Admin** (always one) reads the statistics of the whole platform.

What is bound to happen while doing business — a product sold out, an order that is already
gone, a slice a colleague got to first — is counted as a success, so the failure count stays a
signal about the server. `POST /products/` is left out: it cannot insert a row while it never
sets `images_folder`.

The locust file reads `.env`. Its variables:

| Variable | Description |
| --- | --- |
| `LOCUST_HOST` | Base URL of the API (default `http://127.0.0.1:8000`) |
| `LOCUST_REQUEST_TIMEOUT` | Timeout of a request, in seconds (default `10`) |
| `LOCUST_SEED_CREDIT` | Credit a buyer is given on start and deposits now and then. The prices `fake` gives run into the hundred billions (default `10000000000000`; `0` leaves the wallet alone) |
| `LOCUST_TEST_PASSWORD` | Password of the accounts the load test signs up (default `Locust-Load-Test-Password!`) |
| `LOCUST_LOGIN_PHONE`, `LOCUST_LOGIN_PASSWORD` | With both set, the one account every buyer is, sharing its cart and wallet. Without them every buyer signs an account of its own up, the same one on every run |
| `LOCUST_VENDOR_PHONE`, `LOCUST_VENDOR_PASSWORD` | The vendor owner the vendors work for |
| `LOCUST_USER_IDS`, `LOCUST_VENDOR_IDS`, `LOCUST_PRODUCT_IDS` | Comma separated ids of users, vendors and products for the public pages, which `fake` writes. Whatever a listing tells is added to them while the run goes on |