from datetime import datetime, timezone
from typing import Dict, List, Optional

from django.http import Http404

from hi.services.frigate.frigate_models import FrigateCamera
from hi.services.frigate.frigate_stream_roles import FrigateConfiguredStream

T0 = datetime( 2026, 5, 20, 12, 0, 0, tzinfo = timezone.utc )


def epoch( secs : float ) -> float:
    return T0.timestamp() + secs


class FakeFrigate:
    """Just enough of Frigate's event and timeline behavior, presenting the
    FrigateManager methods the monitor uses. Times are relative to T0."""

    def __init__(self):
        self._events : Dict[ str, Dict ] = {}
        self._timelines : Dict[ str, List[ Dict ] ] = {}
        self.failing_event_ids = set()
        self.failing_timeline_ids = set()
        self.are_lists_failing = False
        self.are_cameras_failing = False
        self.event_call_ids = []
        self.version = '0.18.2-cfa08c5'
        self.camera_names = [ 'drive' ]
        self.is_recording = True
        self.polling_interval_secs = 4
        self.timeline_call_ids = []
        return

    def appear( self,
                event_id  : str,
                secs      : float,
                label     : str           = 'car',
                severity  : Optional[str] = 'alert',
                camera    : str           = 'drive',
                zones     : List[ str ]   = None ):
        self._events[ event_id ] = {
            'id': event_id, 'camera': camera, 'label': label,
            'start_time': epoch( secs ), 'end_time': None,
            'zones': zones or [],
            'data': { 'max_severity': severity, 'top_score': 0.85 },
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

    def set_field( self, event_id : str, name : str, value ):
        """Overwrite a field of an object's API record, e.g., to malform it."""
        self._events[ event_id ][ name ] = value
        return

    def remove_field( self, event_id : str, name : str ):
        del self._events[ event_id ][ name ]
        return

    def clear_timeline( self, event_id : str ):
        self._timelines[ event_id ].clear()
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
        self.event_call_ids.append( event_id )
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

    async def get_camera_map_async(self):
        if self.are_cameras_failing:
            raise ValueError( 'unavailable' )
        return {
            name: FrigateCamera(
                name = name,
                configured_streams = ( FrigateConfiguredStream( name = name ), ),
                is_recording = self.is_recording,
            )
            for name in self.camera_names
        }

    async def get_version_async(self):
        return self.version
