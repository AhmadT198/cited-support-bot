"""Prepare the live database: the bot's own login, its tables and the shop's documents.

    uv run python scripts/live_db.py ADMIN.env      a file with the administrator's DATABASE_URL

Safe to run again, and needed after a change to sql/schema.sql or the shop's documents. The bot's
login goes into ../.env.live, never on the screen. It can only use the `cited` schema, because
the database is shared with other projects. No AI model is used: the vectors are saved ones.
"""

import secrets
import sys
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from dotenv import dotenv_values, set_key
from psycopg import sql

from bot import library
from bot.db import Database, open_pool
from bot.vectors import make_embedder

LOGIN = "cited_bot"
LIVE = Path(__file__).resolve().parents[2] / ".env.live"


def bot_url(admin: str, password: str) -> str:
    """Supabase names a login "name.project" and shares connections on port 6543."""
    u = urlsplit(admin)
    project = u.username.partition(".")[2]
    return (f"postgresql://{LOGIN}{'.' + project if project else ''}:{password}@{u.hostname}:6543"
            f"{u.path}?sslmode=require")


def main() -> None:
    admin = dotenv_values(sys.argv[1])["DATABASE_URL"]
    LIVE.touch(mode=0o600)
    url = dotenv_values(LIVE).get("DATABASE_URL")
    who = sql.Identifier(LOGIN)
    with psycopg.connect(admin, autocommit=True, prepare_threshold=None) as c:
        exists = c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (LOGIN,)).fetchone()
        if not url or not exists:
            password = secrets.token_hex(24)
            c.execute(sql.SQL("{} ROLE {} LOGIN CONNECTION LIMIT 15 PASSWORD {}").format(
                sql.SQL("ALTER" if exists else "CREATE"), who, sql.Literal(password)))
            url = bot_url(admin, password)
            set_key(LIVE, "DATABASE_URL", url, quote_mode="never")
        c.execute("CREATE EXTENSION IF NOT EXISTS vector SCHEMA extensions")
        c.execute(sql.SQL("GRANT USAGE ON SCHEMA extensions TO {}").format(who))
        c.execute(sql.SQL("ALTER ROLE {} SET search_path = cited, extensions").format(who))
        database = sql.Identifier(c.info.dbname)
        # Only while the tables are made: CREATE SCHEMA asks for it even if the schema exists
        c.execute(sql.SQL("GRANT CREATE ON DATABASE {} TO {}").format(database, who))
        try:
            pool = open_pool(url, 1)
            db = Database(pool)
            db.migrate()
            library.seed(db, make_embedder())
            print({t: db.one(f"SELECT count(*) AS n FROM cited.{t}")["n"]
                   for t in ("documents", "passages", "orders")})
            pool.close()
        finally:
            c.execute(sql.SQL("REVOKE CREATE ON DATABASE {} FROM {}").format(database, who))


if __name__ == "__main__":
    main()
