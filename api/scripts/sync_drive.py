"""Read the Google Drive folder once, now. The live service does the same every hour.

    uv run --env-file ../.env python scripts/sync_drive.py

Works on the database in DATABASE_URL. After a change it asks the demo's suggested questions again,
which takes up to 8 free AI requests.
"""

import json
import os
import sys

from bot import demo, drive, library, saved
from bot.chat import Bot
from bot.db import Database, open_pool
from bot.refresh import refresh
from bot.vectors import make_embedder


def main() -> None:
    folder = drive.connect()
    if not folder:
        sys.exit("Set GOOGLE_DRIVE_KEY and GOOGLE_DRIVE_FOLDER in .env first: docs/google-drive.md")
    db = Database(open_pool(os.environ["DATABASE_URL"]))
    try:
        db.migrate()
        embedder = make_embedder()
        library.seed(db, embedder)
        out = drive.sync(db, embedder, folder)
        print(json.dumps(out, indent=1, ensure_ascii=False))
        if out["state"] == "failed":
            sys.exit("The folder couldn't be read, so nothing was changed.")
        bot = Bot(db, embedder, demo.PROMPT, demo.MODELS, min_score=demo.MIN_SCORE,
                  prepared=demo.SUGGESTIONS, saved=saved.Store(saved.load(), db))
        print("Suggested questions:", refresh(bot))
    finally:
        db.pool.close()


if __name__ == "__main__":
    main()
