"""
Google Sheets integration.

Loads auto-reply responses from a spreadsheet with columns:
    id | message | enabled

Only rows where `enabled` is TRUE are used.
A background thread refreshes the list every SHEET_REFRESH_INTERVAL seconds.
If the sheet is temporarily unavailable the last successfully loaded list
is kept and retried on the next interval.
"""

import logging
import random
import threading
from typing import Optional

import gspread
from google.oauth2.service_account import Credentials

logger = logging.getLogger(__name__)

_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
]


class SheetsManager:
    """Thread-safe manager for reading auto-reply responses from Google Sheets."""

    def __init__(
        self,
        credentials_file: str,
        spreadsheet_id: str,
        sheet_name: str,
        refresh_interval: int = 60,
    ) -> None:
        self._credentials_file = credentials_file
        self._spreadsheet_id = spreadsheet_id
        self._sheet_name = sheet_name
        self._refresh_interval = refresh_interval

        self._responses: list[str] = []
        self._lock = threading.Lock()
        self._stop_event = threading.Event()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load(self) -> bool:
        """
        Fetch enabled responses from the spreadsheet.

        Returns True on success, False if an error occurred (the cached list
        is left unchanged so replies can continue with stale data).
        """
        try:
            creds = Credentials.from_service_account_file(
                self._credentials_file, scopes=_SCOPES
            )
            gc = gspread.authorize(creds)
            worksheet = gc.open_by_key(self._spreadsheet_id).worksheet(
                self._sheet_name
            )
            records = worksheet.get_all_records()

            responses = [
                str(row["message"])
                for row in records
                if str(row.get("enabled", "")).strip().upper() == "TRUE"
                and row.get("message")
            ]

            with self._lock:
                self._responses = responses

            logger.info(
                "Google Sheets: loaded %d enabled response(s).", len(responses)
            )
            return True
        except Exception:
            logger.warning(
                "Google Sheets: failed to load responses — using cached list.",
                exc_info=True,
            )
            return False

    def get_random_response(self) -> Optional[str]:
        """Return a randomly chosen enabled response, or None if the list is empty."""
        with self._lock:
            if not self._responses:
                return None
            return random.choice(self._responses)

    def start_refresh_loop(self) -> None:
        """Start a daemon thread that reloads the spreadsheet periodically."""
        thread = threading.Thread(
            target=self._refresh_loop,
            name="sheets-refresh",
            daemon=True,
        )
        thread.start()
        logger.info(
            "Google Sheets: refresh loop started (interval=%ds).",
            self._refresh_interval,
        )

    def stop(self) -> None:
        """Signal the background refresh thread to stop."""
        self._stop_event.set()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _refresh_loop(self) -> None:
        while not self._stop_event.wait(self._refresh_interval):
            self.load()
