"""Connect the bot to Telegram.

    uv run python scripts/telegram.py poll                 answer from this machine, for testing
    uv run python scripts/telegram.py webhook https://...  send updates to the live service
    uv run python scripts/telegram.py info                 what is connected now

While `poll` runs, anyone who finds the bot can use it and spend the AI quota.
"""

import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

from bot import demo, library
from bot.app import make_embedder, make_telegram
from bot.chat import Bot
from bot.db import Database, open_pool
from bot.telegram import Api, TelegramError

KINDS = ["message", "callback_query"]


def poll() -> None:
    db, embedder = Database(open_pool(os.environ["DATABASE_URL"])), make_embedder()
    db.migrate()
    library.seed(db, embedder)
    tg = make_telegram(Bot(db, embedder, demo.PROMPT, demo.MODELS, min_score=demo.MIN_SCORE))
    if tg.api.call("getWebhookInfo")["url"]:
        sys.exit("The live service is connected to this bot, so this machine can't be too.")
    print(f"Answering as @{tg.api.call('getMe')['username']}. Stop with Ctrl+C.", flush=True)
    offset = 0
    while True:
        try:
            for u in tg.api.call("getUpdates", timeout=40, offset=offset, limit=20,
                                 allowed_updates=KINDS):
                tg.handle(u)
                offset = u["update_id"] + 1
            time.sleep(1)
        except Exception as e:  # the same update comes back; handle() gives up after 5 tries
            print(f"trying again in 5 s: {e}", flush=True)
            time.sleep(5)


def main() -> None:
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    if not os.environ.get("TELEGRAM_BOT_TOKEN"):
        sys.exit("Put TELEGRAM_BOT_TOKEN in .env first.")
    api, what = Api(os.environ["TELEGRAM_BOT_TOKEN"].strip()), (sys.argv[1:] or [""])[0]
    if what == "poll":
        poll()
    elif what == "webhook" and len(sys.argv) == 3 and sys.argv[2].startswith("https://"):
        secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
        if len(secret) < 32:
            sys.exit("Put a random TELEGRAM_WEBHOOK_SECRET of 32 or more letters and digits in "
                     ".env and in the live service first.")
        api.call("setWebhook", url=sys.argv[2].rstrip("/") + "/telegram", secret_token=secret,
                 allowed_updates=KINDS, max_connections=5)
        print("Connected.")
    elif what == "info":
        i = api.call("getWebhookInfo")
        print({k: i.get(k) for k in ("url", "pending_update_count", "last_error_message")})
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    try:
        main()
    except TelegramError as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        print("Stopped.")
