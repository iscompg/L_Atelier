# L'Atelier Arora | Phase 1A

A FastAPI restaurant operations backend using PostgreSQL, SQLAlchemy and Psycopg 3. Python 3.11+ is recommended.

## Run locally

Activate the project's virtual environment. The project-root, git-ignored `.env` supplies `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` and `DB_PASSWORD`. Existing environment variables take precedence. Use an existing PostgreSQL database with a writable schema.

```sh
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m app.ingest both
python -m uvicorn app.main:app --reload
```

The initial migration creates tables and seeds the fictional restaurant once. Apply migrations before starting the API. Run `python -m pytest -q` with a role that can create schemas. Each test owns and removes a uniquely named schema in the configured database.

## Source data and reconciliation

Both files under `data/raw/` are comma-delimited. Each loader writes one transaction and compares every stored row with its source, including the ingredient links. Run `python -m app.ingest sales` or `python -m app.ingest recipes` independently. Repeating either command verifies existing rows. Conflicting values or extra rows fail reconciliation and roll back that dataset's transaction.

| Source | Grain and baseline | Cleaning and interpretation |
| --- | --- | --- |
| Balaji Fast Food Sales.txt | 1,000 distinct order IDs, seven items in two categories. Recorded sales total INR 275,230. | Both slash and hyphen dates are interpreted month-first. Each amount equals quantity times unit price. All 107 blank payment methods become SQL NULL. Receiver and time-of-sale labels retain their source meanings. |
| indian_food.csv | 255 distinct dish names, 423 distinct ingredient labels and 1,136 ordered ingredient entries. | Trim whitespace and preserve spelling and case. Missing prep time (30), cook time (28), flavor (29), state (24) and region (14) become SQL NULL. Region includes one blank and 13 sentinel values. |

Balaji sales reference their own item catalog. Recipes have a separate dish table, ingredient dictionary and ordered junction table. The API continues to report the synthetic restaurant's orders, menu, staff and inventory independently of both imports.

## API

Open http://127.0.0.1:8000/docs. Read endpoints include `/health`, `/menu`, `/staff`, `/inventory`, `/inventory/alerts`, `/orders` and `/analytics/summary`. The seeded summary has four orders, two completed, 104,000 paise of completed-order revenue, two low-stock items and four available staff.

Post `{"items":[{"menu_id":1,"quantity":2}]}` to `/orders` for a pending order worth 48,000 paise. Patch `/orders/{order_id}/status` with `{"status":"preparing"}` and then `{"status":"completed"}` to include it in completed revenue. Inventory is an independent snapshot. Keep the unauthenticated write API local.
