from typing import Optional

from .constants import ConsoleConstants


class ConsoleLockState:
    """
    Lock state of one console, kept in its session: whether it is locked
    and the most recent AWAY auto-lock episode it has seen. Each console
    has its own session, so locking one does not affect others.
    """

    def __init__( self, session ):
        self._session = session
        return

    @property
    def is_locked( self ) -> bool:
        return self._session.get( ConsoleConstants.CONSOLE_LOCKED_SESSION_VAR, False )

    def lock( self ):
        self._session[ConsoleConstants.CONSOLE_LOCKED_SESSION_VAR] = True
        return

    def unlock( self ):
        self._session[ConsoleConstants.CONSOLE_LOCKED_SESSION_VAR] = False
        return

    @property
    def seen_away_episode( self ) -> Optional[ str ]:
        return self._session.get( ConsoleConstants.CONSOLE_AWAY_LOCK_TIMESTAMP_SESSION_VAR )

    def set_seen_away_episode( self, away_episode : str ):
        self._session[ConsoleConstants.CONSOLE_AWAY_LOCK_TIMESTAMP_SESSION_VAR] = away_episode
        return
