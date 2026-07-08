"""
Telethon client factory.
"""

from telethon import TelegramClient


def create_client(session_name: str, api_id: int, api_hash: str) -> TelegramClient:
    """Create and return a :class:`TelegramClient` for a personal account."""
    return TelegramClient(session_name, api_id, api_hash)
