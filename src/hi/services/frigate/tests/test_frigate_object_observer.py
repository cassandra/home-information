from datetime import datetime, timedelta, timezone
import logging
from typing import Dict, List, Optional

from django.http import Http404

from hi.testing.async_task_utils import AsyncTaskFastTestCase

from hi.services.frigate.frigate_object_observer import FrigateObjectObserver

logging.disable( logging.CRITICAL )

T0 = datetime( 2026, 5, 20, 12, 0, 0, tzinfo = timezone.utc )
MAX_GAP_SECS = 40


def epoch( secs : float ) -> float:
    return T0.timestamp() + secs


class FakeFrigate:
    """Just enough of Frigate's event and timeline behavior, presenting the
    FrigateManager methods the observer uses. Times are relative to T0."""

    def __init__(self):
        self._events : Dict[ str, Dict ] = {}
        self._timelines : Dict[ str, List[ Dict ] ] = {}
        self.failing_event_ids = set()
        self.failing_timeline_ids = set()
        self.are_lists_failing = False
        self.timeline_call_ids = []
        return

    def appear( self,
                event_id  : str,
                secs      : float,
                label     : str           = 'car',
                severity  : Optional[str] = 'alert' ):
        self._events[ event_id ] = {
            'id': event_id, 'camera': 'drive', 'label': label,
            'start_time': epoch( secs ), 'end_time': None,
            'data': { 'max_severity': severity },
        }
        self._timelines[ event_id ] = [ { 'timestamp': epoch( secs ), 'class_type': 'visible' } ]
        return

    def qualify( self, event_id : str ):
        self._events[ event_id ][ 'data' ][ 'max_severity' ] = 'alert'
        return

    def add_entry( self, event_id : str, secs : float, class_type : str ):
        self._timelines[ event_id ].append(
            { 'timestamp': epoch( secs ), 'class_type': class_type },
        )
        return

    def stop( self, event_id : str, secs : float ):
        self.add_entry( event_id, secs, 'stationary' )
        return

    def resume( self, event_id : str, secs : float ):
        self.add_entry( event_id, secs, 'active' )
        return

    def leave( self, event_id : str, secs : float, end_secs : float = None ):
        self.add_entry( event_id, secs, 'gone' )
        self._events[ event_id ][ 'end_time' ] = epoch( secs if end_secs is None else end_secs )
        return

    def forget( self, event_id : str ):
        del self._events[ event_id ]
        return

    async def get_events_async( self, after = None, in_progress = None ):
        if self.are_lists_failing:
            raise ValueError( 'unavailable' )
        return [
            x for x in self._events.values()
            if ( after is None or x[ 'start_time' ] > after )
            and ( in_progress is None or ( x[ 'end_time' ] is None ) == in_progress )
        ]

    async def get_event_async( self, event_id ):
        if event_id in self.failing_event_ids:
            raise ValueError( 'unavailable' )
        if event_id not in self._events:
            raise Http404( event_id )
        return self._events[ event_id ]

    async def get_timeline_async( self, event_id ):
        self.timeline_call_ids.append( event_id )
        if event_id in self.failing_timeline_ids:
            raise ValueError( 'unavailable' )
        return list( self._timelines[ event_id ] )


class _ObserverTestBase( AsyncTaskFastTestCase ):

    def setUp(self):
        super().setUp()
        self.frigate = FakeFrigate()
        self.observer = FrigateObjectObserver( frigate_manager = self.frigate )
        return

    def observe( self, secs : float ) -> List:
        return self.run_async( self.observer.observe(
            poll_datetime = T0 + timedelta( seconds = secs ),
            max_gap_secs = MAX_GAP_SECS,
        ))

    def moving_ids( self, secs : float ) -> List[ str ]:
        return [ x.event_id for x in self.observe( secs ) ]


