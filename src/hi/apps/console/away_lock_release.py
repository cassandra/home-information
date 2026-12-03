from typing import Optional

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.common.redis_client import get_safe_cache_client

from .constants import ConsoleConstants


class AwayLockRelease:
    """
    When a PIN entry on any console last released the AWAY locks of all
    consoles. Shared through the cache: if it cannot be read, no release
    is seen and AWAY-locked consoles stay locked.
    """

    def get_release_timestamp( self ) -> Optional[ str ]:
        return get_safe_cache_client().get( ConsoleConstants.AWAY_LOCK_RELEASE_CACHE_KEY )

    def record_release( self ) -> None:
        get_safe_cache_client().set(
            ConsoleConstants.AWAY_LOCK_RELEASE_CACHE_KEY,
            datetimeproxy.now().isoformat(),
        )
        return
