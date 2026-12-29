# SQLite data

The base schema is `data/schema/schema.sql`. The application applies subsequent migrations from `data/schema/migrations/` and records their versions in `schema_migrations`.

New workspaces store data in `data/sqlite.db`. An existing `data/resumx.sqlite3` remains the active database when `data/sqlite.db` is absent. Run `uv run --locked python -m rsmx init` to initialize or upgrade the active database.

Open `docs/diagrams/rsmx-er.html` from the workspace to explore the schema. Run `uv run --locked python scripts/generate_er_diagrams.py` to regenerate the diagrams from the active database. The generator reads schema metadata and the pinned embedding profile.
