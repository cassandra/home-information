"""Running blocking network calls from async code.

Background monitors run on asyncio event loops. A blocking call made
directly in a coroutine freezes its whole loop, and every monitor on it.
``sync_to_async`` avoids that, but by default (``thread_sensitive=True``)
it runs everything on asgiref's single process-wide thread, so one slow
upstream would still delay every other monitor's work queued there,
database work included.

``run_network_io`` runs blocking network calls on a small dedicated pool
instead, so a slow or unreachable upstream only delays its own caller.
Keep using ``sync_to_async`` for ORM work: Django connections are
per-thread, and the single thread keeps database access serialized.

Integration managers call this through ``SingletonManager.run_network_io``,
which initializes the manager on the sync thread first.
"""
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from asgiref.sync import sync_to_async

# Enough for the handful of upstreams polled at once (integrations,
# weather sources). Bounded, so concurrent requests to an
# upstream stay few, and clients kept per thread (ZoneMinder's) are
# created, and log in, only a few times.
NETWORK_IO_MAX_WORKERS = 8
NETWORK_IO_THREAD_NAME_PREFIX = 'hi-network-io'

_network_io_executor = ThreadPoolExecutor(
    max_workers = NETWORK_IO_MAX_WORKERS,
    thread_name_prefix = NETWORK_IO_THREAD_NAME_PREFIX,
)


async def run_network_io( func : Callable[ ..., Any ], *args, **kwargs ) -> Any:
    """Await the blocking ``func( *args, **kwargs )`` on the network I/O
    pool. ``func`` must not access the database (see module docstring)."""
    return await sync_to_async(
        func,
        thread_sensitive = False,
        executor = _network_io_executor,
    )( *args, **kwargs )
