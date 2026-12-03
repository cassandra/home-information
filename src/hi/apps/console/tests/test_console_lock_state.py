import logging

from django.test import SimpleTestCase

from hi.apps.console.console_lock_state import ConsoleLockState

logging.disable( logging.CRITICAL )


class TestConsoleLockState( SimpleTestCase ):

    def setUp( self ):
        self.session = {}
        return

    def test_new_session_is_unlocked_with_no_away_episode_seen( self ):
        lock_state = ConsoleLockState( self.session )
        self.assertFalse( lock_state.is_locked )
        self.assertIsNone( lock_state.seen_away_episode )
        return

    def test_lock_and_unlock_persist_in_session( self ):
        ConsoleLockState( self.session ).lock()
        self.assertTrue( ConsoleLockState( self.session ).is_locked )

        ConsoleLockState( self.session ).unlock()
        self.assertFalse( ConsoleLockState( self.session ).is_locked )
        return

    def test_seen_away_episode_persists_in_session( self ):
        ConsoleLockState( self.session ).set_seen_away_episode( '2026-12-02 10:00:00+00:00' )
        self.assertEqual(
            ConsoleLockState( self.session ).seen_away_episode,
            '2026-12-02 10:00:00+00:00',
        )
        return

    def test_away_episode_does_not_change_lock( self ):
        lock_state = ConsoleLockState( self.session )
        lock_state.set_seen_away_episode( '2026-12-02 10:00:00+00:00' )
        self.assertFalse( lock_state.is_locked )
        return
