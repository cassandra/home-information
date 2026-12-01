from datetime import datetime, timedelta, timezone
import logging
from typing import List

from django.test import SimpleTestCase

from hi.apps.entity.enums import EntityStateValue

from hi.services.frigate.constants import FrigateTimeouts
from hi.services.frigate.enums import FrigateActivityChangeType
from hi.services.frigate.frigate_activity import (
    FrigateActivityTiming,
    FrigateCameraActivityTracker,
)
from hi.services.frigate.frigate_models import FrigateEvent, FrigateMovingObject

logging.disable( logging.CRITICAL )

T0 = datetime( 2026, 5, 20, 12, 0, 0, tzinfo = timezone.utc )
TIMING = FrigateActivityTiming( hold_secs = 40, max_gap_secs = 40 )

STARTED = FrigateActivityChangeType.STARTED
ESCALATED = FrigateActivityChangeType.ESCALATED
ENDED = FrigateActivityChangeType.ENDED

PERSON = str( EntityStateValue.OBJECT_PERSON )
PACKAGE = str( EntityStateValue.OBJECT_PACKAGE )
ANIMAL = str( EntityStateValue.OBJECT_ANIMAL )
CAR = str( EntityStateValue.OBJECT_CAR )
OTHER = str( EntityStateValue.OBJECT_OTHER )
NONE = str( EntityStateValue.OBJECT_NONE )


def at( secs : float ) -> datetime:
    return T0 + timedelta( seconds = secs )


def moving( label         : str,
            event_id      : str   = None,
            moving_since  : float = 0,
            score         : float = None ) -> FrigateMovingObject:
    return FrigateMovingObject(
        event = FrigateEvent(
            event_id = event_id or label,
            camera_name = 'drive',
            object_class = label,
            start_datetime = at( moving_since ),
            score = score,
        ),
        moving_since = at( moving_since ),
    )


class _TrackerTestBase( SimpleTestCase ):

    def setUp(self):
        self.tracker = FrigateCameraActivityTracker( camera_name = 'drive' )
        return

    def poll( self, secs : float, *moving_objects ) -> List:
        return self.tracker.update(
            poll_datetime = at( secs ),
            moving_objects = list( moving_objects ),
            timing = TIMING,
        )

    def poll_through( self,
                      start_secs    : float,
                      end_secs      : float,
                      *moving_objects ) -> List:
        """Regular 4 s polls, both ends included; all changes seen."""
        changes = []
        secs = start_secs
        while secs <= end_secs:
            changes.extend( self.poll( secs, *moving_objects ))
            secs += 4
            continue
        return changes

    def summarize( self, changes : List ) -> List:
        return [
            ( x.change_type, x.value, ( x.timestamp - T0 ).total_seconds() )
            for x in changes
        ]


class TestActivityLifecycle( _TrackerTestBase ):

    def test_idle_without_movement(self):
        self.assertEqual( self.poll_through( 0, 100 ), [] )
        self.assertFalse( self.tracker.is_active )

    def test_one_activity_spans_many_polls(self):
        changes = self.poll_through( 0, 120, moving( 'person' ))
        self.assertEqual( self.summarize( changes ), [ ( STARTED, PERSON, 0 ) ] )
        self.assertTrue( self.tracker.is_active )

    def test_ends_once_hold_passes_stamped_at_last_movement(self):
        self.poll_through( 0, 8, moving( 'person' ))
        self.assertEqual( self.poll_through( 12, 44 ), [] )
        self.assertEqual( self.summarize( self.poll( 48 )), [ ( ENDED, NONE, 8 ) ] )
        self.assertFalse( self.tracker.is_active )

    def test_pause_within_hold_does_not_split_activity(self):
        self.poll( 0, moving( 'person' ))
        self.poll_through( 4, 36 )
        self.assertEqual( self.poll( 39, moving( 'person' )), [] )
        # The hold is measured from the renewed movement.
        self.assertEqual( self.poll_through( 43, 75 ), [] )
        self.assertEqual( self.summarize( self.poll( 79 )), [ ( ENDED, NONE, 39 ) ] )

    def test_movement_seen_first_by_the_poll_after_the_hold_continues(self):
        """Polls did not stop, so the pause was shorter than the hold or
        only just longer. It is not split on poll alignment."""
        self.poll( 0, moving( 'person' ))
        self.poll_through( 4, 36 )
        self.assertEqual( self.poll( 41, moving( 'person' )), [] )

    def test_movement_after_end_is_a_new_activity(self):
        first = self.poll( 0, moving( 'car' ))[ 0 ].activity
        self.poll_through( 4, 44 )
        second = self.poll( 48, moving( 'car' ))[ 0 ].activity
        self.assertNotEqual( first.activity_id, second.activity_id )

    def test_changes_of_an_activity_share_an_id_that_fits_correlation_id(self):
        changes = self.poll( 0, moving( 'car' ))
        changes += self.poll( 4, moving( 'person' ))
        changes += self.poll_through( 8, 44 )
        self.assertEqual(
            [ x.change_type for x in changes ],
            [ STARTED, ESCALATED, ENDED ],
        )
        activity_ids = { x.activity.activity_id for x in changes }
        self.assertEqual( len( activity_ids ), 1 )
        self.assertLessEqual( len( activity_ids.pop() ), 32 )

    def test_object_id_replaced_by_frigate_does_not_split_activity(self):
        self.poll( 0, moving( 'person', event_id = 'a' ))
        self.assertEqual( self.poll( 4, moving( 'person', event_id = 'b' )), [] )

    def test_car_parks_then_driver_walks_to_door(self):
        """The example in the issue's design."""
        changes = self.poll_through( 0, 12, moving( 'car' ))
        changes += self.poll_through( 16, 20 )
        changes += self.poll_through( 24, 36, moving( 'person' ))
        changes += self.poll_through( 40, 400 )
        self.assertEqual( self.summarize( changes ), [
            ( STARTED, CAR, 0 ),
            ( ESCALATED, PERSON, 24 ),
            ( ENDED, NONE, 36 ),
        ])


    def test_single_poll_activity_ends_after_it_starts(self):
        started = self.poll( 0, moving( 'person' ))[ 0 ]
        ended = self.poll_through( 4, 40 )[ 0 ]
        self.assertGreater( ended.timestamp, started.timestamp )


