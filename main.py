"""
Telegram personal-account auto-responder.

Entry point — wires all components together and runs the Telethon event loop.

Required environment variables (see .env.example):
    API_ID, API_HASH, SESSION_NAME
    GOOGLE_SHEETS_ID, GOOGLE_CREDENTIALS_FILE, SHEET_NAME, SHEET_REFRESH_INTERVAL
    BOT_LINK
"""

import asyncio
import logging
import os
import sys

from dotenv import load_dotenv

load_dotenv()

from bot.client import create_client
from bot.handlers import register_handlers
from bot.queue_manager import QueueManager
from bot.sheets import SheetsManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _require(name: str) -> str:
    """Return the value of environment variable *name* or exit with an error."""
    value = os.getenv(name, "").strip()
    if not value:
        logger.error("Missing required environment variable: %s", name)
        sys.exit(1)
    return value


async def main() -> None:
    # ── Configuration ──────────────────────────────────────────────────────
    api_id = int(_require("API_ID"))
    api_hash = _require("API_HASH")
    session_name = _require("SESSION_NAME")
    sheets_id = _require("GOOGLE_SHEETS_ID")
    credentials_file = os.getenv("GOOGLE_CREDENTIALS_FILE", "credentials.json")
    sheet_name = os.getenv("SHEET_NAME", "Sheet1")
    refresh_interval = int(os.getenv("SHEET_REFRESH_INTERVAL", "60"))
    bot_link = _require("BOT_LINK")

    # ── Google Sheets ───────────────────────────────────────────────────────
    sheets = SheetsManager(
        credentials_file=credentials_file,
        spreadsheet_id=sheets_id,
        sheet_name=sheet_name,
        refresh_interval=refresh_interval,
    )

    if not sheets.load():
        logger.warning(
            "Initial load from Google Sheets failed.  "
            "Replies will begin once the sheet becomes available."
        )

    sheets.start_refresh_loop()

    # ── Message queue manager ───────────────────────────────────────────────
    queue = QueueManager()

    # ── Telethon client ─────────────────────────────────────────────────────
    client = create_client(session_name, api_id, api_hash)
    register_handlers(client, queue, sheets, bot_link)

    logger.info("Starting Telegram client (session: %s)…", session_name)

    # client.start() performs interactive auth on the first run, then reuses
    # the saved session on subsequent runs.
    await client.start()

    me = await client.get_me()
    logger.info("Logged in as: %s (id=%s)", getattr(me, "username", None) or me.first_name, me.id)
    logger.info("Auto-responder is active.  Press Ctrl+C to stop.")

    try:
        await client.run_until_disconnected()
    finally:
        sheets.stop()
        logger.info("Shutting down.")


if __name__ == "__main__":
    asyncio.run(main())
