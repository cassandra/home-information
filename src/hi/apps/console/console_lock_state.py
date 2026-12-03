from datetime import datetime
import logging
from typing import Optional

from django.contrib.sessions.backends.base import SessionBase

from .constants import ConsoleConstants
from .enums import ConsoleLockSource

logger = logging.getLogger(__name__)


class ConsoleLockState:
    """
    Lock state of one console, kept in its session: whether it is locked,
    why (its lock source), and the most recent AWAY episode it has seen.
    Each console has its own session, so locking one does not affect
    others.

    An AWAY episode is identified by the timestamp at which AWAY took
    effect. An AWAY lock lasts until a PIN entry on any console records
    an AWAY lock release at or after the episode that locked it.
    """

    def __init__( self, session : SessionBase ) -> None:
        self._session = session
        return

    @property
    def is_locked( self ) -> bool:
        return bool( self._session.get( ConsoleConstants.CONSOLE_LOCKED_SESSION_VAR, False ))

    @property
    def lock_source( self ) -> Optional[ ConsoleLockSource ]:
        if not self.is_locked:
            return None
        return ConsoleLockSource.from_name_safe(
            self._session.get( ConsoleConstants.CONSOLE_LOCK_SOURCE_SESSION_VAR )
        )

    def lock_local( self ) -> None:
        self._lock( lock_source = ConsoleLockSource.LOCAL )
        return

    def unlock( self ) -> None:
        self._session[ConsoleConstants.CONSOLE_LOCKED_SESSION_VAR] = False
        self._session.pop( ConsoleConstants.CONSOLE_LOCK_SOURCE_SESSION_VAR, None )
        self._session.pop( ConsoleConstants.CONSOLE_LOCK_AWAY_EPISODE_SESSION_VAR, None )
        return

    def apply_away_lock( self,
                         away_episode       : Optional[ str ],
                         away_release       : Optional[ str ],
                         is_lock_possible   : bool ) -> None:
        """
        Releases an AWAY lock that a later PIN entry has released, then
        locks for an AWAY episode this console has not yet seen, unless
        it is already locked, locking is not possible (no PIN is set, so
        it could never be unlocked), or the episode was released while
        this console was not looking.
        """
        if (( self.lock_source == ConsoleLockSource.AWAY )
            and self._is_released( self._lock_away_episode, away_release )):
            self.unlock()

        if not away_episode or ( away_episode == self._seen_away_episode ):
            return
        self._session[ConsoleConstants.CONSOLE_AWAY_LOCK_TIMESTAMP_SESSION_VAR] = away_episode

        if self.is_locked or not is_lock_possible:
            return
        if self._is_released( away_episode, away_release ):
            return
        self._lock( lock_source = ConsoleLockSource.AWAY )
        self._session[ConsoleConstants.CONSOLE_LOCK_AWAY_EPISODE_SESSION_VAR] = away_episode
        return

    @property
    def _seen_away_episode( self ) -> Optional[ str ]:
        return self._session.get( ConsoleConstants.CONSOLE_AWAY_LOCK_TIMESTAMP_SESSION_VAR )

    @property
    def _lock_away_episode( self ) -> Optional[ str ]:
        return self._session.get( ConsoleConstants.CONSOLE_LOCK_AWAY_EPISODE_SESSION_VAR )

    def _lock( self, lock_source : ConsoleLockSource ) -> None:
        self._session[ConsoleConstants.CONSOLE_LOCKED_SESSION_VAR] = True
        self._session[ConsoleConstants.CONSOLE_LOCK_SOURCE_SESSION_VAR] = str( lock_source )
        self._session.pop( ConsoleConstants.CONSOLE_LOCK_AWAY_EPISODE_SESSION_VAR, None )
        return

    @classmethod
    def _is_released( cls, away_episode : Optional[ str ], away_release : Optional[ str ] ) -> bool:
        # Anything that cannot be compared counts as not released, so
        # bad or missing data leaves a console locked, never unlocked.
        episode_datetime = cls._to_datetime( away_episode )
        release_datetime = cls._to_datetime( away_release )
        if not episode_datetime or not release_datetime:
            return False
        try:
            return release_datetime >= episode_datetime
        except TypeError:  # One has a timezone, the other does not.
            logger.warning( f'Incomparable AWAY lock timestamps "{away_episode}", "{away_release}"' )
            return False

    @classmethod
    def _to_datetime( cls, timestamp : Optional[ str ] ) -> Optional[ datetime ]:
        if not timestamp:
            return None
        try:
            return datetime.fromisoformat( timestamp )
        except ValueError:
            logger.warning( f'Unparseable AWAY lock timestamp "{timestamp}"' )
            return None
