from datetime import timedelta
import logging
from typing import List

from hi.testing.async_task_utils import AsyncTaskFastTestCase

from hi.services.frigate.frigate_object_observer import FrigateObjectObserver

from .fake_frigate import T0, FakeFrigate

logging.disable( logging.CRITICAL )

MAX_GAP_SECS = 40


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
        self.assertEqual( moving_object.moving_since, T0 + timedelta( seconds = 2 ))

    def test_first_movement_is_since_appearing(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', 1 )
        moving_object = self.observe( 4 )[ 0 ]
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

    def test_moving_object_stops_counting_once_closed(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', 1 )
        self.assertEqual( self.moving_ids( 4 ), [ 'a' ] )
        self.frigate.leave( 'a', 7 )
        self.assertEqual( self.moving_ids( 8 ), [] )
        self.assertEqual( self.moving_ids( 12 ), [] )

    def test_parked_car_departing_between_polls(self):
        self.frigate.appear( 'a', -100 )
        self.frigate.stop( 'a', -50 )
        self.moving_ids( 0 )
        self.frigate.resume( 'a', 1 )
        self.frigate.leave( 'a', 3 )
        moving_object = self.observe( 4 )[ 0 ]
        self.assertEqual( moving_object.event_id, 'a' )
        self.assertEqual( moving_object.moving_since, T0 + timedelta( seconds = 1 ))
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
        self.assertEqual( self.frigate.event_call_ids, [ 'a' ] )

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

    def test_timeline_without_motion_entries_means_moving_only_while_young(self):
        """Frigate writes entries late, and discards old ones."""
        self.frigate.appear( 'young', -3000 )
        self.frigate.clear_timeline( 'young' )
        self.frigate.appear( 'old', -7200 )
        self.frigate.clear_timeline( 'old' )
        self.assertEqual( self.moving_ids( 0 ), [ 'young' ] )
        self.frigate.resume( 'old', 2 )
        self.assertEqual( self.moving_ids( 4 ), [ 'young', 'old' ] )

    def test_stopping_while_its_requests_fail_is_counted_once_they_succeed(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', 1 )
        self.frigate.failing_timeline_ids = { 'a' }
        self.assertEqual( [ self.moving_ids( x ) for x in [ 4, 8, 12 ]], [ [], [], [] ] )
        self.assertEqual( self.observer.failed_request_count, 1 )
        self.frigate.stop( 'a', 11 )
        self.frigate.failing_timeline_ids = set()
        self.assertEqual( self.moving_ids( 16 ), [ 'a' ] )
        self.assertEqual( self.observer.failed_request_count, 0 )
        self.assertEqual( self.moving_ids( 20 ), [] )

    def test_movement_during_outage_is_not_counted_when_request_after_fails(self):
        self.frigate.appear( 'a', -100 )
        self.frigate.stop( 'a', -50 )
        self.moving_ids( 0 )
        self.frigate.resume( 'a', 600 )
        self.frigate.stop( 'a', 620 )
        self.frigate.failing_timeline_ids = { 'a' }
        self.assertEqual( self.moving_ids( 1800 ), [] )
        self.frigate.failing_timeline_ids = set()
        self.assertEqual( self.moving_ids( 1804 ), [] )
        self.frigate.resume( 'a', 1806 )
        self.assertEqual( self.moving_ids( 1808 ), [ 'a' ] )

    def test_departure_is_counted_when_requests_failed_while_it_moved(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', -1 )
        self.assertEqual( self.moving_ids( 4 ), [ 'a' ] )
        self.frigate.stop( 'a', 5 )
        self.frigate.failing_timeline_ids = { 'a' }
        self.moving_ids( 8 )
        self.frigate.resume( 'a', 9 )
        self.frigate.leave( 'a', 11 )
        self.frigate.failing_timeline_ids = set()
        self.assertEqual( self.moving_ids( 12 ), [ 'a' ] )

    def test_unresolved_vanished_object_is_given_up_after_max_gap(self):
        self.frigate.appear( 'a', -100 )
        self.frigate.stop( 'a', -50 )
        self.moving_ids( 0 )
        self.frigate.resume( 'a', 1 )
        self.frigate.leave( 'a', 3 )
        self.frigate.failing_event_ids = { 'a' }
        for secs in range( 4, 49, 4 ):
            self.assertEqual( self.moving_ids( secs ), [] )
            continue
        self.frigate.failing_event_ids = set()
        calls_before = len( self.frigate.event_call_ids )
        self.assertEqual( self.moving_ids( 52 ), [] )
        self.assertEqual( len( self.frigate.event_call_ids ), calls_before )

    def test_clock_going_back_counts_only_what_is_moving(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', 1 )
        self.frigate.leave( 'a', 3 )
        self.frigate.appear( 'b', -200 )
        self.assertEqual( self.moving_ids( -100 ), [ 'b' ] )

    def test_malformed_event_is_skipped(self):
        self.moving_ids( 0 )
        self.frigate.appear( 'a', 1 )
        self.frigate.appear( 'b', 1 )
        self.frigate.remove_field( 'a', 'label' )
        self.assertEqual( self.moving_ids( 4 ), [ 'b' ] )
