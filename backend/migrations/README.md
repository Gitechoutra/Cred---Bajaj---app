# Database migrations — read before touching this folder

The schema is managed by **Alembic**, but always through `manage.py`, which reads the database URL from
`backend/.env` (`alembic.ini` intentionally has no `sqlalchemy.url`).

| You want to… | Run |
| --- | --- |
| Set up or update your database (first clone, **after every `git pull`**) | `python manage.py db upgrade` — or just restart the API: in development it applies pending migrations itself (`AUTO_MIGRATE`) |
| See where your database is | `python manage.py db current` |
| Check everything | `python manage.py doctor` |
| You changed a model and need a migration | `python manage.py db migrate -m "short description"`, review the new file, commit it |
| `doctor` says "several heads" (two people added migrations in parallel) | `python manage.py db merge-heads`, then commit the new merge file |

## Never do this

* **`alembic init`** — it replaces `migrations/env.py` with Alembic's default template, which expects
  `sqlalchemy.url` in `alembic.ini` and fails with `KeyError: 'url'`.
* **Create an "initial migration"** (`alembic revision --autogenerate -m "initial migration"`). The migrations
  already exist; a fresh, empty database is built by `python manage.py db upgrade`.
* Edit, rename or delete files in `migrations/versions/` that are already on `main`.

## Recovering

* **`KeyError: 'url'`** or a broken `env.py`: restore the folder from git and remove files you created —
  `git checkout -- backend/migrations` then `git clean -n backend/migrations` (check the list) and
  `git clean -f backend/migrations`. Then `python manage.py db upgrade`.
* **"Unknown column …" / "Table … doesn't exist" after a pull**: the database is behind the code —
  `python manage.py db upgrade` (or restart the API in development).
* **"tables exist but no migration record"**: the tables were created outside Alembic. If they were created
  by this code at its latest version run `python manage.py db stamp-head`; otherwise use a new, empty database.