class TestOpenObjects( _ObserverTestBase ):

    def test_moving_alert_counts_every_poll_until_stationary(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', 1 )
        self.assertEqual( self.moving_ids( 4 ), [ 'a' ] )
        self.assertEqual( self.moving_ids( 8 ), [ 'a' ] )
        self.frigate.stop( 'a', 10 )
        self.assertEqual( self.moving_ids( 12 ), [] )
        self.assertEqual( self.moving_ids( 16 ), [] )

    def test_only_alerts_count_and_need_timelines(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'detection', 1, severity = 'detection' )
        self.frigate.appear( 'outside', 1, severity = None )
        self.assertEqual( self.moving_ids( 4 ), [] )
        self.assertEqual( self.frigate.timeline_call_ids, [] )

    def test_counts_from_the_poll_it_becomes_an_alert(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', 1, severity = None )
        self.assertEqual( self.moving_ids( 4 ), [] )
        self.frigate.qualify( 'a' )
        self.assertEqual( self.moving_ids( 8 ), [ 'a' ] )

    def test_resumed_movement(self):
        self.frigate.appear( 'a', -100 )
        self.frigate.stop( 'a', -50 )
        self.moving_ids( 0 )
        self.frigate.resume( 'a', 2 )
        moving_object = self.observe( 4 )[ 0 ]
        self.assertTrue( moving_object.is_resumed )
        self.assertEqual( moving_object.moving_since, T0 + timedelta( seconds = 2 ))

    def test_first_movement_is_not_resumed(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', 1 )
        moving_object = self.observe( 4 )[ 0 ]
        self.assertFalse( moving_object.is_resumed )
        self.assertEqual( moving_object.moving_since, T0 + timedelta( seconds = 1 ))

    def test_resumed_and_stopped_between_polls_counts_once(self):
        self.frigate.appear( 'a', -100 )
        self.frigate.stop( 'a', -50 )
        self.moving_ids( 0 )
        self.frigate.resume( 'a', 1 )
        self.frigate.stop( 'a', 3 )
        self.assertEqual( self.moving_ids( 4 ), [ 'a' ] )
        self.assertEqual( self.moving_ids( 8 ), [] )

    def test_new_entries_are_found_whatever_the_clock_difference(self):
        """Frigate's clock an hour behind HI's."""
        self.frigate.appear( 'a', -4000 )
        self.frigate.stop( 'a', -3900 )
        self.moving_ids( 0 )
        self.frigate.resume( 'a', -3599 )
        self.frigate.stop( 'a', -3597 )
        self.assertEqual( self.moving_ids( 4 ), [ 'a' ] )

    def test_appeared_and_stopped_between_polls_counts_once(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', 1 )
        self.frigate.stop( 'a', 11 )
        self.assertEqual( self.moving_ids( 20 ), [ 'a' ] )
        self.assertEqual( self.moving_ids( 24 ), [] )

    def test_saved_late_by_frigate_while_moving(self):
        """Frigate lists an object only once saved, keeping its start time."""
        self.moving_ids( 0 )
        self.frigate.appear( 'a', -600 )
        self.assertEqual( self.moving_ids( 4 ), [ 'a' ] )

    def test_saved_late_by_frigate_while_stationary(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', -600 )
        self.frigate.stop( 'a', -590 )
        self.assertEqual( self.moving_ids( 4 ), [] )


class TestClosedObjects( _ObserverTestBase ):

    def test_opened_and_closed_between_polls_counts_once(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', 1 )
        self.frigate.leave( 'a', 3 )
        self.assertEqual( self.moving_ids( 4 ), [ 'a' ] )
        self.assertEqual( self.moving_ids( 8 ), [] )
        self.assertEqual( self.moving_ids( 12 ), [] )

    def test_opened_and_closed_non_alert_is_ignored(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', 1, severity = 'detection' )
        self.frigate.leave( 'a', 3 )
        self.assertEqual( self.moving_ids( 4 ), [] )

    def test_moving_object_that_closes_counts_for_one_more_poll(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', 1 )
        self.moving_ids( 4 )
        self.frigate.leave( 'a', 7 )
        self.assertEqual( self.moving_ids( 8 ), [ 'a' ] )
        self.assertEqual( self.moving_ids( 12 ), [] )

    def test_parked_car_departing_between_polls(self):
        self.frigate.appear( 'a', -100 )
        self.frigate.stop( 'a', -50 )
        self.moving_ids( 0 )
        self.frigate.resume( 'a', 1 )
        self.frigate.leave( 'a', 3 )
        moving_object = self.observe( 4 )[ 0 ]
        self.assertEqual( moving_object.event_id, 'a' )
        self.assertTrue( moving_object.is_resumed )
        self.assertEqual( self.moving_ids( 8 ), [] )

    def test_stationary_object_that_closes_without_moving(self):
        self.frigate.appear( 'a', -100 )
        self.frigate.stop( 'a', -50 )
        self.moving_ids( 0 )
        self.frigate.leave( 'a', 3 )
        self.assertEqual( self.moving_ids( 4 ), [] )

    def test_becomes_alert_just_before_closing(self):
        self.frigate.appear( 'a', -300, severity = None )
        self.moving_ids( 0 )
        self.frigate.qualify( 'a' )
        self.frigate.leave( 'a', 3 )
        self.assertEqual( self.moving_ids( 4 ), [ 'a' ] )

    def test_no_longer_known_to_frigate(self):
        self.frigate.appear( 'a', -10 )
        self.assertEqual( self.moving_ids( 0 ), [ 'a' ] )
        self.frigate.forget( 'a' )
        self.assertEqual( self.moving_ids( 4 ), [] )
        self.assertEqual( self.moving_ids( 8 ), [] )

    def test_frigate_restart_with_parked_car(self):
        """At startup Frigate closes open events at start_time + 30."""
        self.frigate.appear( 'a', -60 )
        self.frigate.stop( 'a', -40 )
        self.moving_ids( 0 )
        self.frigate.leave( 'a', 3, end_secs = -30 )
        self.assertEqual( self.moving_ids( 4 ), [] )
        self.assertEqual( self.moving_ids( 8 ), [] )


class TestNoRecentPreviousPoll( _ObserverTestBase ):

    def test_first_poll_counts_only_what_is_moving(self):
        self.frigate.appear( 'moving', -5 )
        self.frigate.appear( 'parked', -5 )
        self.frigate.stop( 'parked', -1 )
        self.frigate.appear( 'closed', -5 )
        self.frigate.leave( 'closed', -1 )
        self.assertEqual( self.moving_ids( 0 ), [ 'moving' ] )
        self.assertEqual( self.moving_ids( 4 ), [ 'moving' ] )

    def test_movement_during_long_gap_is_not_reported_late(self):
        self.frigate.appear( 'departs', -100 )
        self.frigate.stop( 'departs', -50 )
        self.frigate.appear( 'shuffles', -100 )
        self.frigate.stop( 'shuffles', -50 )
        self.moving_ids( 0 )
        self.frigate.resume( 'departs', 10 )
        self.frigate.leave( 'departs', 12 )
        self.frigate.resume( 'shuffles', 10 )
        self.frigate.stop( 'shuffles', 30 )
        self.frigate.appear( 'passes', 20 )
        self.frigate.leave( 'passes', 25 )
        self.frigate.appear( 'present', 58 )
        self.assertEqual( self.moving_ids( 60 ), [ 'present' ] )
        self.assertEqual( self.moving_ids( 64 ), [ 'present' ] )


class TestFailures( _ObserverTestBase ):

    def test_list_failure_raises_and_next_poll_picks_up_from_before(self):
        self.frigate.appear( 'a', -100 )
        self.frigate.stop( 'a', -50 )
        self.moving_ids( 0 )
        self.frigate.resume( 'a', 1 )
        self.frigate.leave( 'a', 3 )
        self.frigate.are_lists_failing = True
        with self.assertRaises( ValueError ):
            self.observe( 4 )
        self.frigate.are_lists_failing = False
        self.assertEqual( self.moving_ids( 8 ), [ 'a' ] )

    def test_one_timeline_failure_leaves_out_only_that_object(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', 1 )
        self.frigate.appear( 'b', 1 )
        self.frigate.failing_timeline_ids = { 'a' }
        self.assertEqual( self.moving_ids( 4 ), [ 'b' ] )
        self.frigate.failing_timeline_ids = set()
        self.assertEqual( self.moving_ids( 8 ), [ 'a', 'b' ] )

    def test_unresolved_vanished_object_is_retried(self):
        self.frigate.appear( 'a', -100 )
        self.frigate.stop( 'a', -50 )
        self.moving_ids( 0 )
        self.frigate.resume( 'a', 1 )
        self.frigate.leave( 'a', 3 )
        self.frigate.failing_event_ids = { 'a' }
        self.assertEqual( self.moving_ids( 4 ), [] )
        self.frigate.failing_event_ids = set()
        self.assertEqual( self.moving_ids( 8 ), [ 'a' ] )

    def test_vanished_object_with_timeline_failure_is_retried(self):
        self.frigate.appear( 'a', -100 )
        self.frigate.stop( 'a', -50 )
        self.moving_ids( 0 )
        self.frigate.resume( 'a', 1 )
        self.frigate.leave( 'a', 3 )
        self.frigate.failing_timeline_ids = { 'a' }
        self.assertEqual( self.moving_ids( 4 ), [] )
        self.frigate.failing_timeline_ids = set()
        self.assertEqual( self.moving_ids( 8 ), [ 'a' ] )
        self.assertEqual( self.moving_ids( 12 ), [] )

    def test_stationary_object_outliving_its_timeline_stays_stationary(self):
        self.frigate.appear( 'a', -100 )
        self.frigate.stop( 'a', -50 )
        self.moving_ids( 0 )
        self.frigate._timelines[ 'a' ].clear()
        self.assertEqual( self.moving_ids( 4 ), [] )
        self.frigate.resume( 'a', 7 )
        self.assertEqual( self.moving_ids( 8 ), [ 'a' ] )

    def test_malformed_event_is_skipped(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', 1 )
        self.frigate.appear( 'b', 1 )
        del self.frigate._events[ 'a' ][ 'camera' ]
        self.assertEqual( self.moving_ids( 4 ), [ 'b' ] )
