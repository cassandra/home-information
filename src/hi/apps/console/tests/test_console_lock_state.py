import logging

from django.test import SimpleTestCase

from hi.apps.console.console_lock_state import ConsoleLockState
from hi.apps.console.constants import ConsoleConstants
from hi.apps.console.enums import ConsoleLockSource

logging.disable( logging.CRITICAL )

EPISODE_1 = '2026-12-02 10:00:00.000000+00:00'
RELEASE_AFTER_1 = '2026-12-02T11:00:00+00:00'
EPISODE_2 = '2026-12-02 12:00:00.000000+00:00'


class TestConsoleLockState( SimpleTestCase ):

    def setUp( self ):
        self.session = {}
        return

    def lock_state( self ):
        # A fresh instance each time: all state must live in the session.
        return ConsoleLockState( self.session )

    def apply( self, away_episode = None, away_release = None, is_lock_possible = True ):
        self.lock_state().apply_away_lock(
            away_episode = away_episode,
            away_release = away_release,
            is_lock_possible = is_lock_possible,
        )
        return

    def test_new_session_is_unlocked( self ):
        self.assertFalse( self.lock_state().is_locked )
        self.assertIsNone( self.lock_state().lock_source )
        return

    def test_local_lock_and_unlock( self ):
        self.lock_state().lock_local()
        self.assertEqual( self.lock_state().lock_source, ConsoleLockSource.LOCAL )

        self.lock_state().unlock()
        self.assertFalse( self.lock_state().is_locked )
        self.assertIsNone( self.lock_state().lock_source )
        return

    def test_legacy_lock_without_source_is_local( self ):
        self.session[ConsoleConstants.CONSOLE_LOCKED_SESSION_VAR] = True
        self.assertEqual( self.lock_state().lock_source, ConsoleLockSource.LOCAL )

        self.apply( away_episode = EPISODE_1, away_release = RELEASE_AFTER_1 )
        self.assertTrue( self.lock_state().is_locked, 'Release must not unlock a legacy lock' )
        return

    def test_new_away_episode_locks( self ):
        self.apply( away_episode = EPISODE_1 )
        self.assertEqual( self.lock_state().lock_source, ConsoleLockSource.AWAY )
        return

    def test_seen_away_episode_does_not_relock_after_unlock( self ):
        self.apply( away_episode = EPISODE_1 )
        self.lock_state().unlock()
        self.apply( away_episode = EPISODE_1 )
        self.assertFalse( self.lock_state().is_locked )
        return

    def test_away_episode_not_locked_without_pin( self ):
        self.apply( away_episode = EPISODE_1, is_lock_possible = False )
        self.assertFalse( self.lock_state().is_locked )
        return

    def test_release_unlocks_away_lock( self ):
        self.apply( away_episode = EPISODE_1 )
        self.apply( away_episode = EPISODE_1, away_release = RELEASE_AFTER_1 )
        self.assertFalse( self.lock_state().is_locked )
        return

    def test_release_does_not_unlock_local_lock( self ):
        self.lock_state().lock_local()
        self.apply( away_episode = EPISODE_1, away_release = RELEASE_AFTER_1 )
        self.assertEqual( self.lock_state().lock_source, ConsoleLockSource.LOCAL )
        return

    def test_local_lock_is_kept_when_away_episode_starts( self ):
        self.lock_state().lock_local()
        self.apply( away_episode = EPISODE_1 )
        self.assertEqual( self.lock_state().lock_source, ConsoleLockSource.LOCAL )
        return

    def test_leaving_away_does_not_unlock( self ):
        self.apply( away_episode = EPISODE_1 )
        self.apply( away_episode = None )
        self.assertEqual( self.lock_state().lock_source, ConsoleLockSource.AWAY )
        return

    def test_release_before_episode_does_not_unlock( self ):
        self.apply( away_episode = EPISODE_2 )
        self.apply( away_episode = EPISODE_2, away_release = RELEASE_AFTER_1 )
        self.assertTrue( self.lock_state().is_locked )
        return

    def test_episode_released_while_not_seen_does_not_lock( self ):
        self.apply( away_episode = EPISODE_1, away_release = RELEASE_AFTER_1 )
        self.assertFalse( self.lock_state().is_locked )
        return

    def test_later_episode_locks_after_release( self ):
        self.apply( away_episode = EPISODE_1 )
        self.apply( away_episode = EPISODE_1, away_release = RELEASE_AFTER_1 )
        self.apply( away_episode = EPISODE_2, away_release = RELEASE_AFTER_1 )
        self.assertEqual( self.lock_state().lock_source, ConsoleLockSource.AWAY )
        return

    def test_missed_release_and_later_episode_relocks( self ):
        """ Asleep through a release and the next AWAY: released, then locked again. """
        self.apply( away_episode = EPISODE_1 )
        self.apply( away_episode = EPISODE_2, away_release = RELEASE_AFTER_1 )
        self.assertEqual( self.lock_state().lock_source, ConsoleLockSource.AWAY )

        self.apply( away_episode = EPISODE_2, away_release = '2026-12-02T13:00:00+00:00' )
        self.assertFalse( self.lock_state().is_locked )
        return

    def test_unreadable_release_does_not_unlock( self ):
        self.apply( away_episode = EPISODE_1 )
        for away_release in ( None, 'not-a-timestamp', '2026-12-02T11:00:00' ):
            self.apply( away_episode = EPISODE_1, away_release = away_release )
            self.assertTrue( self.lock_state().is_locked, f'release={away_release!r}' )
            continue
        return

    def test_away_lock_without_episode_is_not_released( self ):
        self.apply( away_episode = EPISODE_1 )
        self.session.pop( ConsoleConstants.CONSOLE_LOCK_AWAY_EPISODE_SESSION_VAR )
        self.apply( away_episode = EPISODE_1, away_release = RELEASE_AFTER_1 )
        self.assertTrue( self.lock_state().is_locked )
        return

    def test_unparseable_episode_is_not_released( self ):
        self.apply( away_episode = 'not-a-timestamp' )
        self.apply( away_episode = 'not-a-timestamp', away_release = RELEASE_AFTER_1 )
        self.assertTrue( self.lock_state().is_locked )
        return

    def test_release_at_episode_time_unlocks( self ):
        self.apply( away_episode = EPISODE_1 )
        self.apply( away_episode = EPISODE_1, away_release = '2026-12-02T10:00:00+00:00' )
        self.assertFalse( self.lock_state().is_locked )
        return
