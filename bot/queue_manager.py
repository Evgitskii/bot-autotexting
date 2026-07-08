"""
Per-user message queue and typing-simulation manager.

Design
------
Each user gets at most one active asyncio Task at a time.  When a new
message arrives while a task is already running, a "pending" flag is set.
After the current reply is sent the task checks the flag: if it is set,
another reply is sent (for the entire batch of queued messages) and the flag
is cleared.  This guarantees:

* Exactly one reply per burst (no matter how many messages arrive during
  typing simulation).
* No race conditions — asyncio is single-threaded; the only concurrent
  operation is Telethon I/O which is awaited, so checks/updates of the
  per-user dicts are always atomic from Python's perspective.
* Works correctly for any number of simultaneous conversations.
"""

import asyncio
import logging
import random
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from telethon import TelegramClient

    from bot.sheets import SheetsManager

logger = logging.getLogger(__name__)

# Typing speed range (characters per minute)
_SPEED_MIN_CPM: int = 250
_SPEED_MAX_CPM: int = 350
# Random variation applied to the base speed (±20 %)
_SPEED_VARIATION_PERCENT: float = 0.20
# Clamping bounds for the final typing duration
_MIN_TYPING_SECS: float = 2.0
_MAX_TYPING_SECS: float = 20.0


def _typing_duration(text: str) -> float:
    """Return a realistic typing duration (seconds) for *text*."""
    base_cpm = random.uniform(_SPEED_MIN_CPM, _SPEED_MAX_CPM)
    variation = random.uniform(1.0 - _SPEED_VARIATION_PERCENT, 1.0 + _SPEED_VARIATION_PERCENT)
    chars_per_second = base_cpm * variation / 60.0
    raw = len(text) / chars_per_second
    return max(_MIN_TYPING_SECS, min(_MAX_TYPING_SECS, raw))


class QueueManager:
    """
    Manages per-user reply tasks so that bursts of messages result in a
    single reply rather than one reply per message.
    """

    def __init__(self) -> None:
        # user_id → currently running asyncio Task
        self._tasks: dict[int, asyncio.Task] = {}
        # user_id → True when messages arrived while the task was busy
        self._pending: dict[int, bool] = {}

    def notify(
        self,
        user_id: int,
        client: "TelegramClient",
        sheets: "SheetsManager",
        bot_link: str,
    ) -> None:
        """
        Called each time a qualifying message arrives from *user_id*.

        If a task is already running for this user the pending flag is raised
        so the task will send one extra reply at the end.  Otherwise a fresh
        task is started.
        """
        task = self._tasks.get(user_id)
        if task is not None and not task.done():
            self._pending[user_id] = True
            logger.debug("User %d: message queued (task already running).", user_id)
            return

        self._pending[user_id] = False
        new_task = asyncio.create_task(
            self._run(user_id, client, sheets, bot_link),
            name=f"reply-{user_id}",
        )
        self._tasks[user_id] = new_task
        logger.debug("User %d: started new reply task.", user_id)

    # ------------------------------------------------------------------
    # Internal task body
    # ------------------------------------------------------------------

    async def _run(
        self,
        user_id: int,
        client: "TelegramClient",
        sheets: "SheetsManager",
        bot_link: str,
    ) -> None:
        """
        Send reply(ies) with typing simulation.

        Loops as long as new messages keep arriving while we are "typing".
        Exits — and cleans up — once the pending flag is clear after a send.
        """
        try:
            while True:
                # Reset pending flag *before* starting to type so that any
                # messages that arrive during the await are captured.
                self._pending[user_id] = False

                response = sheets.get_random_response()
                if response is None:
                    logger.warning(
                        "User %d: no responses available; skipping reply.", user_id
                    )
                    break

                full_text = f"{response}\n\n{bot_link}"
                duration = _typing_duration(full_text)

                logger.debug(
                    "User %d: simulating typing for %.1fs.", user_id, duration
                )

                async with client.action(user_id, "typing"):
                    await asyncio.sleep(duration)

                await client.send_message(user_id, full_text)
                logger.info("User %d: reply sent.", user_id)

                # If more messages arrived while we were typing, send one
                # more reply for the whole batch; otherwise we are done.
                if not self._pending.get(user_id, False):
                    break

        except Exception:
            logger.exception("User %d: unhandled error in reply task.", user_id)
        finally:
            self._tasks.pop(user_id, None)
            self._pending.pop(user_id, None)