class TestActivityValue( _TrackerTestBase ):

    def test_starts_at_highest_priority_present(self):
        changes = self.poll( 0, moving( 'car' ), moving( 'person' ), moving( 'dog' ))
        self.assertEqual( self.summarize( changes ), [ ( STARTED, PERSON, 0 ) ] )

    def test_priority_order(self):
        labels = [ 'unicorn', 'car', 'dog', 'package', 'person' ]
        changes = []
        for index, label in enumerate( labels ):
            changes += self.poll( 4 * index, moving( label ))
            continue
        self.assertEqual(
            [ x.value for x in changes ],
            [ OTHER, CAR, ANIMAL, PACKAGE, PERSON ],
        )

    def test_value_does_not_fall_when_higher_priority_object_leaves(self):
        self.poll( 0, moving( 'car' ), moving( 'person' ))
        self.assertEqual( self.poll( 4, moving( 'car' )), [] )
        self.assertEqual( self.tracker.activity.value, PERSON )

    def test_lower_or_equal_priority_joining_is_not_a_change(self):
        self.poll( 0, moving( 'person', event_id = 'a' ))
        self.assertEqual( self.poll(
            4,
            moving( 'person', event_id = 'b' ),
            moving( 'car' ),
        ), [] )
        self.assertEqual( self.tracker.activity.object_classes, [ 'person', 'car' ] )


class TestActivityDetails( _TrackerTestBase ):

    def test_representative_is_refreshed_by_its_own_newer_readings(self):
        self.poll( 0, moving( 'person', event_id = 'a', score = 0.5 ))
        self.poll( 4, moving( 'person', event_id = 'a', score = 0.9 ))
        self.poll( 8, moving( 'person', event_id = 'b', score = 0.7 ))
        representative = self.tracker.activity.representative
        self.assertEqual( representative.event_id, 'a' )
        self.assertEqual( representative.event.score, 0.9 )

    def test_start_is_when_the_earliest_starting_object_began_moving(self):
        self.poll(
            0,
            moving( 'person', moving_since = -2 ),
            moving( 'car', moving_since = -9 ),
        )
        self.poll( 4, moving( 'dog', moving_since = -60 ))
        self.assertEqual( self.tracker.activity.start_datetime, at( -9 ))

    def test_start_is_limited_for_object_in_view_long_before_alert(self):
        self.poll( 0, moving( 'person', moving_since = -600 ))
        self.assertEqual(
            self.tracker.activity.start_datetime,
            at( - FrigateTimeouts.MAX_ACTIVITY_LEAD_SECS ),
        )

    def test_duration_is_not_negative_when_frigate_clock_is_ahead(self):
        self.poll( 0, moving( 'person', moving_since = 3 ))
        self.assertEqual( self.tracker.activity.duration, timedelta( 0 ))


class TestPollingInterruption( _TrackerTestBase ):

    def test_movement_after_long_gap_ends_old_activity_and_starts_new(self):
        first = self.poll( 0, moving( 'person' ))[ 0 ].activity
        changes = self.poll( 41, moving( 'person' ))
        self.assertEqual( self.summarize( changes ), [
            ( ENDED, NONE, 0.001 ),
            ( STARTED, PERSON, 41 ),
        ])
        self.assertIs( changes[ 0 ].activity, first )
        self.assertIsNot( changes[ 1 ].activity, first )

    def test_no_movement_after_long_gap_ends_activity(self):
        self.poll( 0, moving( 'person' ))
        changes = self.poll( 3600 )
        self.assertEqual( self.summarize( changes ), [ ( ENDED, NONE, 0.001 ) ] )

    def test_gap_within_hold_continues_activity(self):
        self.poll( 0, moving( 'person' ))
        self.assertEqual( self.poll( 40, moving( 'person' )), [] )


class TestActivityTiming( _TrackerTestBase ):

    def test_interruption_is_judged_by_max_gap_not_hold(self):
        timing = FrigateActivityTiming( hold_secs = 20, max_gap_secs = 40 )
        for secs, expected in [ ( 0, [ STARTED ] ), ( 30, [] ), ( 71, [ ENDED, STARTED ] ) ]:
            changes = self.tracker.update(
                poll_datetime = at( secs ),
                moving_objects = [ moving( 'person' ) ],
                timing = timing,
            )
            self.assertEqual( [ x.change_type for x in changes ], expected )
            continue

    def test_only_max_gap_grows_with_slow_polling(self):
        timing = FrigateActivityTiming.for_polling_interval( polling_interval_secs = 60 )
        self.assertEqual( timing.hold_secs, FrigateTimeouts.ACTIVITY_HOLD_SECS )
        self.assertEqual( timing.max_gap_secs, 120 )
        timing = FrigateActivityTiming.for_polling_interval( polling_interval_secs = 4 )
        self.assertEqual( timing.hold_secs, FrigateTimeouts.ACTIVITY_HOLD_SECS )
        self.assertEqual( timing.max_gap_secs, FrigateTimeouts.MAX_POLL_GAP_SECS )
