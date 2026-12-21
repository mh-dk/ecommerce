# E-Commerce Backend

A FastAPI e-commerce backend built with SQLAlchemy and PostgreSQL.

## Requirements

- Python 3.14 or later
- [uv](https://docs.astral.sh/uv/)
- PostgreSQL
- Redis, for the cache. Without it the API still runs, reading everything from the database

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
| `REDIS_HOST`, `REDIS_PORT`, `REDIS_DB`, `REDIS_PASSWORD` | Where the cache is kept (default `127.0.0.1`, `6379`, `1`, no password) |
| `REDIS_TIMEOUT` | Seconds to wait for Redis before it is left alone (default `0.5`) |
| `CACHE_ENABLED` | `0` turns the cache off (default: on) |
| `CACHE_TTL` | Seconds a page may be served again at most (default `600`) |
| `CACHE_TTL_SHORT` | Seconds a page that no write can keep current may lag behind: statistics, listings, the vendor page (default `30`) |
| `CACHE_TTL_SEARCH` | Seconds a search keeps listing the same rows in the same order (default `3600`) |

## Caching

Every GET route whose response can be served again is cached in Redis, except the ones that are
money (`/users/me/balance`, `/wallet/*`). A cached response is answered on the event loop: no
worker thread and no database connection is taken for it.

A page is served again only while what it was built from is unchanged. Each write tells the
cache what it touched (`cache.service.invalidate`) and that takes effect when its transaction
commits, so a page never shows a change that was rolled back or is still uncommitted. Pages that
are a user's own (the cart, the orders, the statistics) are kept per user and only looked up for
a request with a valid token.

To see it work, ask for a page twice and read the `X-Cache` header: `miss` the first time, `hit`
after, and `miss` again after a write that touches it. `bypass` means the cache was not asked:
it is off, out of reach, or the page cannot be known to be the caller's own. `GET /debug/cache`
gives the totals: hits, misses, what was kept, and the errors.

What may lag behind the database:

- The statistics, by up to `CACHE_TTL_SHORT`: nothing short of counting again tells when they
  change.
- Which rows a listing has and in what order, and which products a vendor page calls its top
  ones, by up to `CACHE_TTL_SHORT`. The rows themselves are shown as they are now. A product or
  vendor added makes every listing be searched again at once, and so does a rating for the
  listings sorted by rating.
- Everything else, only when the database was changed behind the services. `fake` forgets the
  cache when it seeds; anything else that writes to the database directly should call
  `cache.service.flush()`.

What a listing matches is searched once and kept for `CACHE_TTL_SEARCH`, so that a page of it is
read by its ids instead of being searched again. Among rows that sort equal the oldest come
first, so that every page is in the same order.

When Redis cannot be reached, the API answers from the database and Redis is left alone for five
seconds before it is asked again.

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

With the cache on, how often a run is answered from it depends on how pages are asked for. The
locust file draws ids, search words, pages and sorts at random from pools that keep growing, so
one page is rarely asked for twice and `X-Cache` is mostly `miss` there. That is the load, not
the cache: what its searches match is kept and used again, and `GET /debug/cache` has the totals.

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