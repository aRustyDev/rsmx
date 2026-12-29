# SQLite data

New workspaces use `sqlite.db`. Existing workspaces continue to use `resumx.sqlite3` when `sqlite.db` is absent. Initialize or upgrade the active database with `uv run --locked python -m rsmx init` from the workspace root.

The versioned [base schema](schema/schema.sql) and [migrations](schema/migrations/) live here. The database, SQLite sidecars, and backups are excluded from Git.
