"""
Telethon event handlers.

Only incoming private messages that originate from real humans are forwarded
to the QueueManager.  The following are silently ignored:

* Outgoing messages (sent by the account owner).
* Service / action messages (photo changes, title edits, join/leave events,
  and any other MessageAction sub-types).
* Messages without text (stickers, photos, etc. with no caption).
* Messages from bots.
* Messages from channels (no sender_id).
"""

import logging
from typing import TYPE_CHECKING

from telethon import TelegramClient, events

if TYPE_CHECKING:
    from bot.queue_manager import QueueManager
    from bot.sheets import SheetsManager

logger = logging.getLogger(__name__)


def register_handlers(
    client: "TelegramClient",
    queue_manager: "QueueManager",
    sheets: "SheetsManager",
    bot_link: str,
) -> None:
    """Attach all event handlers to *client*."""

    @client.on(events.NewMessage(incoming=True))
    async def _on_message(event: events.NewMessage.Event) -> None:
        # Private chats only
        if not event.is_private:
            return

        msg = event.message

        # Ignore own messages
        if msg.out:
            return

        # Ignore service events (photo changes, name changes, join/leave, …)
        if msg.action is not None:
            return

        # Must carry actual text
        if not msg.message:
            return

        # Resolve sender; skip if unavailable (e.g. anonymous channel posts)
        sender = await event.get_sender()
        if sender is None:
            return

        # Ignore bots
        if getattr(sender, "bot", False):
            return

        user_id: int = event.sender_id
        logger.info(
            "Incoming message from user %d: %r…",
            user_id,
            msg.message[:60],
        )

        queue_manager.notify(user_id, client, sheets, bot_link)
