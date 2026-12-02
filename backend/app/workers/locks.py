"""Single-run guard for background tasks (Phase 8: prevent duplicate task execution).

A Redis lock per task name makes a second copy of a task skip while the first is running
(scheduled run + manual trigger, redelivery after a crash, or a second beat by mistake).

- Acquire: SET key token NX EX ttl (atomic; only one caller succeeds).
- Release: delete the key only if it still holds *our* token (Lua, atomic), so a run whose
  lock already expired never deletes a lock taken by a newer run.
- The TTL is the task's hard time limit: a crashed worker cannot block the task forever.
"""

import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import redis

from app.core.redis import get_redis

logger = logging.getLogger(__name__)

LOCK_PREFIX = "smartstock:lock:"

# Delete the key only if it holds our token.
_RELEASE = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('del', KEYS[1])
end
return 0
"""


@contextmanager
def single_run(name: str, ttl_seconds: int, client: redis.Redis | None = None) -> Iterator[bool]:
    """Yields True if this caller holds the lock (run the work), False if another run does."""
    client = client or get_redis()
    key, token = LOCK_PREFIX + name, uuid.uuid4().hex
    acquired = bool(client.set(key, token, nx=True, ex=ttl_seconds))
    if not acquired:
        logger.info("task %s skipped: another run is in progress", name)
    try:
        yield acquired
    finally:
        if acquired and not client.eval(_RELEASE, 1, key, token):
            # Our lock expired while running (the task took longer than its TTL).
            logger.warning("task %s finished after its lock expired", name)
